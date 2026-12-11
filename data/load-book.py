#!/usr/bin/env python3
"""Load (or reload) one OpenSefer book into the pinned Sefaria
instance — the general form of the one-off `load_tomer.py` that loaded
Tomer Devorah, following the same upstream patterns it used
(upstream's own tests: sefaria/model/tests/category_test.py for
Term/Category, sefaria/tests/search_dependencies_test.py for
Index + per-chapter TextChunk saves):

- The Index record is created-or-replaced via upstream model calls:
  title (en/he), author (an AuthorTopic, created if missing), the
  book's categories, and a schema DERIVED from the book.json
  structure — one unit -> depth 2 (Chapter/Segment); multiple
  units -> depth 3 (Part/Chapter/Segment). When the unit level is
  a real grouping (the parts-derived / parts-explicit structure
  decisions) AND every unit carries a bilingual title pair
  (title_en + title_he), the schema is instead a SchemaNode whose
  children are named JaggedArrayNodes, one per unit, titled from
  the units' own titles: single-chapter units become depth-1
  nodes (section name Segment), the rest depth-2 nodes (Chapter /
  Segment), and the book's refs take the named form
  ("Title, Node Name 3:2"). A book that does not meet both
  conditions loads with the flat schema exactly as before. Two
  safeguards, both derived from the structure itself, nothing
  hardcoded per book:
  * If EVERY unit holds exactly one chapter, the unit level is
    degenerate — the wrapper produced when a flat chapter text was
    ingested one unit per chapter — and is collapsed, so the book
    loads at depth 2 with its units as its chapters.
  * STRUCTURE GATE: a multi-unit book whose top level is
    presentational noise — at least two-thirds of its units hold
    exactly one chapter AND no unit carries a title of its own —
    would render as a long list of numbered "Part"s that name
    nothing and group almost nothing. Such a book is REFUSED
    (validation failure, nothing written) unless the run passes an
    explicit structure decision: --structure flat (flatten unit +
    chapter into one running chapter level, depth 2) or
    --structure parts (keep depth 3, deliberately). --structure
    flat may also be passed for any other multi-unit book to force
    the flattening. After every load the tool re-reads the saved
    Index and fails loudly if its structure is not the one the run
    decided — in particular, if a "Part" level exists that the run
    did not choose.
- The two versions (Hebrew source edition, our English) are written
  as complete, segment-aligned editions through the text tracker. A reload
  preserves the old editions until both replacements have been saved.
- Search upserts the book and its current segments before pruning stale
  documents for this title. A retry reconciles the live index again.
- Replace semantics for the Index itself: upstream's Index.save()
  refuses to create a second record with an existing title, so a
  reload loads the existing record, mutates its categories /
  authors / schema, rebuilds its derived node tree, and saves it
  back — upstream's own edit path.
- Finally the tool verifies through the site's own API (texts /
  versions / shape endpoints) and prints a plain summary.

Inputs
------
1. A finished pipeline book.json (schema-3): title_en / title_he,
   units[] -> chapters[] -> paragraphs[] -> segments[] with
   {id, he} per segment. English text comes from the segments' own
   "en" field when present on every segment; otherwise from the
   English text files named by the metadata (the pipeline's
   work/out/T*.txt format: blocks headed by `### <segment-id>`).
2. A metadata JSON (see tomer-devorah.metadata.json for a complete
   example):
     title:        {"en": ..., "he": ...}   (must match book.json)
     author:       {"en": ..., "he": ...}   (required; the English
                   display name is normalized at author-topic
                   creation — rabbinic authors get the "R. " prefix
                   unless an honorific form already applies)
     author_not_rabbi: optional true to opt out of that
                   normalization for a non-rabbi author
     author_slug:  optional; derived from author.en if absent
                   (from the name as given, before normalization,
                   so slugs keep the existing convention without
                   an "r-" prefix)
     categories:   [["Mussar"], ["Kabbalah", ...]] — paths in our
                   category tree (a bare string is a 1-level path)
     category_titles: {"Mussar": {"en": ..., "he": ...}, ...} —
                   titles used ONLY if a category must be created;
                   a missing category without titles is an error
     hebrew:       {"version_title": ..., "license": ...,
                    "source": ...} — license is REQUIRED and the
                   load refuses to proceed without it
     english:      {"version_title": "OpenSefer Translation",
                    "source": "OpenSefer", "license": optional}
     english_files: ["en/T*.txt", ...] — globs, resolved relative
                   to the metadata file (not needed when every
                   segment carries its own "en")
     section_names: optional schema override, e.g.
                   ["Chapter", "Segment"]

Validation is total and happens before any write: every problem
found is listed and the tool exits without touching the database.

Run it inside the web container (upstream's standalone-script
pattern, as in scripts/scheduled/reindex_elasticsearch_cronjob.py):

    DJANGO_SETTINGS_MODULE=sefaria.settings PYTHONPATH=/app \
      python /app/data/load-book.py \
        --book /app/otzar-data/<book>/book.json \
        --metadata /app/otzar-data/<book>/<book>.metadata.json \
        [--dry-run] [--structure flat|parts]

--dry-run performs full validation plus read-only database checks
(which categories/author already exist) and prints the plan —
records it would write, with counts — writing nothing.
Verification base URL: OTZAR_VERIFY_BASE_URL (default
https://otzar.rabbihecht.com; falls back to the container's own
http://127.0.0.1:8000 and says so).
"""

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from author_name_normalization import normalize_author_name  # noqa: E402

# ---------------------------------------------------------------- files


def load_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise SystemExit(f"ERROR: {what} not found: {path}")
    except json.JSONDecodeError as e:
        raise SystemExit(f"ERROR: {what} is not valid JSON ({path}): {e}")


def parse_english_files(patterns, base_dir):
    """Parse `### <segment-id>` headed text files -> {id: text}."""
    out, files = {}, []
    root = Path(base_dir).resolve()
    if not isinstance(patterns, list):
        raise ValueError("english_files must be a list of relative patterns")
    for pattern in patterns:
        if not isinstance(pattern, str) or Path(pattern).is_absolute() or ".." in Path(pattern).parts:
            raise ValueError("English files must be inside the staging directory")
        matches = sorted(root.glob(pattern))
        if not matches:
            raise ValueError(f"No English files matched {pattern!r}")
        for path in matches:
            if not path.resolve().is_relative_to(root) or not path.is_file():
                raise ValueError(f"Invalid English file {pattern!r}")
            if path not in files:
                files.append(path)

    def record(sid, lines):
        if sid in out:
            raise ValueError(f"Duplicate English segment id {sid!r}")
        text = "\n".join(lines).strip()
        if not sid or not text:
            raise ValueError(f"Missing English segment id or text at {sid!r}")
        out[sid] = text

    for path in files:
        with path.open(encoding="utf-8") as f:
            cur_id, cur_lines = None, []
            for line in f:
                if line.startswith("### "):
                    if cur_id is not None:
                        record(cur_id, cur_lines)
                    cur_id, cur_lines = line[4:].strip(), []
                elif cur_id is not None:
                    cur_lines.append(line.rstrip("\n"))
            if cur_id is not None:
                record(cur_id, cur_lines)
    return out, files


def slugify(name):
    s = name.lower().replace("&", " and ")
    s = s.replace("'", "").replace("’", "")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return re.sub(r"-+", "-", s)


# ---------------------------------------------------------------- plan


UNIT_TITLE_KEYS = ("title", "title_en", "title_he", "name",
                   "heading", "label")


def unit_title(unit):
    for k in UNIT_TITLE_KEYS:
        v = unit.get(k)
        if isinstance(v, str) and v.strip():
            return v
    return None


def unit_titles(unit):
    """The unit's bilingual title pair (title_en, title_he), each
    None when absent or blank. These are the canonical title
    fields the converter writes; the named-schema decision below
    requires the pair, not just any title-ish key."""
    en = unit.get("title_en")
    he = unit.get("title_he")
    en = en.strip() if isinstance(en, str) and en.strip() else None
    he = he.strip() if isinstance(he, str) and he.strip() else None
    return en, he


def schema_signature(schema):
    """A comparable shape signature for a serialised schema
    dict: flat schemas by (nodeType, depth, sectionNames),
    named schemas by (nodeType, ((node key, node depth), ...)).
    Used to detect a schema shape change across a reload."""
    if not isinstance(schema, dict):
        return None
    if schema.get("nodeType") == "SchemaNode" \
            or schema.get("nodes"):
        return ("SchemaNode", tuple(
            (n.get("key"), n.get("depth"))
            for n in schema.get("nodes") or []))
    return (schema.get("nodeType"), schema.get("depth"),
            tuple(schema.get("sectionNames") or []))


def section_ref(sec):
    """The section's full ref (e.g. 'Tomer Devorah 3' in flat
    mode, 'Nefesh HaChaim, Gate I 5' in named mode)."""
    return sec["ref"]


def segment_ref(sec, i):
    """The full ref of the section's i-th segment (1-based)."""
    return sec["ref"] + sec["seg_join"] + str(i)


def build_plan(book, meta, meta_dir, structure=None):
    """Pure validation + flattening. Returns (plan, errors).

    `structure` is the operator's explicit structure decision:
    None (derive), "flat" (flatten unit+chapter into one running
    chapter level, depth 2), or "parts" (keep the unit level as a
    Part level, depth 3)."""
    errors = []
    plan = {}

    title_en = book.get("title_en")
    title_he = book.get("title_he")
    if not title_en:
        errors.append("book.json: missing title_en")
    if not title_he:
        errors.append("book.json: missing title_he")

    m_title = meta.get("title") or {}
    if m_title.get("en") != title_en:
        errors.append(
            f"metadata title.en {m_title.get('en')!r} does not match "
            f"book.json title_en {title_en!r}")
    if m_title.get("he") != title_he:
        errors.append(
            f"metadata title.he {m_title.get('he')!r} does not match "
            f"book.json title_he {title_he!r}")

    author = meta.get("author") or {}
    if not author.get("en"):
        errors.append("metadata: author.en is required")
    if not author.get("he"):
        errors.append("metadata: author.he is required")
    # Display name normalized for author-topic creation; the slug
    # derives from the name as given, before normalization, so it
    # matches the existing slug convention (isaac-campanton, not
    # r-isaac-campanton). Existing author topics are never renamed:
    # creation below only runs when the slug is missing.
    plan["author"] = {
        **author,
        "en": normalize_author_name(
            author.get("en"),
            not_rabbi=bool(meta.get("author_not_rabbi"))),
    }
    plan["author_slug"] = meta.get("author_slug") or (
        slugify(author["en"]) if author.get("en") else None)

    cats_in = meta.get("categories") or []
    if not isinstance(cats_in, list):
        errors.append("metadata: categories must be a list")
        cats_in = []
    if not cats_in:
        errors.append("metadata: categories is required (non-empty list)")
    categories = []
    for c in cats_in:
        path = c if isinstance(c, list) else [c]
        if not path or not all(isinstance(p, str) and p for p in path):
            errors.append(f"metadata: bad category path {c!r}")
        else:
            categories.append(path)
    plan["categories"] = categories
    if len(categories) > 1:
        errors.append(
            "metadata: this platform's Index model validates a "
            "single category path per book (sefaria/model/text.py "
            "_validate loads exactly one path) -- declare exactly "
            f"one category path, got {len(categories)}: "
            f"{categories}")
    plan["category_titles"] = meta.get("category_titles") or {}

    heb = meta.get("hebrew") or {}
    if not heb.get("version_title"):
        errors.append("metadata: hebrew.version_title is required")
    if not heb.get("license"):
        errors.append(
            "metadata: hebrew.license is REQUIRED — the Hebrew "
            "edition's licence must be recorded before any load")
    plan["hebrew"] = {
        "version_title": heb.get("version_title"),
        "license": heb.get("license"),
        "source": heb.get("source", ""),
    }
    eng = meta.get("english") or {}
    plan["english"] = {
        "version_title": eng.get("version_title",
                                 "OpenSefer Translation"),
        "license": eng.get("license"),
        "source": eng.get("source", "OpenSefer"),
    }

    # ---- legacy brand guard (2026-11-25): the project was renamed
    # Otzar Patuach -> OpenSefer, but per-book metadata written before
    # the rename still carries the old version title / source, and a
    # reload from such a file would silently reintroduce the old name
    # into the reader's version line (it did — 22 live English
    # versions carried it until the 2026-11-25 rename of the version
    # records themselves). Map any legacy value onto its OpenSefer
    # form here, in the one place every load passes through.
    for _v in (plan["hebrew"], plan["english"]):
        for _field in ("version_title", "source"):
            _val = _v.get(_field)
            if _val and "Otzar Patuach" in _val:
                _v[_field] = _val.replace("Otzar Patuach", "OpenSefer")

    units = book.get("units") or []
    if not units:
        errors.append("book.json: no units")

    # ---- shape census: printed for every book, gated on below.
    cpu = [len(u.get("chapters") or []) for u in units]
    hist = {}
    for c in cpu:
        hist[c] = hist.get(c, 0) + 1
    n_units = len(units)
    single_count = hist.get(1, 0)
    units_titled = sum(1 for u in units if unit_title(u))
    plan["shape"] = {
        "n_units": n_units,
        "histogram": hist,
        "total_chapters": sum(cpu),
        "single_count": single_count,
        "units_titled": units_titled,
    }

    # A unit level in which EVERY unit holds exactly one chapter
    # carries no structure: it is the wrapper produced when a flat
    # chapter text was ingested one unit per chapter (e.g. a
    # Sefaria-sourced book whose chapters became pipeline "units").
    # Collapse it — the units ARE the chapters (depth 2). A book
    # with even one multi-chapter unit keeps its real Part level,
    # subject to the structure gate below.
    collapsed = n_units > 1 and all(c == 1 for c in cpu)
    plan["collapsed_unit_level"] = collapsed
    plan["flattened_unit_level"] = False

    # ---- the structure decision.
    if n_units <= 1:
        depth = 2
        plan["structure_decision"] = "single"
        plan["structure_note"] = (
            "one unit — the book loads flat, as chapters (depth 2)")
    elif collapsed:
        depth = 2
        plan["structure_decision"] = "collapsed"
        plan["structure_note"] = (
            "every unit holds exactly one chapter — degenerate "
            "unit level collapsed; the units load as the book's "
            "chapters (depth 2)")
        if structure == "parts":
            plan["structure_note"] += (
                " (--structure parts cannot keep a level that "
                "groups nothing; the collapse stands)")
    elif structure == "flat":
        depth = 2
        plan["flattened_unit_level"] = True
        plan["structure_decision"] = "flat"
        plan["structure_note"] = (
            "--structure flat: unit and chapter levels flattened "
            "into one running chapter level (depth 2); every "
            "chapter keeps its source order and its segments")
    elif (single_count * 3 >= n_units * 2 and units_titled == 0
          and structure != "parts"):
        # STRUCTURE GATE: the top level is presentational noise —
        # predominantly single-child and untitled. It would render
        # as numbered "Part"s that name nothing and group almost
        # nothing. Refuse; the operator must decide explicitly.
        depth = 3
        plan["structure_decision"] = "gated"
        plan["structure_note"] = "structure gate tripped"
        errors.append(
            "STRUCTURE GATE: this book's unit level is "
            "presentational noise — "
            f"{single_count} of {n_units} units hold exactly one "
            "chapter and no unit carries a title — so loading it "
            "at depth 3 would present numbered 'Part's that name "
            "nothing and group almost nothing. The load is refused "
            "until the run passes an explicit structure decision: "
            "--structure flat (flatten unit+chapter into one "
            "running chapter level, depth 2) or --structure parts "
            "(keep the Part level, deliberately).")
    elif structure == "parts":
        depth = 3
        plan["structure_decision"] = "parts-explicit"
        plan["structure_note"] = (
            "--structure parts: the unit level loads as a Part "
            "level (depth 3), by explicit decision")
    else:
        depth = 3
        plan["structure_decision"] = "parts-derived"
        plan["structure_note"] = (
            "the units are real groupings (multi-chapter units, "
            "not predominantly single-child) — they load as a Part "
            "level (depth 3)")
    # ---- the named-schema decision. A depth-3 book whose unit
    # level is a real grouping (parts-derived, or parts by explicit
    # decision) loads as a SchemaNode of named nodes when EVERY
    # unit carries a bilingual title pair — the titles are the
    # book's own, recorded in its data. Anything less (a missing
    # pair anywhere, a section_names override, any other structure
    # decision) keeps the flat JaggedArrayNode schema unchanged.
    plan["schema_mode"] = "flat"
    plan["nodes"] = None
    if depth == 3 and plan["structure_decision"] in (
            "parts-derived", "parts-explicit") \
            and not meta.get("section_names"):
        pairs = [unit_titles(u) for u in units]
        if all(en and he for en, he in pairs):
            keys = [en for en, _ in pairs]
            bad = [en for en in keys
                   if "-" in en
                   or any(ord(c) > 127 for c in en)]
            if len(set(keys)) != len(keys):
                errors.append(
                    "book.json: unit title_en values are not "
                    "unique — named schema nodes need distinct "
                    f"titles, got {keys}")
            elif bad:
                # The platform's title validation rejects
                # hyphens and non-ASCII characters in a primary
                # English title — and it does so at Index save
                # time, after the old text has been replaced.
                # Fail here, at plan time, before anything is
                # written.
                errors.append(
                    "book.json: unit title_en values the schema "
                    "validation would reject (a primary English "
                    "title may not contain hyphens or non-ASCII "
                    f"characters): {bad}")
            else:
                plan["schema_mode"] = "named"
                plan["nodes"] = [{
                    "key": en,
                    "title_en": en,
                    "title_he": he,
                    "depth": 1 if n_ch == 1 else 2,
                    "sectionNames": (["Segment"] if n_ch == 1
                                     else ["Chapter", "Segment"]),
                    "chapters": n_ch,
                } for (en, he), n_ch in zip(pairs, cpu)]
                plan["structure_note"] += (
                    " — every unit carries a bilingual title, so "
                    "the unit level loads as named schema nodes")

    default_names = (["Part", "Chapter", "Segment"] if depth == 3
                     else ["Chapter", "Segment"])
    plan["section_names"] = meta.get("section_names") or default_names
    if len(plan["section_names"]) != depth:
        errors.append(
            f"metadata: section_names {plan['section_names']!r} has "
            f"{len(plan['section_names'])} entries but the book's "
            f"structure needs {depth}")
    plan["depth"] = depth
    plan["title_en"], plan["title_he"] = title_en, title_he

    # Flatten: sections = leaf-parent nodes (chapters), each an
    # ordered list of (seg_id, he, en|None).
    sections = []          # [{ref_suffix, he: [...], en: [...]|None}]
    seen_ids = set()
    total = 0
    flat_chapter = 0       # running chapter number at depth 2
    for u_i, unit in enumerate(units, start=1):
        chapters = unit.get("chapters") or []
        if not chapters:
            errors.append(f"book.json: unit {u_i} has no chapters")
        for c_i, chapter in enumerate(chapters, start=1):
            flat_chapter += 1
            segs = []
            for para in chapter.get("paragraphs") or []:
                for seg in para.get("segments") or []:
                    sid = seg.get("id")
                    if not sid:
                        errors.append("book.json: a segment has no id")
                        continue
                    if sid in seen_ids:
                        errors.append(
                            f"book.json: duplicate segment id {sid}")
                    seen_ids.add(sid)
                    if not (seg.get("he") or "").strip():
                        errors.append(
                            f"book.json: segment {sid} has no Hebrew")
                    segs.append((sid, seg.get("he", ""),
                                 seg.get("en")))
                    total += 1
            if not segs:
                errors.append(
                    f"book.json: chapter {c_i} of unit {u_i} is empty")
            suffix = (f"{u_i}:{c_i}" if depth == 3
                      else f"{flat_chapter}")
            if plan["schema_mode"] == "named":
                node = plan["nodes"][u_i - 1]
                if node["depth"] == 1:
                    sec_ref = f"{title_en}, {node['key']}"
                    seg_join = " "
                else:
                    sec_ref = (f"{title_en}, {node['key']} {c_i}")
                    seg_join = ":"
            else:
                sec_ref = f"{title_en} {suffix}"
                seg_join = ":"
            sections.append({"suffix": suffix, "segments": segs,
                             "ref": sec_ref, "seg_join": seg_join})
    plan["sections"] = sections
    plan["total_segments"] = total

    # English: from the segments themselves, or from files.
    have_en = all(s[2] is not None and str(s[2]).strip()
                  for sec in sections for s in sec["segments"])
    plan["english_source_desc"] = None
    if not have_en:
        patterns = meta.get("english_files") or []
        if not patterns:
            errors.append(
                "English text: segments do not all carry 'en', and "
                "metadata names no english_files to read it from")
        else:
            try:
                en_map, files = parse_english_files(patterns, meta_dir)
            except (OSError, ValueError) as e:
                errors.append(str(e))
                return plan, errors
            missing = [sid for sec in sections for sid, _, _ in
                       sec["segments"] if sid not in en_map]
            extra = [sid for sid in en_map if sid not in seen_ids]
            if missing:
                errors.append(
                    f"English files: {len(missing)} segment ids have "
                    f"no English (first: {missing[0]})")
            if extra:
                errors.append(
                    f"English files: {len(extra)} ids match no "
                    f"segment (first: {extra[0]})")
            if not missing and not extra:
                plan["english_source_desc"] = (
                    f"{len(files)} file(s), {len(en_map)} segments")
                for sec in sections:
                    sec["segments"] = [
                        (sid, he, en_map[sid])
                        for sid, he, _ in sec["segments"]]
    else:
        plan["english_source_desc"] = "segment 'en' fields in book.json"

    return plan, errors


def edition_chapter(plan, lang, sanitize):
    """Build the complete Version.chapter, including depth-one named leaves."""
    field = 1 if lang == "he" else 2
    chapters = [sanitize([seg[field] for seg in sec["segments"]]) for sec in plan["sections"]]
    if plan["depth"] == 2:
        return chapters
    if plan["schema_mode"] == "named":
        grouped = {}
        offset = 0
        for node in plan["nodes"]:
            parts = chapters[offset:offset + node["chapters"]]
            grouped[node["key"]] = parts[0] if node["depth"] == 1 else parts
            offset += node["chapters"]
        return grouped
    grouped = []
    for section, chapter in zip(plan["sections"], chapters):
        if section["suffix"].endswith(":1"):
            grouped.append([])
        grouped[-1].append(chapter)
    return grouped


def print_plan(plan, db_state=None):
    t = plan["title_en"]
    print(f"BOOK: {t} / {plan['title_he']}")
    print(f"  author: {plan['author'].get('en')} / "
          f"{plan['author'].get('he')} (slug: {plan['author_slug']})")
    print(f"  categories: "
          f"{[' / '.join(c) for c in plan['categories']]}")
    if plan.get("schema_mode") == "named":
        print(f"  schema: SchemaNode with {len(plan['nodes'])} "
              f"named nodes")
        for node in plan["nodes"]:
            print(f"    node {node['key']!r} / {node['title_he']} "
                  f"— depth {node['depth']}, "
                  f"{node['chapters']} chapter(s)")
    else:
        print(f"  schema: JaggedArrayNode depth {plan['depth']}, "
              f"sections {plan['section_names']}")
    sh = plan.get("shape") or {}
    if sh:
        hist_str = ", ".join(
            f"{c} chapter(s) x {n} unit(s)"
            for c, n in sorted(sh["histogram"].items()))
        print(f"  shape: {sh['n_units']} unit(s), "
              f"{sh['total_chapters']} chapter(s) — chapters per "
              f"unit: {hist_str}; single-chapter units: "
              f"{sh['single_count']}/{sh['n_units']}; units "
              f"carrying titles: {sh['units_titled']}")
    if plan.get("structure_note"):
        print(f"  structure decision: {plan['structure_note']}")
    for sec in plan["sections"]:
        print(f"    section {sec['ref']}: "
              f"{len(sec['segments'])} segments")
    print(f"  total segments per language: {plan['total_segments']}")
    print(f"  Hebrew version: {plan['hebrew']['version_title']!r} "
          f"(license: {plan['hebrew']['license']}, "
          f"source: {plan['hebrew']['source'] or '-'})")
    print(f"  English version: {plan['english']['version_title']!r} "
          f"(source: {plan['english']['source'] or '-'}) "
          f"— from {plan['english_source_desc']}")
    if db_state:
        print("  database state:")
        for line in db_state:
            print(f"    {line}")


# ---------------------------------------------------------------- main


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--book", required=True)
    ap.add_argument("--metadata", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-embed", action="store_true",
                    help="skip step 10 (the semantic-search embed of "
                         "this title with the local embedder). The "
                         "embed is change-detected, so a later plain "
                         "re-run or a standalone embed_library_local.py "
                         "run covers the title; --no-embed exists for "
                         "loads done while the embedder service is "
                         "known to be down.")
    ap.add_argument("--structure", choices=["flat", "parts"],
                    default=None,
                    help="explicit structure decision for a "
                         "multi-unit book: 'flat' flattens "
                         "unit+chapter into one running chapter "
                         "level (depth 2); 'parts' keeps the unit "
                         "level as a Part level (depth 3). Required "
                         "when the structure gate trips.")
    args = ap.parse_args()

    book = load_json(args.book, "book.json")
    meta = load_json(args.metadata, "metadata")
    meta_dir = os.path.dirname(os.path.abspath(args.metadata))
    plan, errors = build_plan(book, meta, meta_dir,
                              structure=args.structure)
    if errors:
        print("VALIDATION FAILED — nothing was written:")
        for e in errors:
            print(f"  - {e}")
        return 2
    print("validation: OK")

    # Django bootstrap (upstream standalone-script pattern).
    import django
    django.setup()
    import logging
    logging.getLogger("elasticsearch").setLevel(logging.WARNING)

    from sefaria.model import (Category, Index, Ref, Term,
                               VersionState, library)
    from sefaria.model.topic import AuthorTopic
    from sefaria.system.database import db as mongo

    title = plan["title_en"]

    # ---- read-only state checks (also the last pre-write gate)
    state = []
    cats_to_create = []
    for path in plan["categories"]:
        for lvl in range(1, len(path) + 1):
            sub = path[:lvl]
            if Category().load({"path": sub}) is None:
                leaf = sub[-1]
                titles = plan["category_titles"].get(leaf)
                if not titles or not titles.get("en") \
                        or not titles.get("he"):
                    print("VALIDATION FAILED — nothing was written:")
                    print(f"  - category {' / '.join(sub)} does not "
                          f"exist and metadata category_titles has no "
                          f"en+he titles for {leaf!r} to create it")
                    return 2
                if sub not in cats_to_create:
                    cats_to_create.append(sub)
                state.append(f"category {' / '.join(sub)}: "
                             f"will CREATE")
            else:
                state.append(f"category {' / '.join(sub)}: exists")
    author_exists = AuthorTopic().load(
        {"slug": plan["author_slug"]}) is not None
    state.append(f"author topic {plan['author_slug']!r}: "
                 f"{'exists' if author_exists else 'will CREATE'}")
    old_index = Index().load({"title": title})
    state.append(f"index {title!r}: "
                 f"{'exists — will REPLACE' if old_index else 'new'}")
    n_old_versions = mongo.texts.count_documents({"title": title})
    state.append(f"version documents for the title: {n_old_versions}"
                 f"{' — will be replaced' if n_old_versions else ''}")

    print_plan(plan, state)
    if args.dry_run:
        print("DRY RUN — plan only; nothing was written.")
        return 0

    from elasticsearch.helpers import scan
    from sefaria import tracker
    from sefaria.model import Version
    from sefaria.search import (TextIndexer,
                                es_client, get_search_categories, make_book_index_document, make_text_doc_id,
                                get_new_and_current_index_names,
                                )

    text_index = get_new_and_current_index_names("text")["alias"]
    book_index = get_new_and_current_index_names("book")["alias"]
    # Old deployments indexed the category path, but did not populate index_title.
    paths = set()
    if old_index:
        paths.add("/".join([*get_search_categories(Ref(title), old_index.categories), title]))

    # ---- 2. categories
    for sub in cats_to_create:
        leaf = sub[-1]
        titles = plan["category_titles"][leaf]
        if Term().load({"name": leaf}) is None:
            term = Term()
            term.add_primary_titles(titles["en"], titles["he"])
            term.name = titles["en"]
            term.save()
        cat = Category()
        cat.path = sub
        cat.add_shared_term(leaf)
        cat.save()
        print(f"category created: {' / '.join(sub)}")

    # ---- 3. author topic
    if not author_exists:
        author = AuthorTopic({
            "slug": plan["author_slug"],
            "titles": [
                {"lang": "en", "text": plan["author"]["en"],
                 "primary": True},
                {"lang": "he", "text": plan["author"]["he"],
                 "primary": True},
            ],
        })
        author.save()
        print(f"author topic created: {plan['author_slug']}")

    # ---- 5. the Index record: create, or mutate-and-save the
    # existing record (upstream refuses a second record per title)
    book_titles = [
        {"lang": "en", "text": title, "primary": True},
        {"lang": "he", "text": plan["title_he"], "primary": True},
    ]
    if plan["schema_mode"] == "named":
        schema = {
            "key": title,
            "nodeType": "SchemaNode",
            "titles": book_titles,
            "nodes": [{
                "key": node["key"],
                "nodeType": "JaggedArrayNode",
                "titles": [
                    {"lang": "en", "text": node["title_en"],
                     "primary": True},
                    {"lang": "he", "text": node["title_he"],
                     "primary": True},
                ],
                "depth": node["depth"],
                "sectionNames": node["sectionNames"],
                "addressTypes": ["Integer"] * node["depth"],
            } for node in plan["nodes"]],
        }
    else:
        schema = {
            "titles": book_titles,
            "nodeType": "JaggedArrayNode",
            "depth": plan["depth"],
            "sectionNames": plan["section_names"],
            "addressTypes": ["Integer"] * plan["depth"],
            "key": title,
        }
    # The pre-load schema's shape, for the named-mode shape-change
    # handling in step 5b (None when there is no existing index).
    old_signature = schema_signature(old_index.schema) if old_index else None
    shape_changed = old_index is not None and schema_signature(schema) != old_signature
    cat_paths = plan["categories"][0]
    existing_index = old_index
    if existing_index is not None:
        # Alternate root titles may have been added by the site's link importer.
        for alternate in existing_index.schema.get("titles", []):
            if not alternate.get("primary") and alternate["text"] not in {t["text"] for t in book_titles}:
                book_titles.append(alternate)
        existing_index.categories = cat_paths
        existing_index.authors = [plan["author_slug"]]
        existing_index.schema = schema
        existing_index._set_derived_attributes()
        existing_index.save()
        print(f"index replaced: {title!r}")
    else:
        Index({"title": title, "categories": cat_paths,
               "authors": [plan["author_slug"]],
               "schema": schema}).save()
        print(f"index saved: {title!r}")

    # Each save replaces a whole Mongo document. Keep both current editions
    # readable until their replacements exist, then retire superseded editions.
    editions = [(lang, plan[key]) for lang, key in (("he", "hebrew"), ("en", "english"))]
    wanted = {(lang, edition["version_title"]) for lang, edition in editions}
    for lang, edition in editions:
        doc = {"title": title, "language": lang, "versionTitle": edition["version_title"],
               "versionSource": edition["source"], "isPrimary": lang == "he",
               "chapter": edition_chapter(plan, lang, Version.sanitize_text)}
        if edition.get("license"):
            doc["license"] = edition["license"]
        tracker.modify_version(int(os.environ.get("OTZAR_IMPORT_USER_ID", "0")), doc, patch=False, replace_chapter=True,
                               recount=False, schema_changed=shape_changed, method="API", skip_links=True)
    for version in library.get_index(title).versionSet():
        if (version.language, version.versionTitle) not in wanted:
            # The full reconciliation below handles ES even for a retired schema.
            mongo.texts.delete_one({"_id": version._id})

    state = VersionState(title)
    nodes = library.get_index(title).nodes
    if shape_changed or (nodes.children and any(node.key not in state.content for node in nodes.children)):
        state.content = nodes.create_content(lambda _: {})
    state.refresh()
    library.rebuild_toc()

    # Upsert the current documents before removing stale ones. Read ES itself
    # so a failed earlier pass can be retried even after a Mongo version rename.
    index_obj = library.get_index(title)
    search_ready = all(es_client.indices.exists_alias(name=alias) for alias in (text_index, book_index))
    if not search_ready:
        print("search: run the text and book index builds to initialize the search aliases for this library")
    else:
        book_doc = make_book_index_document(index_obj)
        if not book_doc:
            raise RuntimeError(f"Could not build the search document for {title!r}")
        es_client.index(index=book_index, id=title, document=book_doc)
        paths.add("/".join([*get_search_categories(Ref(title), index_obj.categories), title]))
        current_ids = set()
        for lang, edition in editions:
            vtitle = edition["version_title"]
            version = Version().load({"title": title, "language": lang, "versionTitle": vtitle})
            for sec in plan["sections"]:
                for i in range(1, len(sec["segments"]) + 1):
                    oref = Ref(segment_ref(sec, i))
                    TextIndexer.index_ref(text_index, oref, vtitle, lang, version.languageFamilyName, version.isPrimary)
                    current_ids.add(make_text_doc_id(oref.normal(), vtitle, lang))
        es_client.indices.refresh(index=text_index)
        query = {"bool": {"should": [{"term": {"index_title": title}}, {"terms": {"path": sorted(paths)}}]}}
        for hit in scan(es_client, index=text_index, query={"query": query, "_source": False}):
            if hit["_id"] not in current_ids:
                es_client.options(ignore_status=404).delete(index=text_index, id=hit["_id"])
        print(f"search: reconciled {len(current_ids)} segment documents for {title!r}")

    # ---- 8. verify through the API
    ok = verify(plan) and search_ready

    # ---- 9. post-load structure assertion (straight from the
    # saved Index record, independent of the API layer)
    ok = assert_structure(plan, mongo) and ok

    # ---- 10. semantic search: embed this title with the local
    # embedder (Addendum 64 — the owner's stated priority: future
    # imports are covered automatically). The embed job is
    # change-detected and prunes stale units, so a reload re-embeds
    # exactly the sections whose text changed. A failure here does
    # not undo the load, but it fails the run loudly: a book that
    # loaded without embedding would be silently invisible to
    # semantic search.
    if args.no_embed:
        print("embed: SKIPPED (--no-embed) — run "
              "embed_library_local.py to cover this title")
    elif args.dry_run:
        print("embed: skipped (dry run)")
    else:
        import subprocess
        embed_script = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "embed_library_local.py")
        print(f"embed: embedding {title!r} via {embed_script}")
        proc = subprocess.run(
            [sys.executable, embed_script, "--index-title", title])
        if proc.returncode != 0:
            print(f"embed: FAILED (exit {proc.returncode}) — the load "
                  f"itself stands, but {title!r} is not covered by "
                  f"semantic search until embed_library_local.py "
                  f"succeeds for it")
            ok = False
        else:
            print(f"embed: {title!r} embedded — OK")

    print("LOAD COMPLETE" if ok else
          "LOAD FINISHED WITH VERIFICATION FAILURES (see above)")
    return 0 if ok else 1


def verify(plan):
    import urllib.error
    title = plan["title_en"]
    title_url = urllib.parse.quote(title.replace(" ", "_"), safe="")
    base = os.environ.get("OTZAR_VERIFY_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    print(f"verify: against {base}")

    def get(path):
        with urllib.request.urlopen(base + path, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))

    ok = True
    # versions: exactly the two expected
    try:
        versions = get(f"/api/texts/versions/{title_url}")
        got = {(v["language"], v["versionTitle"]) for v in versions}
        want = {("he", plan["hebrew"]["version_title"]),
                ("en", plan["english"]["version_title"])}
        print(f"verify: versions {sorted(got)} — "
              f"{'OK' if got == want else 'MISMATCH, want ' + str(sorted(want))}")
        ok &= got == want
    except Exception as e:
        print(f"verify: versions check failed: {e}")
        ok = False
    # segment counts on the first and last sections, both languages
    for sec in (plan["sections"][0], plan["sections"][-1]):
        ref = urllib.parse.quote(sec["ref"].replace(" ", "_").replace(":", "."), safe="")
        try:
            data = get(f"/api/texts/{ref}?lang=bi")
            n_en = len(data.get("text") or [])
            n_he = len(data.get("he") or [])
            want_n = len(sec["segments"])
            good = n_en == want_n and n_he == want_n
            print(f"verify: {ref} — en {n_en}, he {n_he}, "
                  f"want {want_n} — {'OK' if good else 'MISMATCH'}")
            ok &= good
        except Exception as e:
            print(f"verify: texts check for {ref} failed: {e}")
            ok = False
    # category membership + top-level count via the shape endpoint
    try:
        shape = get(f"/api/shape/{title_url}")
        entry = shape[0] if isinstance(shape, list) and shape else {}
        leaf = plan["categories"][0][-1]
        got_cat = entry.get("section")
        good = entry.get("book") == title and got_cat == leaf
        print(f"verify: shape — book {entry.get('book')!r}, "
              f"category {got_cat!r}, want {leaf!r} — "
              f"{'OK' if good else 'MISMATCH'}")
        ok &= good
        if plan.get("schema_mode") == "named":
            good_cx = bool(entry.get("isComplex"))
            print(f"verify: shape isComplex — "
                  f"{entry.get('isComplex')} — "
                  f"{'OK' if good_cx else 'MISMATCH'}")
            ok &= good_cx
            node_entries = entry.get("chapters") or []
            got_nodes = [n.get("length") for n in node_entries
                         if isinstance(n, dict)]
            want_nodes = [node["chapters"] for node in plan["nodes"]]
            good_nodes = got_nodes == want_nodes
            print(f"verify: shape node chapter counts — "
                  f"{got_nodes}, want {want_nodes} — "
                  f"{'OK' if good_nodes else 'MISMATCH'}")
            ok &= good_nodes
            want_len = plan["shape"]["total_chapters"]
            got_len = entry.get("length")
            good_len = got_len == want_len
            print(f"verify: shape total chapters — {got_len}, "
                  f"want {want_len} — "
                  f"{'OK' if good_len else 'MISMATCH'}")
            ok &= good_len
        else:
            want_len = (plan["shape"]["n_units"]
                        if plan["depth"] == 3
                        else plan["shape"]["total_chapters"])
            got_len = entry.get("length")
            good_len = got_len == want_len
            print(f"verify: shape top-level count — {got_len}, want "
                  f"{want_len} ({'Part' if plan['depth'] == 3 else 'Chapter'}"
                  f" level) — {'OK' if good_len else 'MISMATCH'}")
            ok &= good_len
    except Exception as e:
        print(f"verify: shape check failed: {e}")
        ok = False
    return ok


def assert_structure(plan, mongo):
    """Post-load assertion, read straight from the saved Index
    record: the structure on the site must be the structure this
    run decided — above all, no "Part" level the run did not
    choose (derived from real groupings, or passed explicitly)."""
    title = plan["title_en"]
    doc = mongo.index.find_one({"title": title})
    if doc is None:
        print(f"assert: no Index record found for {title!r}")
        return False
    schema = doc.get("schema") or {}
    if plan.get("schema_mode") == "named":
        ok = True
        if schema.get("nodeType") not in ("SchemaNode", None) \
                or not schema.get("nodes"):
            print(f"assert: saved schema nodeType is "
                  f"{schema.get('nodeType')!r} with "
                  f"{len(schema.get('nodes') or [])} nodes, "
                  f"but this run decided a named SchemaNode "
                  f"— MISMATCH")
            ok = False
        got_nodes = schema.get("nodes") or []
        if len(got_nodes) != len(plan["nodes"]):
            print(f"assert: saved schema has {len(got_nodes)} "
                  f"nodes, want {len(plan['nodes'])} — MISMATCH")
            ok = False
        else:
            for got, want in zip(got_nodes, plan["nodes"]):
                titles = {t.get("lang"): t.get("text")
                          for t in got.get("titles") or []
                          if t.get("primary")}
                if got.get("key") != want["key"] \
                        or got.get("depth") != want["depth"] \
                        or got.get("sectionNames") != \
                        want["sectionNames"] \
                        or titles.get("en") != want["title_en"] \
                        or titles.get("he") != want["title_he"]:
                    print(f"assert: node mismatch — saved "
                          f"{got.get('key')!r} depth "
                          f"{got.get('depth')} "
                          f"{got.get('sectionNames')} titles "
                          f"{titles}, want {want['key']!r} depth "
                          f"{want['depth']} "
                          f"{want['sectionNames']} "
                          f"{{'en': {want['title_en']!r}, "
                          f"'he': {want['title_he']!r}}}")
                    ok = False
                if "Part" in (got.get("sectionNames") or []):
                    print(f"assert: node {want['key']!r} carries "
                          f"a 'Part' section name — a Part level "
                          f"exists that the run did not choose")
                    ok = False
        if ok:
            print(f"assert: saved schema is the named SchemaNode "
                  f"this run decided ({len(plan['nodes'])} nodes) "
                  f"— OK")
        return ok
    got_depth = schema.get("depth")
    got_names = schema.get("sectionNames")
    ok = True
    if got_depth != plan["depth"] or got_names != plan["section_names"]:
        print(f"assert: saved schema is depth {got_depth} "
              f"{got_names}, but this run decided depth "
              f"{plan['depth']} {plan['section_names']} — MISMATCH")
        ok = False
    if "Part" in (got_names or []) and \
            plan["structure_decision"] not in (
                    "parts-derived", "parts-explicit"):
        print(f"assert: saved schema has a 'Part' level but this "
              f"run's structure decision was "
              f"{plan['structure_decision']!r} — a Part level "
              f"exists that the run did not choose")
        ok = False
    if ok:
        print(f"assert: saved schema matches the run's decision "
              f"({plan['structure_decision']}: depth {got_depth}, "
              f"{got_names}) — OK")
    return ok


if __name__ == "__main__":
    sys.exit(main())
