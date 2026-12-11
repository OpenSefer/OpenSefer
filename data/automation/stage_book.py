#!/usr/bin/env python3
"""stage_book.py — the ONE canonical staging converter (Spec A.4).

Converts a book workspace from Otzar-Patuach/translations into the
staging shape that load-book.py already consumes:

    <staging>/<slug>.metadata.json
    <staging>/book.json            (schema-3: units -> chapters ->
                                    paragraphs -> segments {id, he, en})
    <staging>/en/*.txt             (only when the English lives in
                                    files, named by the metadata)

The loader's input contract is unchanged; nothing here knows about
the site, Django, or the database. Pure files in, files out.

Per-book differences are declared in a small config file inside the
book's workspace — `site.json` — never hard-coded by book name in
this converter. A workspace without a site.json is not loadable by
the automation (the ingest poller reports it; it does not guess).

Shapes handled (the `shape` key of site.json):

  schema3     The pipeline's own shape: a book.json whose units are
              already loader-shaped (segment Hebrew in place; English
              inline on the segments or in `### <id>`-headed text
              files). Also covers prebuilt schema-3 book.json files
              sitting in a workspace subdirectory (book_json path is
              config). The converter injects the titles from the
              config when the file lacks them, copies the English
              files into the staging dir, and applies the markup pass.
              An optional `regroup` declaration in the shape options
              repartitions the book's chapters into differently
              grouped, bilingually titled units at staging time —
              the site's presentation division of a book whose
              source units are, say, its daf sides — under an
              exact-partition check (every source chapter assigned
              to exactly one declared node, or the conversion
              refuses). The source file itself is never rewritten;
              segment objects are carried over untouched.
  flat-items  Zone-interleaved works of the Tal Oros family: one flat
              list of items (fields id / he / part / chapter / type,
              zones interleaved in source order) plus an en.json
              id->English map. Items are grouped into units/chapters
              by consecutive (part, chapter) runs in file order — the
              source order IS the reading order. One item = one
              paragraph with one segment.
  md-pairs    Paragraph-aligned bilingual pairs of the Nekudos
              HaKesef family: batches of <id>_hebrew.md /
              <id>_english.md files whose tagged blocks pair
              positionally (the bundle's nkmark format). Units are
              the edition's parts, declared in the config by start
              page; [H1] blocks open chapters.
  rows        Partial selections of the Noam Elimelech family: a
              build bundle whose data/book.json holds `parshiyos` —
              each parsha a unit, each piece a chapter, each bilingual
              row one segment. Emphasis is converted with the bundle's
              OWN reference parser (tools/inline.py in the workspace),
              exactly as the bundle's print build does it. Items that
              exist in English only (stories, singles, epigraphs) are
              dropped and recorded — the loader requires Hebrew on
              every segment.
  unsupported The workspace has no converter-supported loadable
              source yet. The converter refuses, naming the reason
              recorded in the config. (The poller turns this into a
              loud CONVERTER GAP report entry, never a silent skip.)

Markup: for shapes schema3 / flat-items / md-pairs, the staged
book.json (and any staged English .txt files) pass through
markup_to_html.py — the staging-boundary asterisk->HTML converter
(Addenda 53/61) — because the pipeline sources carry `**...**` as
print typesetting input and must never be rewritten in place, while
the site renders segment text as HTML. The `rows` shape does NOT get
the pass: its bundle parser already produced HTML.

Drops (A.4): anything the converter drops — figure items, empty
segments, English-only items, untranscribed front matter declared in
the config — is itemised in the returned report and written into the
staged book.json's `apparatus_not_loaded`. Silent drops are a defect.

Usage:
    stage_book.py --workspace DIR --out DIR [--source-ref STR]
    stage_book.py --workspace DIR --check     (validate only)

Exit codes: 0 = staged OK; 2 = config/conversion error (nothing
written to --out in that case: staging is built in a temp dir and
moved into place only on success).
"""

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import markup_to_html  # noqa: E402  (the Addendum 53/61 staging converter)


class ConvertError(Exception):
    pass


# ---------------------------------------------------------------- config


def load_site_config(workspace: Path) -> dict:
    cfg_path = workspace / "site.json"
    if not cfg_path.is_file():
        raise ConvertError(
            f"no site.json in {workspace} — the automation does not "
            "guess a book's site metadata or shape; add a site.json "
            "(see data/automation/README.md)")
    if cfg_path.is_symlink():
        raise ConvertError("site.json must be a regular workspace file")
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ConvertError(f"site.json is not valid JSON: {e}")
    if not isinstance(cfg, dict):
        raise ConvertError("site.json must be an object")
    for key in ("slug", "shape", "title", "metadata"):
        if key not in cfg:
            raise ConvertError(f"site.json: missing required key {key!r}")
    for value in (cfg["slug"], staged_as(cfg)):
        if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", value):
            raise ConvertError("slug and staged_as must each be a single directory name")
    for field in ("metadata", "title", "shape_options"):
        if not isinstance(cfg.get(field, {}), dict):
            raise ConvertError(f"site.json: {field} must be an object")
    if not isinstance(cfg["shape"], str):
        raise ConvertError("site.json: shape must be a string")
    for key in ("author", "hebrew"):
        if not isinstance(cfg["metadata"].get(key), dict):
            raise ConvertError(f"site.json: metadata.{key} must be an object")
    options = opts(cfg)
    patterns = options.get("english_files", [])
    if not isinstance(patterns, list):
        raise ConvertError("english_files must be a list of patterns")
    for value in [*(options[k] for k in ("book_json", "en_json", "batches_dir", "batches_index",
                                         "tools_dir", "parser_dir") if k in options), *patterns]:
        if not isinstance(value, str) or Path(value).is_absolute() or ".." in Path(value).parts:
            raise ConvertError("book input paths must be relative to the workspace")
    if not cfg["title"].get("en") or not cfg["title"].get("he"):
        raise ConvertError("site.json: title.en and title.he are required")
    meta = cfg["metadata"]
    heb = meta.get("hebrew") or {}
    if not heb.get("license"):
        raise ConvertError(
            "site.json: metadata.hebrew.license is required — a book "
            "is never staged without its licence recorded")
    if not (meta.get("author") or {}).get("en"):
        raise ConvertError("site.json: metadata.author.en is required")
    return cfg


def opts(cfg) -> dict:
    return cfg.get("shape_options") or {}


def staged_as(cfg) -> str:
    return cfg.get("staged_as") or cfg["slug"]


def new_report(cfg) -> dict:
    return {
        "slug": cfg["slug"],
        "staged_as": staged_as(cfg),
        "shape": cfg["shape"],
        "segments": 0,
        "chapters": 0,
        "units": 0,
        "drops": [],          # [{what, why}] -> apparatus_not_loaded
        "dropped_items": [],  # [source ids / names of dropped items]
        "markup": None,
        "errors": [],
    }


def add_drop(report, what, why, items=None):
    report["drops"].append({"what": what, "why": why})
    if items:
        report["dropped_items"] += list(items)


# ---------------------------------------------------------------- helpers


def count_segments(units) -> int:
    return sum(len(p["segments"]) for u in units
               for c in u["chapters"] for p in c["paragraphs"])


def base_book(cfg, provenance: str) -> dict:
    book = {
        "schema": 3,
        "title_en": cfg["title"]["en"],
        "title_he": cfg["title"]["he"],
    }
    ar = cfg.get("author_record") or {}
    if ar.get("en"):
        book["author"] = ar["en"]
    if ar.get("he"):
        book["author_he"] = ar["he"]
    if cfg.get("source_record"):
        book["source"] = cfg["source_record"]
    book["review_label"] = cfg.get("review_label", "draft")
    book["provenance"] = provenance
    return book


def apply_markup(book_path: Path, txt_paths, report):
    """The Addendum 53/61 staging-boundary markup pass, in place."""
    rep = {"bold": 0, "bolditalic": 0, "italic": 0, "strings": 0,
           "flagged": []}
    new_obj, _title = markup_to_html.process_book_json(book_path, rep)
    text = json.dumps(new_obj, ensure_ascii=False, indent=1)
    if text != book_path.read_text(encoding="utf-8"):
        bak = book_path.with_suffix(book_path.suffix + ".bak-m2h")
        if not bak.exists():
            bak.write_bytes(book_path.read_bytes())
        book_path.write_text(text, encoding="utf-8")
    for tp in txt_paths:
        rep_t = {"bold": 0, "bolditalic": 0, "italic": 0, "strings": 0,
                 "flagged": []}
        new_text = markup_to_html.process_txt(tp, rep_t)
        if new_text != tp.read_text(encoding="utf-8"):
            bak = tp.with_suffix(tp.suffix + ".bak-m2h")
            if not bak.exists():
                bak.write_bytes(tp.read_bytes())
            tp.write_text(new_text, encoding="utf-8")
        for k in ("bold", "bolditalic", "italic", "strings"):
            rep[k] += rep_t[k]
        rep["flagged"] += rep_t["flagged"]
    report["markup"] = {
        "strings_changed": rep["strings"], "bold": rep["bold"],
        "bolditalic": rep["bolditalic"], "italic": rep["italic"],
        "flagged": [f"{s} [{l}] {w}" for s, l, w, _ in rep["flagged"]],
    }


def write_metadata(cfg, out_dir: Path) -> Path:
    meta = dict(cfg["metadata"])
    meta["title"] = cfg["title"]
    if cfg.get("licence_basis"):
        meta["licence_basis"] = cfg["licence_basis"]
    if cfg.get("title_basis"):
        meta["title_basis"] = cfg["title_basis"]
    path = out_dir / f"{staged_as(cfg)}.metadata.json"
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    return path


def finish(cfg, book, out_dir: Path, report, *,
           english_files=None, markup=True, extra_files=()):
    """Write book.json (+ copied extra files / English files),
    run the markup pass, write the metadata, fill the report."""
    if report["drops"]:
        book["apparatus_not_loaded"] = report["drops"]
    book.setdefault("units", [])
    (out_dir / "book.json").write_text(
        json.dumps(book, ensure_ascii=False, indent=1), encoding="utf-8")
    txt_paths = []
    for src, rel in extra_files:
        dst = out_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        if dst.suffix == ".txt":
            txt_paths.append(dst)
    if markup:
        apply_markup(out_dir / "book.json", txt_paths, report)
    meta = dict(cfg["metadata"])
    if english_files is not None:
        meta["english_files"] = english_files
    cfg2 = dict(cfg)
    cfg2["metadata"] = meta
    write_metadata(cfg2, out_dir)
    report["segments"] = count_segments(book["units"])
    report["units"] = len(book["units"])
    report["chapters"] = sum(len(u["chapters"]) for u in book["units"])
    return report


# ---------------------------------------------------------------- schema3


def _title_key(s) -> str:
    """Comparison key for book titles. site.json titles are
    normalized for upstream Index validation, which rejects em
    dashes and colons in titles: both are replaced with commas
    there (see the title_basis recorded in the B'Tuv site.json
    files). Compare titles up to that documented normalization --
    a book must not be refused for carrying its own punctuation --
    while still refusing any real wording difference."""
    s = re.sub(r"\s*[—–:]\s*", ", ", s or "")
    return " ".join(s.split()).strip(" ,")


def apply_regroup(units, spec):
    """Repartition a schema-3 book's chapters into new units.

    The division is declared in the workspace's site.json
    (shape_options.regroup): a list of nodes, each with a bilingual
    title pair and one or more [start_unit, start_chapter,
    end_unit, end_chapter] ranges (1-based, inclusive) over the
    SOURCE book's unit/chapter numbering. The declared ranges must
    partition the source chapters exactly — every chapter assigned
    to exactly one node — or the conversion refuses: a partial or
    overlapping division would silently drop or duplicate text.
    Segment objects are carried over untouched (ids, text, order
    within the chapter); only the grouping above them changes.
    Chapters are renumbered within their new unit.
    """
    nodes = (spec or {}).get("nodes") or []
    if not nodes:
        raise ConvertError("regroup: no nodes declared")
    src = {}
    for ui, unit in enumerate(units, 1):
        for ci, ch in enumerate(unit.get("chapters") or [], 1):
            src[(ui, ci)] = ch
    seen_titles = set()
    assigned = {}
    out = []
    for ni, node in enumerate(nodes, 1):
        en = (node.get("title_en") or "").strip()
        he = (node.get("title_he") or "").strip()
        if not en or not he:
            raise ConvertError(
                f"regroup: node {ni} lacks a bilingual title pair")
        if en in seen_titles:
            raise ConvertError(
                f"regroup: duplicate node title_en {en!r}")
        seen_titles.add(en)
        ranges = node.get("ranges") or []
        if not ranges:
            raise ConvertError(
                f"regroup: node {en!r} declares no ranges")
        chapters = []
        for r in ranges:
            if len(r) != 4 or not all(
                    isinstance(x, int) for x in r):
                raise ConvertError(
                    f"regroup: bad range {r!r} on node {en!r}")
            su, sc, eu, ec = r
            if (su, sc) > (eu, ec):
                raise ConvertError(
                    f"regroup: range {r!r} on node {en!r} runs "
                    "backwards")
            for u in range(su, eu + 1):
                n_ch = len(units[u - 1].get("chapters") or []) \
                    if 1 <= u <= len(units) else 0
                c1 = sc if u == su else 1
                c2 = ec if u == eu else n_ch
                for c in range(c1, c2 + 1):
                    if (u, c) not in src:
                        raise ConvertError(
                            f"regroup: range {r!r} on node {en!r} "
                            f"names chapter {c} of unit {u}, which "
                            "does not exist")
                    if (u, c) in assigned:
                        raise ConvertError(
                            f"regroup: chapter {c} of unit {u} is "
                            f"assigned to both "
                            f"{assigned[(u, c)]!r} and {en!r}")
                    assigned[(u, c)] = en
                    chapters.append(src[(u, c)])
        if not chapters:
            raise ConvertError(
                f"regroup: node {en!r} ends up with no chapters")
        out.append({"num": ni, "title_en": en, "title_he": he,
                    "chapters": chapters})
    missing = [k for k in src if k not in assigned]
    if missing:
        u, c = missing[0]
        raise ConvertError(
            f"regroup: {len(missing)} source chapters are "
            f"assigned to no node (first: chapter {c} of unit "
            f"{u}) — the declared division must partition the "
            "book exactly")
    for unit in out:
        for ci, ch in enumerate(unit["chapters"], 1):
            ch["num"] = ci
    return out


def convert_schema3(workspace: Path, cfg, out_dir: Path, report,
                    provenance):
    o = opts(cfg)
    book_rel = o.get("book_json", "book.json")
    book_path = workspace / book_rel
    if not book_path.is_file():
        raise ConvertError(f"schema3: book file not found: {book_rel}")
    src = json.loads(book_path.read_text(encoding="utf-8"))
    if not isinstance(src, dict) or not src.get("units"):
        raise ConvertError(
            f"schema3: {book_rel} has no units — not a schema-3 book")
    src.setdefault("title_en", cfg["title"]["en"])
    src.setdefault("title_he", cfg["title"]["he"])
    if _title_key(src["title_en"]) != _title_key(cfg["title"]["en"]) or \
            _title_key(src["title_he"]) != _title_key(cfg["title"]["he"]):
        raise ConvertError(
            "schema3: book titles do not match site.json titles "
            f"({src['title_en']!r} / {src['title_he']!r}) — refusing "
            "to stage a book under a different title than its own")
    keep = ["schema", "title_en", "title_he", "author", "author_he",
            "source", "review_label", "provenance",
            "apparatus_not_loaded", "units"]
    book = {k: src[k] for k in keep if k in src}
    book["schema"] = 3
    # The staged book carries the site titles: they are the book's
    # own titles normalized for Index validation (see _title_key),
    # and the loader requires the staged book's titles to agree
    # with the metadata titles exactly.
    book["title_en"] = cfg["title"]["en"]
    book["title_he"] = cfg["title"]["he"]
    # Optional declared regrouping: repartition the source book's
    # chapters into the site's presentation units (see
    # apply_regroup) BEFORE the empty-chapter drop below, so the
    # declared ranges address the source book's own numbering and
    # any empty chapter is dropped inside its new unit.
    if o.get("regroup"):
        book["units"] = apply_regroup(book["units"], o["regroup"])
    # Drop chapters that hold no segments at all. The loader
    # refuses an empty chapter outright, and an empty chapter
    # carries no text to lose; each drop is recorded in the
    # report (and so in the run log and in the staged book's
    # apparatus_not_loaded). Positions are the book's own
    # 1-based unit/chapter numbers, as the loader names them.
    for ui, unit in enumerate(book["units"], 1):
        kept = []
        for ci, ch in enumerate(unit["chapters"], 1):
            if sum(len(pg["segments"]) for pg in ch["paragraphs"]):
                kept.append(ch)
            else:
                report["drops"].append({
                    "what": f"empty chapter {ci} of unit {ui}",
                    "why": "the chapter holds no segments; the "
                           "loader refuses empty chapters"})
        unit["chapters"] = kept
    book["provenance"] = provenance
    if report["drops"]:
        book["apparatus_not_loaded"] = report["drops"]
    # English files: copy the declared globs into staging en/.
    extra, english_files = [], None
    patterns = o.get("english_files") or []
    if patterns:
        matched = []
        for pat in patterns:
            matched += sorted(glob.glob(str(workspace / pat)))
        if not matched:
            raise ConvertError(
                f"schema3: english_files {patterns} matched nothing")
        names = [os.path.basename(p) for p in matched]
        if len(set(names)) != len(names):
            raise ConvertError(
                "schema3: english files share basenames — cannot "
                "stage them flat into en/")
        extra = [(p, f"en/{os.path.basename(p)}") for p in matched]
        english_files = [f"en/{glob.escape(name)}" for name in names]
    report["declared_not_loaded"] = o.get("apparatus_not_loaded") or []
    for d in report["declared_not_loaded"]:
        add_drop(report, d["what"], d["why"])
    return finish(cfg, book, out_dir, report,
                  english_files=english_files, extra_files=extra)


_KEPT_MARKERS = re.compile(r"\{\{(.*?)\}\}", re.S)


def convert_flat_items(workspace: Path, cfg, out_dir: Path, report,
                       provenance):
    o = opts(cfg)
    book_path = workspace / o.get("book_json", "book.json")
    en_path = workspace / o.get("en_json", "en.json")
    if not book_path.is_file() or not en_path.is_file():
        raise ConvertError(
            "flat-items: need book_json and en_json in the workspace")
    raw = json.loads(book_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "items" in raw:
        items = raw["items"]
    elif isinstance(raw, list):
        items = raw
    else:
        raise ConvertError(
            "flat-items: book file has no items list (the {front, body} "
            "sub-shape is not converter-supported yet — see README)")
    en_map = json.loads(en_path.read_text(encoding="utf-8"))
    drop_types = set(o.get("drop_types", ["fig"]))
    kind_map = o.get("kind_map", {
        "head": "heading", "core": "core", "para": "passage",
        "prose": "prose", "mb": "mb", "fn": "footnote"})
    strip_markers = o.get("strip_kept_markers", True)
    parts_cfg = o.get("parts") or []
    part_titles = {p.get("match", ""): (p["title_en"], p["title_he"])
                   for p in parts_cfg}

    def strip_kept(s):
        if strip_markers and s:
            return _KEPT_MARKERS.sub(r"\1", s)
        return s

    # Group into runs of consecutive (part, chapter) — source order.
    runs = []
    for it in items:
        key = (it.get("part", ""), it.get("chapter", ""))
        if runs and runs[-1][0] == key:
            runs[-1][1].append(it)
        else:
            runs.append((key, [it]))

    units = []
    dropped = {"types": {}, "empty": []}
    missing_en = []
    for (part_val, _ch_val), run_items in runs:
        if not units or units[-1]["_part"] != part_val:
            title_en, title_he = part_titles.get(
                part_val, (part_val, part_val))
            units.append({"num": len(units) + 1, "title_en": title_en,
                          "title_he": title_he, "chapters": [],
                          "_part": part_val})
        unit = units[-1]
        chapter = {"num": len(unit["chapters"]), "paragraphs": []}
        unit["chapters"].append(chapter)
        for it in run_items:
            sid = it.get("id")
            typ = it.get("type", "")
            he = (it.get("he") or "").strip()
            if typ in drop_types:
                dropped["types"].setdefault(typ, []).append(sid)
                continue
            if not he:
                dropped["empty"].append(sid)
                continue
            en = en_map.get(sid)
            if en is None or not str(en).strip():
                missing_en.append(sid)
                continue
            pid = (f"{unit['num']:02d}.{chapter['num']:02d}."
                   f"{len(chapter['paragraphs']) + 1:03d}")
            chapter["paragraphs"].append({
                "pid": pid,
                "kind": kind_map.get(typ, typ or "text"),
                "src": [sid],
                "segments": [{
                    "id": pid + ".01",
                    "he": he,
                    "en": strip_kept(str(en).strip()),
                }],
            })
    for u in units:
        del u["_part"]
        u["chapters"] = [c for c in u["chapters"] if c["paragraphs"]]
        for i, c in enumerate(u["chapters"]):
            c["num"] = i
    units = [u for u in units if u["chapters"]]
    for i, u in enumerate(units):
        u["num"] = i + 1
    for typ, ids in sorted(dropped["types"].items()):
        add_drop(report,
                 f"{len(ids)} items of type {typ!r} (source ids "
                 f"{ids[:3]}…)" if len(ids) > 3 else
                 f"{len(ids)} items of type {typ!r}",
                 "no bilingual segment exists for them (figures are "
                 "never retyped; they stand as page facsimiles with "
                 "an English key the site does not show in v1)",
                 items=ids)
    if dropped["empty"]:
        add_drop(report,
                 f"{len(dropped['empty'])} empty items "
                 f"({', '.join(map(str, dropped['empty'][:5]))})",
                 "no Hebrew text — the loader requires Hebrew on "
                 "every segment", items=dropped["empty"])
    if missing_en:
        raise ConvertError(
            f"flat-items: {len(missing_en)} items have no English "
            f"(first: {missing_en[0]}) — refusing to stage")
    for d in o.get("apparatus_not_loaded") or []:
        add_drop(report, d["what"], d["why"])
    book = base_book(cfg, provenance)
    book["units"] = units
    return finish(cfg, book, out_dir, report)


# ---------------------------------------------------------------- md-pairs


_MD_KIND = {"H2": "heading", "AB": "abstract", "Q": "quote",
            "RQ": "quote", "BUL": "list", "NUM": "list",
            "FN": "footnote", "SM": "small", "DATE": "date",
            "KEYTITLE": "key-title", "KEY": "key",
            "KEYNOTE": "key-note", "P": "text", "P-": "text",
            "P+": "text"}
_MD_DROP_TAGS = ("RH", "DIA", "ORN", "FACS")


def _first_word_bold(text):
    t = text.strip()
    if t.startswith("**") or " " not in t:
        return text
    first, rest = t.split(" ", 1)
    return f"**{first}** {rest}"


def convert_md_pairs(workspace: Path, cfg, out_dir: Path, report,
                     provenance):
    o = opts(cfg)
    batches_dir = workspace / o.get("batches_dir", "full/batches")
    index_path = workspace / o.get("batches_index", "full/batches.json")
    parser_dir = workspace / o.get("parser_dir", "full")
    parts = o.get("parts") or []
    if not parts:
        raise ConvertError(
            "md-pairs: site.json must declare the edition's parts "
            "([start_page, title_he, title_en]) — structure is "
            "config, never hard-coded here")
    if not index_path.is_file():
        raise ConvertError(f"md-pairs: batch index not found: {index_path}")
    sys.path.insert(0, str(parser_dir))
    try:
        from nkmark import parse  # the bundle's own block parser
    except ImportError as e:
        raise ConvertError(f"md-pairs: cannot import nkmark: {e}")

    ids = [b["id"] for b in json.loads(
        index_path.read_text(encoding="utf-8"))]
    first = o.get("first_batch")
    if first and first not in ids:
        ids = [first] + ids
    he_pages, en_pages = {}, {}
    for bid in ids:
        he_pages.update(parse(str(batches_dir / f"{bid}_hebrew.md")))
        en_pages.update(parse(str(batches_dir / f"{bid}_english.md")))
    if sorted(he_pages) != sorted(en_pages):
        raise ConvertError(
            "md-pairs: Hebrew and English page sets differ "
            f"(he {len(he_pages)} pages, en {len(en_pages)})")

    def part_of(page):
        idx = 0
        for i, (start, _he, _en) in enumerate(parts):
            if page >= start:
                idx = i
        return idx

    units = [{"num": i, "title_he": he, "title_en": en, "chapters": []}
             for i, (_s, he, en) in enumerate(parts)]
    stats = {"merged_p+": 0, "captions": 0, "dropped_blocks": {},
             "empty_side": [], "empty_chapters": []}
    cur_unit, cur_ch, last_tag = None, None, None

    def open_chapter(ui, title_he=None, title_en=None):
        ch = {"num": len(units[ui]["chapters"]), "paragraphs": []}
        if title_he is not None:
            ch["title_he"] = title_he
            ch["title_en"] = title_en
        units[ui]["chapters"].append(ch)
        return ch

    def emit(ui, ch, kind, he, en):
        pid = (f"{ui:02d}.{ch['num']:02d}."
               f"{len(ch['paragraphs']) + 1:03d}")
        ch["paragraphs"].append({
            "pid": pid, "kind": kind,
            "segments": [{"id": pid + ".01", "he": he, "en": en}]})

    for page in sorted(he_pages):
        ui = part_of(page)
        hb, eb = he_pages[page], en_pages[page]
        if len(hb) != len(eb):
            raise ConvertError(
                f"md-pairs: page {page}: block counts differ "
                f"({len(hb)} he vs {len(eb)} en) — the pair is not "
                "aligned; refusing to stage")
        if ui != cur_unit:
            cur_unit, cur_ch, last_tag = ui, None, None
        i = 0
        while i < len(hb):
            tag, _arg, hx = hb[i]
            etag, _earg, ex = eb[i]
            if tag != etag:
                raise ConvertError(
                    f"md-pairs: page {page} block {i}: tag {tag} != "
                    f"{etag} — pair misaligned; refusing to stage")
            if tag == "H1":
                cur_ch = open_chapter(
                    ui, hx.replace("**", "").strip(),
                    ex.replace("**", "").strip())
                last_tag = None
                i += 1
                continue
            if tag in _MD_DROP_TAGS:
                stats["dropped_blocks"][tag] = \
                    stats["dropped_blocks"].get(tag, 0) + 1
                i += 1
                continue
            if tag == "CHART":
                if not (i + 2 < len(hb) and hb[i + 1][0] == "CAPHE"
                        and hb[i + 2][0] == "CAP"):
                    raise ConvertError(
                        f"md-pairs: page {page}: CHART not followed "
                        "by CAPHE/CAP")
                if cur_ch is None:
                    cur_ch = open_chapter(ui)
                emit(ui, cur_ch, "caption", hb[i + 1][2].strip(),
                     eb[i + 2][2].strip())
                stats["captions"] += 1
                last_tag = "CAP"
                i += 3
                continue
            if tag not in _MD_KIND:
                raise ConvertError(
                    f"md-pairs: page {page}: unexpected tag {tag}")
            if cur_ch is None:
                cur_ch = open_chapter(ui)
            he_t, en_t = hx.strip(), ex.strip()
            if not he_t or not en_t:
                stats["empty_side"].append(
                    f"page {page} [{tag}] he={'y' if he_t else 'EMPTY'}"
                    f" en={'y' if en_t else 'EMPTY'}")
                i += 1
                continue
            if tag == "P":
                he_t = _first_word_bold(he_t)
            if tag == "P+" and last_tag in ("P", "P-", "P+") \
                    and cur_ch["paragraphs"]:
                prev = cur_ch["paragraphs"][-1]["segments"][0]
                prev["he"] = prev["he"] + " " + he_t
                prev["en"] = prev["en"] + " " + en_t
                stats["merged_p+"] += 1
                last_tag = "P+"
                i += 1
                continue
            emit(ui, cur_ch, _MD_KIND[tag], he_t, en_t)
            last_tag = tag
            i += 1

    for u in units:
        kept = []
        for ch in u["chapters"]:
            if ch["paragraphs"]:
                ch["num"] = len(kept)
                kept.append(ch)
            else:
                stats["empty_chapters"].append(
                    f"unit {u['num']}: "
                    f"{ch.get('title_en', '(untitled)')}")
        u["chapters"] = kept
    for tag, n in sorted(stats["dropped_blocks"].items()):
        add_drop(report, f"{n} [{tag}] blocks",
                 "textless print apparatus (running heads, "
                 "separators, facsimile markers) — not text; chart "
                 "and facsimile captions themselves ARE loaded")
    if stats["captions"]:
        report["notes"] = report.get("notes", []) + [
            f"{stats['captions']} chart captions merged from "
            "CAPHE+CAP pairs"]
    if stats["merged_p+"]:
        report["notes"] = report.get("notes", []) + [
            f"{stats['merged_p+']} [P+] continuations joined to the "
            "paragraph they continue"]
    if stats["empty_side"]:
        add_drop(report,
                 f"{len(stats['empty_side'])} blocks with an empty "
                 "side: " + "; ".join(stats["empty_side"][:5]),
                 "a block with no Hebrew (or no English) cannot "
                 "form a bilingual segment",
                 items=stats["empty_side"])
    if stats["empty_chapters"]:
        add_drop(report,
                 "empty chapters dropped: "
                 + "; ".join(stats["empty_chapters"]),
                 "the loader refuses empty chapters",
                 items=stats["empty_chapters"])
    for d in o.get("apparatus_not_loaded") or []:
        add_drop(report, d["what"], d["why"])
    book = base_book(cfg, provenance)
    book["units"] = units
    return finish(cfg, book, out_dir, report)


# ---------------------------------------------------------------- rows

_FNREF = re.compile(r"\[\^(\w+)\]")


def _curl(raw, is_heb):
    """Straight -> typographic quotes, the bundle build's own rule
    (copied from the Noam Elimelech bundle's tools/gen.py via its
    staging precedent): Hebrew-adjacent quotes stay straight."""
    if '"' not in raw and "'" not in raw:
        return raw
    n = len(raw)

    def prev_ch(i):
        j = i - 1
        while j >= 0 and raw[j] == "*":
            j -= 1
        return raw[j] if j >= 0 else ""

    def next_ch(i):
        j = i + 1
        while j < n and raw[j] == "*":
            j += 1
        return raw[j] if j < n else ""

    out = []
    for i, c in enumerate(raw):
        if c == '"':
            p, nx = prev_ch(i), next_ch(i)
            if is_heb(p) and is_heb(nx):
                out.append(c)
                continue
            if (p == "" or p in " \t([—–-“‘/") and nx \
                    and not nx.isspace():
                out.append("“")
            elif p == "":
                out.append("“")
            else:
                out.append("”")
        elif c == "'":
            p, nx = prev_ch(i), next_ch(i)
            if is_heb(p):
                out.append(c)
                continue
            if (p == "" or p in " \t([—–-“\"") and nx and nx.isalnum():
                out.append("‘")
            else:
                out.append("’")
        else:
            out.append(c)
    return "".join(out)


def convert_rows(workspace: Path, cfg, out_dir: Path, report,
                 provenance):
    import html as html_mod
    o = opts(cfg)
    src_path = workspace / o.get("book_json", "data/book.json")
    tools_dir = workspace / o.get("tools_dir", "tools")
    if not src_path.is_file():
        raise ConvertError(f"rows: source not found: {src_path}")
    sys.path.insert(0, str(tools_dir))
    try:
        from inline import parse_emph, is_heb, strip_markup
    except ImportError as e:
        raise ConvertError(
            f"rows: cannot import the bundle's own inline parser "
            f"from {tools_dir}: {e}")
    book_src = json.loads(src_path.read_text(encoding="utf-8"))
    parshiyos = book_src.get("parshiyos")
    if not parshiyos:
        raise ConvertError("rows: source has no parshiyos")
    stats = {"story": 0, "single": 0, "epigraph": 0, "fn_sup": 0,
             "fn_stripped": 0, "odd": [], "empty_chapters": []}

    def render_para(raw, lang, expect=None):
        if lang == "en":
            raw = _curl(raw, is_heb)
        segs, nst, cost = parse_emph(raw, lang, expect)
        if cost >= 50:
            stats["odd"].append(f"{lang}: {raw[:80]}")
        out = []
        for sg in segs:
            if sg[0] == "star":
                out.append("*")
                continue
            _tag, state, text = sg
            t = html_mod.escape(text, quote=False)
            if state == 1:
                t = f"<i>{t}</i>"
            elif state == 2:
                t = f"<b>{t}</b>"
            elif state == 3:
                t = f"<b><i>{t}</i></b>"
            out.append(t)
        s = re.sub(r" {2,}", " ", "".join(out)).strip()

        def fn_sub(m):
            if m.group(1).isdigit():
                stats["fn_sup"] += 1
                return f"<sup>{m.group(1)}</sup>"
            stats["fn_stripped"] += 1
            return ""

        return _FNREF.sub(fn_sub, s), nst

    def render_side(paras, lang, single, hstars_total):
        parts, stars = [], 0
        for para in paras:
            expect = hstars_total if (lang == "en" and single) else None
            t, n = render_para(para["text"], lang, expect)
            stars += n
            if t:
                parts.append(t)
        return " ".join(parts), stars

    units = []
    for ui, parsha in enumerate(parshiyos):
        if parsha.get("epigraph"):
            stats["epigraph"] += len(parsha["epigraph"])
        chapters = []
        for piece in parsha["pieces"]:
            paras = []
            for it in piece["items"]:
                t = it.get("type")
                if t in ("story", "single"):
                    stats[t] += 1
                    continue
                if t != "row":
                    raise ConvertError(
                        f"rows: unknown item type {t!r} in piece "
                        f"{piece.get('title')!r}")
                heb, eng = it["heb"], it["eng"]
                single = len(heb) == 1 and len(eng) == 1
                he_html, hstars = render_side(heb, "he", single, 0)
                en_html, _e = render_side(eng, "en", single, hstars)
                if not he_html.strip() or not en_html.strip():
                    raise ConvertError(
                        f"rows: empty side at source line "
                        f"{it.get('line')} — refusing to stage")
                pid = (f"{ui:02d}.{len(chapters):02d}."
                       f"{len(paras) + 1:03d}")
                paras.append({
                    "pid": pid, "kind": "row",
                    "srcline": it.get("line"),
                    "segments": [{"id": pid + ".01", "he": he_html,
                                  "en": en_html}]})
            if not paras:
                stats["empty_chapters"].append(
                    f"{parsha['name']}: {piece.get('title')}")
                continue
            chapters.append({
                "num": len(chapters),
                "title_en": _FNREF.sub(
                    "", strip_markup(_curl(piece["title"], is_heb))
                ).strip(),
                "paragraphs": paras})
        units.append({"num": ui, "title_en": parsha["name"],
                      "title_he": parsha["hebname"],
                      "chapters": chapters})
    excl_note = (
        f"{stats['story']} stories, {stats['single']} single items, "
        f"{stats['epigraph']} epigraph paragraphs are English-only "
        "in the source")
    add_drop(report, excl_note,
             "no Hebrew text exists for them; the loader requires "
             "Hebrew on every segment")
    if stats["empty_chapters"]:
        add_drop(report,
                 "empty chapters dropped: "
                 + "; ".join(stats["empty_chapters"]),
                 "all their items were English-only exclusions",
                 items=stats["empty_chapters"])
    for d in o.get("apparatus_not_loaded") or []:
        what = d["what"].format(**stats) if "{" in d["what"] \
            else d["what"]
        add_drop(report, what, d["why"])
    report["notes"] = report.get("notes", []) + [
        f"footnote refs superscripted: {stats['fn_sup']}; "
        f"non-numeric stripped: {stats['fn_stripped']}",
        f"odd emphasis parses (cost>=50): {len(stats['odd'])}"]
    book = base_book(cfg, provenance)
    book["units"] = units
    return finish(cfg, book, out_dir, report, markup=False)


# ---------------------------------------------------------------- main

CONVERTERS = {
    "schema3": convert_schema3,
    "flat-items": convert_flat_items,
    "md-pairs": convert_md_pairs,
    "rows": convert_rows,
}


def convert(workspace: Path, out_dir: Path, source_ref: str = ""):
    cfg = load_site_config(workspace)
    report = new_report(cfg)
    if cfg["shape"] == "unsupported":
        note = (opts(cfg).get("note")
                or "no converter-supported loadable source yet")
        raise ConvertError(f"CONVERTER GAP: {note}")
    fn = CONVERTERS.get(cfg["shape"])
    if fn is None:
        raise ConvertError(f"unknown shape {cfg['shape']!r} in site.json")
    provenance = (
        f"Converted by stage_book.py (the canonical converter, "
        f"Spec A.4) from the {cfg['slug']} workspace in "
        f"Otzar-Patuach/translations"
        + (f"@{source_ref}" if source_ref else "")
        + f", shape {cfg['shape']!r} as declared in the workspace's "
        "site.json. This file replaces the per-book one-off "
        "conversion of the Nov 12, 2026 import; conversion rules "
        "follow that import's recorded mapping for this shape.")
    # Build in a temp dir beside the target; move into place only on
    # success, so a failed conversion never leaves half staging.
    out_dir = Path(out_dir)
    source, destination = workspace.resolve(), out_dir.resolve()
    if (source.is_relative_to(destination) or destination.is_relative_to(source)
            or out_dir.is_symlink() or (out_dir.exists() and not (out_dir / "book.json").is_file())):
        raise ConvertError(f"expected a separate book staging directory: {out_dir}")
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".stage-tmp-",
                                dir=str(out_dir.parent)))
    try:
        fn(workspace, cfg, tmp, report, provenance)
        if out_dir.exists():
            shutil.rmtree(out_dir)
        tmp.rename(out_dir)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    report["staged_dir"] = str(out_dir)
    return report


def convert_isolated(workspace: Path, out_dir: Path, source_ref: str):
    """Run the translation workspace's book-specific parsers without host access."""
    if out_dir.name == "links-pilot" or out_dir.is_symlink() or (out_dir.exists() and not (out_dir / "book.json").is_file()):
        raise ConvertError(f"refusing to replace a non-book directory: {out_dir}")
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".convert-", dir=out_dir.parent) as tmp:
        cmd = ["docker", "run", "--rm", "--network=none", "--read-only", "--cap-drop=ALL",
               "--security-opt=no-new-privileges", "--user", f"{os.getuid()}:{os.getgid()}",
               "-v", f"{Path(__file__).resolve().parent}:/tool:ro",
               "-v", f"{workspace.resolve()}:/source:ro", "-v", f"{tmp}:/stage",
               "python:3.12-slim-bookworm", "python", "-IB", "/tool/stage_book.py",
               "--workspace", "/source", "--out", "/stage/book", "--source-ref", source_ref]
        run = subprocess.run(cmd, capture_output=True, text=True)
        if run.returncode:
            raise ConvertError((run.stdout + run.stderr).strip()[-1200:])
        report = json.loads(run.stdout.strip().splitlines()[-1])
        staged = Path(tmp) / "book"
        if not staged.is_dir() or staged.is_symlink() or any(
            item.is_symlink() or not (item.is_dir() or item.is_file()) for item in staged.rglob("*")
        ):
            raise ConvertError("invalid staging output")
        previous = Path(tmp) / "previous"
        if out_dir.exists():
            out_dir.rename(previous)
        try:
            staged.rename(out_dir)
        except OSError:
            if previous.exists():
                previous.rename(out_dir)
            raise
    report["staged_dir"] = str(out_dir)
    return report


def main():
    ap = argparse.ArgumentParser(
        description="Canonical workspace -> loader staging converter")
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--out")
    ap.add_argument("--source-ref", default="")
    ap.add_argument("--check", action="store_true",
                    help="validate the config only; convert nothing")
    args = ap.parse_args()
    workspace = Path(args.workspace)
    try:
        cfg = load_site_config(workspace)
        if args.check:
            print(json.dumps({"slug": cfg["slug"],
                              "shape": cfg["shape"], "ok": True},
                             ensure_ascii=False))
            return 0
        if not args.out:
            print("ERROR: --out is required unless --check",
                  file=sys.stderr)
            return 2
        report = convert(workspace, Path(args.out), args.source_ref)
    except ConvertError as e:
        print(json.dumps({"ok": False, "error": str(e)},
                         ensure_ascii=False))
        return 2
    print(json.dumps({"ok": True, **report}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
