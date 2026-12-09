#!/usr/bin/env python
"""site_census.py — read-only library census, run INSIDE a one-off
web container (mounted at /app/otzar-automation/site_census.py).

Prints one JSON object on stdout:

  titles: [{title, author_en, category, segments: {he, en},
            sections_total, sections_embedded, chunks,
            segments_covered: {he, en}}]
  totals: {titles, segments_per_language, es_text_docs,
           chunks, segments_covered_per_language}

Counting methods — the Nov 12, 2026 census methods, kept identical
so numbers reconcile across addenda:

  * segments per language: leaf strings of the Mongo `texts`
    collection's jagged arrays (the count_leaves walk of
    data/census_nekudos_noam.py, over the raw `chapter` field —
    Addendum 68's tooling note), per title per language.
  * ES text docs: the current text index's total document count
    (the figure that must equal 2x segments per language).
  * embedding coverage (Spec B): a section (unit) of a version is
    embedded when chunk_metadata holds chunks chunked from it.
    segments_covered sums the segment counts of embedded sections —
    so "fully caught up" is the exact, checkable statement
    segments_covered == segments in BOTH languages for every title,
    i.e. a library total of 2x segments per language. (Raw chunk
    counts are reported too, but chunks group segments into
    ~1200-char pieces, so chunks != segments by design.)

Writes nothing.
"""

import json
import os
import sys

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")

import django  # noqa: E402

django.setup()

from sefaria.model import Index  # noqa: E402
from sefaria.system.database import db as mongo  # noqa: E402


def count_leaves(node):
    if isinstance(node, str):
        return 1 if node.strip() else 0
    if isinstance(node, dict):
        # named schema: the content is keyed by node name
        return sum(count_leaves(x) for x in node.values())
    if isinstance(node, list):
        return sum(count_leaves(x) for x in node)
    return 0


def section_segment_counts(node):
    """Segment counts of the leaf-parent lists (sections), in
    document order — the order the loader wrote them, which is the
    order of Index.all_section_refs()."""
    out = []

    def walk(n):
        if isinstance(n, list) and n and all(
                isinstance(x, str) for x in n):
            out.append(len([x for x in n if x.strip()]))
        elif isinstance(n, dict):
            # named schema: the content is keyed by node name
            for x in n.values():
                walk(x)
        elif isinstance(n, list):
            for x in n:
                walk(x)

    walk(node)
    return out


def es_text_total():
    try:
        from sefaria.search import get_new_and_current_index_names
        import urllib.request
        names = get_new_and_current_index_names("text") or {}
        current = names.get("current")
        if not current:
            return None
        url = f"http://elasticsearch:9200/{current}/_count"
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.loads(r.read().decode())["count"]
    except Exception as e:  # report, never fail the census over ES
        print(f"es count unavailable: {e}", file=sys.stderr)
        return None


def main():
    from semantic_search.models import ChunkMetadata

    titles = []
    chunk_rows = {}
    for row in ChunkMetadata.objects.all().values(
            "index_title", "version_title", "language",
            "chunked_from_ref"):
        key = (row["index_title"], row["version_title"],
               row["language"])
        chunk_rows.setdefault(key, set()).add(row["chunked_from_ref"])
    chunk_counts = {}
    for row in ChunkMetadata.objects.all().values("index_title"):
        chunk_counts[row["index_title"]] = \
            chunk_counts.get(row["index_title"], 0) + 1

    lang_map = {"he": "he", "en": "en", "hebrew": "he",
                "english": "en"}

    index_titles = [d["title"] for d in
                    mongo.index.find({}, {"title": 1})]
    for title in sorted(index_titles):
        idx = Index().load({"title": title})
        author_en = None
        category = None
        sections_total = 0
        section_refs = []
        if idx is not None:
            try:
                authors = idx.author_objects()
                if authors:
                    author_en = authors[0].get_primary_title("en")
            except Exception:
                pass
            try:
                if idx.categories:
                    category = idx.categories[0].split("/")[-1]
            except Exception:
                pass
            try:
                section_refs = [r.normal()
                                for r in idx.all_section_refs()]
                sections_total = len(section_refs)
            except Exception:
                pass

        segments = {}
        covered = {}
        embedded_by_lang = {}
        for doc in mongo.texts.find({"title": title}):
            lang = doc.get("language")
            if lang not in ("he", "en"):
                continue
            # The jagged array lives under the raw field `chapter`
            # (Addendum 68's tooling note), not `text`.
            text = doc.get("chapter") or []
            segments[lang] = count_leaves(text)
            sec_counts = section_segment_counts(text)
            units = set()
            for (t, vt, lg), refs in chunk_rows.items():
                if t == title and vt == doc.get("versionTitle") \
                        and lang_map.get(lg, lg) == lang:
                    units |= refs
            embedded_by_lang[lang] = \
                embedded_by_lang.get(lang, set()) | units
            cov = 0
            for ref, n in zip(section_refs, sec_counts):
                if ref in units:
                    cov += n
            covered[lang] = cov
        titles.append({
            "title": title,
            "author_en": author_en,
            "category": category,
            "segments": segments,
            "sections_total": sections_total,
            "sections_embedded": {
                lg: len(s) for lg, s in embedded_by_lang.items()},
            "chunks": chunk_counts.get(title, 0),
            "segments_covered": covered,
        })

    totals = {
        "titles": len(titles),
        "segments_per_language": sum(
            t["segments"].get("he", 0) for t in titles),
        "es_text_docs": es_text_total(),
        "chunks": sum(t["chunks"] for t in titles),
        "segments_covered_per_language": sum(
            t["segments_covered"].get("he", 0)
            + t["segments_covered"].get("en", 0) for t in titles),
    }
    print(json.dumps({"titles": titles, "totals": totals},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
