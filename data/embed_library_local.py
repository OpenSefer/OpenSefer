#!/usr/bin/env python
"""
Embed Library to pgvector — LOCAL embedder edition (Otzar, Addendum 64)

Upstream's job (sefaria/helper/vector/embed_library_to_pgvector.py)
chunks the library with the patot semantic chunker and embeds with
Gemini. Neither is available to us: patot is Sefaria-internal (not in
the OSS image) and the owner ruled out external embedding services
(2026-11-12). This job keeps upstream's storage contract and safety
semantics, and swaps the two unavailable pieces:

  * chunker — a section chunker: within each section (the unit
    upstream's resume/hash machinery already keys on), segments are
    grouped on segment boundaries into chunks of at most
    ~MAX_CHUNK_CHARS characters; a single oversized segment is
    hard-split at sentence/space boundaries. Chunking scheme id 1 in
    the pgvector lookup table describes this chunker.
  * embedder — semantic_search.embedder.LocalEmbedder (the Otzar
    local patch): BAAI/bge-m3 served by the embedder service on the
    compose network (deploy/embedder), 1024-dim, L2-normalized. The
    query path uses the same class and model — mandatory, since
    different models' vectors are incomparable.

Kept from upstream, unchanged in spirit:
  * the tables: chunk_metadata + vectors + section_text_hash,
    written through the upstream models' own upsert helpers;
  * resumability: a (index, language, version) unit already present
    in pgvector is skipped;
  * change detection: every unit's text is sha256-hashed
    (hash_section_text, upstream's formula) and compared with
    section_text_hash; the hash row is written ONLY after that
    unit's chunk+vector rows have been upserted, so a failed unit
    is never marked "unchanged";
  * per-unit atomicity of intent: a unit whose text changed has its
    old chunks deleted (vectors cascade) and is re-chunked whole.

One deliberate addition over upstream: pruning. For each processed
(index, version, language), chunk/hash rows whose unit no longer
exists in the library are deleted, so a reload that removes or
renumbers sections does not leave stale searchable text behind.

Run inside the web container (or a one-off container on the compose
network), e.g.:

  DJANGO_SETTINGS_MODULE=sefaria.settings PYTHONPATH=/app \
    python /app/data/embed_library_local.py                 # all
  ... embed_library_local.py --index-title "Gan Naul (Abulafia)"  # one book

load-book.py runs this for the loaded title automatically at the end
of every load (see its step 10; --no-embed skips).
"""

import argparse
import hashlib
import html
import json
import logging
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")

import django

django.setup()

from django.db import transaction

from sefaria.model import *  # noqa: F401,F403 (upstream pattern: Ref, VersionSet, library, ...)
from sefaria.search import setup_logging
from semantic_search.embedder import LocalEmbedder
from semantic_search.models import (
    DEFAULT_CHUNKING_SCHEME_ID,
    DEFAULT_EMBEDDING_MODEL_ID,
    ChunkMetadata,
    SectionTextHash,
    Vector,
)

logger = logging.getLogger(__name__)

SEPARATOR_LINE = "=" * 60
MAX_CHUNK_CHARS = 1200
EMBED_BATCH_SIZE = 32

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def clean_text(text: str) -> str:
    """Segment text carries HTML emphasis markup from the staging
    conversion; embeddings and stored chunk text use the plain text."""
    return _WS_RE.sub(" ", html.unescape(_TAG_RE.sub(" ", text))).strip()


def hash_section_text(section_ref: str, text: str) -> str:
    """Upstream's formula (embed_library_to_pgvector.hash_section_text):
    the ref is part of the hash so a renumbering alone reads as changed."""
    return hashlib.sha256(f"{section_ref}\n{text}".encode()).hexdigest()


def time_period_to_dict(time_period) -> dict | None:
    if time_period is None:
        return None
    return {
        "start": getattr(time_period, "start", None),
        "end": getattr(time_period, "end", None),
        "startIsApprox": getattr(time_period, "startIsApprox", False),
        "endIsApprox": getattr(time_period, "endIsApprox", False),
    }


def get_index_context(index) -> dict:
    """Metadata derived from the Index (upstream's version, verbatim logic)."""
    composition_time_period = index.composition_time_period()
    era = composition_time_period.get_era() if composition_time_period else None
    composition_place = index.composition_place()
    authors = index.author_objects()
    return {
        "primary_category": index.get_primary_category(),
        "all_categories": index.categories,
        "composition_date": time_period_to_dict(composition_time_period),
        "composition_place": composition_place.primary_name("en") if composition_place else None,
        "era_name": era.primary_name("en") if era else None,
        "author_names": [author.get_primary_title("en") for author in authors],
        "author_slugs": [author.slug for author in authors],
    }


def get_version_context(version) -> dict:
    return {
        "language": version.actualLanguage,
        "direction": version.direction,
        "is_primary": bool(version.isPrimary),
        "is_source": bool(version.isSource),
    }


def get_chunk_context(chunk_ref) -> dict:
    """Pagerank / topics / linked refs for a chunk ref (upstream's logic)."""
    pageranks = [ref_data.pagesheetrank for ref_data in RefDataSet.from_ref(chunk_ref)]
    pagerank = sum(pageranks) / len(pageranks) if pageranks else RefData.DEFAULT_PAGESHEETRANK

    seen_topic_pairs = set()
    topic_names = []
    topic_slugs = []
    for link in chunk_ref.topiclinkset(with_char_level_links=False):
        topic = Topic.init(link.toTopic)
        if not topic:
            continue
        pair = (topic.get_primary_title("en"), topic.slug)
        if pair not in seen_topic_pairs:
            seen_topic_pairs.add(pair)
            topic_names.append(pair[0])
            topic_slugs.append(pair[1])

    seen_linked_refs = set()
    linked_refs = []
    for link in chunk_ref.linkset():
        for ref_str in link.refs:
            if ref_str in seen_linked_refs:
                continue
            try:
                other_ref = Ref(ref_str)
            except Exception:
                continue
            if chunk_ref.contains(other_ref):
                continue
            seen_linked_refs.add(ref_str)
            linked_refs.append(ref_str)

    return {
        "pagerank": pagerank,
        "associated_topic_names": topic_names,
        "associated_topic_slugs": topic_slugs,
        "linked_refs": linked_refs,
    }


def chunk_ref_from_segments(source_segment_refs: list):
    """Ref spanning a chunk's source segments (upstream's logic,
    including the footnote pseudo-ref strip)."""
    def to_base_ref(r: str) -> str:
        return r.split("::fn:")[0] if "::fn:" in r else r

    base_refs = [to_base_ref(r) for r in source_segment_refs]
    seen = set()
    unique_refs = []
    for r in base_refs:
        if r not in seen:
            seen.add(r)
            unique_refs.append(r)
    if len(unique_refs) == 1:
        return Ref(unique_refs[0])
    return Ref(unique_refs[0]).to(Ref(unique_refs[-1]))


def hard_split(text: str) -> list[str]:
    """Split an oversized segment into <= MAX_CHUNK_CHARS pieces at
    sentence/space boundaries where possible."""
    pieces = []
    rest = text
    while len(rest) > MAX_CHUNK_CHARS:
        cut = -1
        for sep in (". ", "! ", "? ", "; ", " "):
            cut = rest.rfind(sep, 0, MAX_CHUNK_CHARS)
            if cut > MAX_CHUNK_CHARS // 2:
                break
            cut = -1
        if cut == -1:
            cut = MAX_CHUNK_CHARS
        else:
            cut += 1  # keep the punctuation with its sentence
        pieces.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    if rest:
        pieces.append(rest)
    return [p for p in pieces if p]


def chunk_segments(segments: list) -> list:
    """segments: [(tref, cleaned_text)] in order. Returns a list of
    (source_trefs, chunk_text, kind) with kind 'segment_group' or
    'hard_split'."""
    chunks = []
    cur_refs: list = []
    cur_texts: list = []
    cur_len = 0

    def flush():
        nonlocal cur_refs, cur_texts, cur_len
        if cur_refs:
            chunks.append((cur_refs, "\n".join(cur_texts), "segment_group"))
        cur_refs, cur_texts, cur_len = [], [], 0

    for tref, text in segments:
        if len(text) > MAX_CHUNK_CHARS:
            flush()
            for piece in hard_split(text):
                chunks.append(([tref], piece, "hard_split"))
            continue
        if cur_refs and cur_len + len(text) + 1 > MAX_CHUNK_CHARS:
            flush()
        cur_refs.append(tref)
        cur_texts.append(text)
        cur_len += len(text) + 1
    flush()
    return chunks


def collect_segments_by_section(version) -> dict:
    """{section_ref_normal: [(tref, cleaned_text), ...]} for one version,
    walked once (upstream's collect pattern, minus the patot record type)."""
    by_section: dict = {}

    def collect(segment_str, tref, _he_tref, _version):
        if not segment_str or not segment_str.strip():
            return
        text = clean_text(segment_str)
        if not text:
            return
        section_normal = Ref(tref).section_ref().normal()
        by_section.setdefault(section_normal, []).append((tref, text))

    version.walk_thru_contents(collect)
    return by_section


class Result:
    def __init__(self):
        self.start = datetime.now()
        self.indexes = 0
        self.units_embedded = 0
        self.units_skipped = 0
        self.units_pruned = 0
        self.chunks_written = 0
        self.failures: list = []

    def fail(self, index_title, lang, vtitle, unit, error):
        self.failures.append((index_title, lang, vtitle, unit, str(error)))
        logger.error(f"Failed unit - index: {index_title}, lang: {lang}, "
                     f"version: {vtitle}, unit: {unit}, error: {error}")

    def summary(self) -> str:
        lines = [
            SEPARATOR_LINE,
            "EMBED LIBRARY (LOCAL) SUMMARY",
            SEPARATOR_LINE,
            f"Duration: {datetime.now() - self.start}",
            f"Indexes processed: {self.indexes}",
            f"Units embedded: {self.units_embedded}",
            f"Units skipped (unchanged): {self.units_skipped}",
            f"Stale units pruned: {self.units_pruned}",
            f"Chunks written: {self.chunks_written}",
            f"Failures: {len(self.failures)}",
        ]
        for f in self.failures[:20]:
            lines.append(f"  - {f[0]} {f[3]} ({f[1]}/{f[2]}): {f[4]}")
        lines.append(SEPARATOR_LINE)
        return "\n".join(lines)


def process_index(index, embedder, chunk_store, vector_store, hash_store,
                  cached_hashes, result: Result, dry_run: bool):
    index_context = get_index_context(index)
    editions = set()
    index_chunks = ChunkMetadata.objects.filter(index_title=index.title,
                                                chunking_scheme_id=DEFAULT_CHUNKING_SCHEME_ID)
    for version in VersionSet({"title": index.title}):
        lang, vtitle = version.language, version.versionTitle
        version_context = get_version_context(version)
        by_section = collect_segments_by_section(version)
        already_done = chunk_store.get_indexed_unit_refs(
            index.title, version_context["language"], vtitle)
        editions.add((version_context["language"], vtitle))
        edition_chunks = index_chunks.filter(language=version_context["language"], version_title=vtitle)
        legacy_refs = None
        for unit_normal, segments in by_section.items():
            # Segment addresses are part of a search result. Identical text can
            # move to a different address when a sparse section is rearranged.
            unit_hash = hash_section_text(unit_normal, json.dumps(segments, ensure_ascii=False))
            hash_key = (unit_normal, vtitle, lang)
            if unit_normal in already_done:
                stored_hash = cached_hashes.get(hash_key)
                if stored_hash == unit_hash:
                    result.units_skipped += 1
                    continue
                # Migrate pre-address hashes without paying for new embeddings
                # when the stored chunks already point to the correct segments.
                if stored_hash == hash_section_text(unit_normal, "\n".join(t for _, t in segments)):
                    if legacy_refs is None:
                        legacy_refs = defaultdict(Counter)
                        for ref, metadata in edition_chunks.values_list("chunked_from_ref", "chunker_metadata"):
                            legacy_refs[ref][tuple(metadata.get("source_segment_refs") or [])] += 1
                    expected = Counter(tuple(refs) for refs, _, _ in chunk_segments(segments))
                    if legacy_refs[unit_normal] == expected:
                        if not dry_run:
                            hash_store.upsert([SectionTextHash(section_ref=unit_normal, version_title=vtitle,
                                                               language=lang, section_text_hash=unit_hash)])
                        result.units_skipped += 1
                        continue
            if dry_run:
                n = len(chunk_segments(segments))
                logger.info(f"DRY RUN would embed {unit_normal} "
                            f"({lang}/{vtitle}): {n} chunk(s)")
                result.units_embedded += 1
                result.chunks_written += n
                continue
            try:
                chunks = chunk_segments(segments)
                if not chunks:
                    continue
                # Embed in batches through the one shared model.
                embeddings = []
                for i in range(0, len(chunks), EMBED_BATCH_SIZE):
                    batch = [c[1] for c in chunks[i:i + EMBED_BATCH_SIZE]]
                    embeddings.extend(
                        embedder.embed_texts(batch, "RETRIEVAL_DOCUMENT"))

                chunk_refs = [chunk_ref_from_segments(c[0]) for c in chunks]
                ordinal_counters: dict = {}
                built = []
                for (src_refs, text, kind), chunk_ref, embedding in zip(
                        chunks, chunk_refs, embeddings):
                    key = chunk_ref.normal()
                    ordinal_counters[key] = ordinal_counters.get(key, 0) + 1
                    chunk_context = get_chunk_context(chunk_ref)
                    built.append((ChunkMetadata(
                        index_title=index.title,
                        version_title=vtitle,
                        language=version_context["language"],
                        ref=key,
                        url=chunk_ref.url(),
                        chunked_from_ref=unit_normal,
                        direction=version_context["direction"],
                        chunk_ordinal=ordinal_counters[key],
                        chunking_scheme_id=DEFAULT_CHUNKING_SCHEME_ID,
                        primary_category=index_context["primary_category"],
                        all_categories=index_context["all_categories"],
                        is_primary=version_context["is_primary"],
                        is_source=version_context["is_source"],
                        composition_date=index_context["composition_date"],
                        composition_place=index_context["composition_place"],
                        era_name=index_context["era_name"],
                        pagerank=chunk_context["pagerank"],
                        author_names=index_context["author_names"],
                        author_slugs=index_context["author_slugs"],
                        associated_topic_names=chunk_context["associated_topic_names"],
                        associated_topic_slugs=chunk_context["associated_topic_slugs"],
                        linked_refs=chunk_context["linked_refs"],
                        chunker_metadata={
                            "source_segment_refs": src_refs,
                            "chunk_kind": kind,
                            "chunk_char_count": len(text),
                        },
                    ), text, embedding))

                with transaction.atomic(using="vector_db"):
                    edition_chunks.filter(chunked_from_ref=unit_normal).delete()
                    chunk_store.upsert([b[0] for b in built])
                    vector_store.upsert([
                        Vector(chunk_metadata=b[0],
                               embedding_model_id=DEFAULT_EMBEDDING_MODEL_ID,
                               text=b[1], embedding=b[2])
                        for b in built
                    ])
                    hash_store.upsert([SectionTextHash(
                        section_ref=unit_normal, version_title=vtitle,
                        language=lang, section_text_hash=unit_hash)])
                cached_hashes[hash_key] = unit_hash
                result.units_embedded += 1
                result.chunks_written += len(built)
            except Exception as e:
                result.fail(index.title, lang, vtitle, unit_normal, e)

        # Prune units that no longer exist for this version.
        if not dry_run:
            existing_units = set(edition_chunks.values_list("chunked_from_ref", flat=True).distinct())
            stale = existing_units - by_section.keys()
            if stale:
                with transaction.atomic(using="vector_db"):
                    edition_chunks.filter(chunked_from_ref__in=stale).delete()
                    SectionTextHash.objects.filter(section_ref__in=stale, version_title=vtitle,
                                                   language=lang).delete()
                result.units_pruned += len(stale)
                logger.info(f"Pruned {len(stale)} stale unit(s) for "
                            f"{index.title} ({lang}/{vtitle})")

    if not dry_run:
        # Renamed and removed versions never appear in the version walk above.
        for language, vtitle in set(index_chunks.values_list("language", "version_title").distinct()) - editions:
            removed = index_chunks.filter(language=language, version_title=vtitle)
            with transaction.atomic(using="vector_db"):
                refs = set(removed.values_list("chunked_from_ref", flat=True))
                removed.delete()
                # Hashes use Version.language (a storage bucket), while chunks
                # use actualLanguage. A hash alone is never a completion marker.
                if not any(title == vtitle for _, title in editions):
                    SectionTextHash.objects.filter(section_ref__in=refs, version_title=vtitle).delete()
            result.units_pruned += len(refs)


def main():
    parser = argparse.ArgumentParser(
        description="Chunk and embed the library into pgvector with the local embedder.")
    parser.add_argument("--index-title", action="append", default=None,
                        help="Only this index title (repeatable). Default: all.")
    parser.add_argument("--limit-indexes", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true",
                        help="Report what would be embedded; write nothing.")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    setup_logging(args.debug)

    embedder = LocalEmbedder()
    chunk_store = ChunkMetadata()
    vector_store = Vector()
    hash_store = SectionTextHash()
    cached_hashes = hash_store.all_hashes()
    logger.info(f"Loaded {len(cached_hashes)} cached section text hashes")

    all_indexes = library.all_index_records()
    if args.index_title:
        wanted = set(args.index_title)
        all_indexes = [i for i in all_indexes if i.title in wanted]
        missing = wanted - {i.title for i in all_indexes}
        if missing:
            logger.error(f"Index title(s) not found: {sorted(missing)}")
            return 2
    if args.limit_indexes is not None:
        all_indexes = all_indexes[:args.limit_indexes]
    logger.info(f"Indexes to process: {len(all_indexes)}")

    result = Result()
    for index in all_indexes:
        logger.info(f"Processing index: {index.title}")
        try:
            process_index(index, embedder, chunk_store, vector_store,
                          hash_store, cached_hashes, result, args.dry_run)
        except Exception as e:
            result.fail(index.title, "-", "-", "-", e)
        result.indexes += 1

    logger.info(result.summary())
    return 1 if result.failures else 0


if __name__ == "__main__":
    sys.exit(main())
