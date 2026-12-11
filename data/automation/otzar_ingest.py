#!/usr/bin/env python3
"""otzar_ingest.py — Spec A: the ingest poller.

Runs on the VPS under a systemd timer (every 15 minutes). Fetches
Otzar-Patuach/translations master; for each book workspace computes
a tree hash of its loadable inputs; loads the books whose hash
changed since the last successful load. No human approval gate —
it runs unattended and reports.

Per changed book, in order (A.2):
  1. convert with the canonical converter (stage_book.py)
  2. validate with load-book.py --dry-run (the loader's total
     validation — nothing is written by a dry run)
  3. take the shared embed lock, confirm no other embed/load job is
     running, then load with load-book.py with --no-embed: publish
     first, and the nightly embed sweep backfills the semantic
     index (owner's ruling, Nov 18, 2026)
  4. re-apply the alternate titles (the Addendum 45 writer — a
     reload wipes a book's variants; the writer is idempotent).
     The writer script exists in neither repo (PNSFR-9), so this
     step is guarded: it logs an explicit SKIP and ingest
     continues until the script is supplied.
  5. smoke checks: API segment counts == workspace counts in both
     languages, the book's first-section page renders its first
     segment, the TOC entry exists (via /api/shape)
After all books: recount the library from the database (A.2.5) and
regenerate the /updates page census figures from those counts.

Failure semantics (A.3): the converter builds staging in a temp dir
and the loader validates totally before any write, so a book that
fails conversion or validation leaves the live site exactly as it
was; a book that fails mid-load is reported with the loader's own
error text. A failed book is recorded as attempted and is NOT
retried until its files change. One book's failure never stops the
run. Deferral is not failure: while another embed or load job is
running (e.g. a manual embedding pass), changed books are deferred
WITHOUT being recorded as attempted, and retried on the next poll.

State (outside any repo): state/ingest-state.json —
  {books: {slug: {loaded_hash, attempted_hash, status,
                  title, segments, last_run, last_error}}}
Log: logs/ingest.log (append-only) + a one-screen summary per run,
also written to state/last-ingest-summary.txt.

Environment overrides (used by the acceptance tests to run against
scratch trees): OTZAR_TRANSLATIONS_DIR, OTZAR_STAGING_DIR,
OTZAR_VERIFY_BASE_URL.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import otzar_common as oc  # noqa: E402
import stage_book  # noqa: E402

TRANSLATIONS = Path(os.environ.get(
    "OTZAR_TRANSLATIONS_DIR",
    str(oc.AUTO_DIR / "translations-clone")))
STAGING_ROOT = Path(os.environ.get("OTZAR_STAGING_DIR", oc.DATA_DIR)).resolve()
STATE_PATH = oc.STATE_DIR / "ingest-state.json"
VERIFY_BASE = os.environ.get("OTZAR_VERIFY_BASE_URL",
                             "http://127.0.0.1:8090")

# Auto-load suppression list. A workspace named here is never
# auto-(re)loaded by the poller, whatever its input hash does; it
# is reported as skipped (pinned) on every run.
#
# Currently holding one book: tikkunei-zohar, while the site
# record that restructures it (the Tikkunim division declared in
# its site.json) is in flight to the translations master. The book
# is already loaded in that division, and its ingest state
# records the hash of the incoming record; the pin keeps the
# poller from reloading the book from the superseded record in
# the meantime. Lift the pin once that record reaches master -
# the recorded hash then matches and the book is skipped as
# unchanged.
PINNED_SLUGS = {"tikkunei-zohar"}

NUMBER_WORDS = [
    "zero", "one", "two", "three", "four", "five", "six", "seven",
    "eight", "nine", "ten", "eleven", "twelve", "thirteen",
    "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen", "twenty"]


def number_word(n):
    return NUMBER_WORDS[n] if 0 <= n <= 20 else str(n)


# ---------------------------------------------------------------- inputs


def loadable_inputs(workspace: Path, cfg) -> list:
    """The file set whose tree hash triggers a load: the same files
    the converter consumes (A.1)."""
    o = cfg.get("shape_options") or {}
    shape = cfg["shape"]
    rels = ["site.json"]
    if shape == "schema3":
        rels.append(o.get("book_json", "book.json"))
        for pat in o.get("english_files") or []:
            rels += [str(p.relative_to(workspace))
                     for p in sorted(workspace.glob(pat))]
    elif shape == "flat-items":
        rels += [o.get("book_json", "book.json"),
                 o.get("en_json", "en.json")]
    elif shape == "md-pairs":
        bdir = o.get("batches_dir", "full/batches")
        rels.append(o.get("batches_index", "full/batches.json"))
        rels += [str(p.relative_to(workspace))
                 for p in sorted((workspace / bdir).glob("*.md"))]
        parser = Path(o.get("parser_dir", "full")) / "nkmark.py"
        rels.append(str(parser))
    elif shape == "rows":
        rels += [o.get("book_json", "data/book.json")]
        rels += [str(p.relative_to(workspace))
                 for p in sorted(
                     (workspace / o.get("tools_dir", "tools"))
                     .glob("*.py"))]
    elif shape == "unsupported":
        # Any change to the workspace's book-bearing files is worth
        # a (loud) converter-gap report, once per hash.
        for pat in ("book.json", "work/book.json", "data/book.json",
                    "**/book.json"):
            rels += [str(p.relative_to(workspace))
                     for p in sorted(workspace.glob(pat))]
    files = []
    for rel in rels:
        p = workspace / rel
        if not p.resolve().is_relative_to(workspace.resolve()):
            raise stage_book.ConvertError(f"book input is outside its workspace: {rel}")
        if p.is_file():
            files.append(p)
    return sorted(set(files))


def tree_hash(workspace: Path, files) -> str:
    import hashlib
    h = hashlib.sha256()
    for p in files:
        rel = str(p.relative_to(workspace))
        h.update(rel.encode())
        h.update(b"\0")
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        h.update(b"\0")
    return h.hexdigest()


# ---------------------------------------------------------------- loading


def code_hash() -> str:
    """Hash of the pipeline's own code (poller, converter, loader).

    A failed book is retried when the code that failed it has
    changed, even if the book's own files have not: converter and
    loader fixes otherwise never take effect on a book that has
    already failed once, and the failure goes silent."""
    import hashlib
    h = hashlib.sha256()
    for path in (Path(__file__), Path(stage_book.__file__),
                 Path(oc.__file__), Path(stage_book.markup_to_html.__file__),
                 oc.REPO_ROOT / "data" / "author_name_normalization.py",
                 oc.REPO_ROOT / "data" / "load-book.py"):
        try:
            h.update(path.read_bytes())
        except OSError:
            pass
    return h.hexdigest()[:16]


def loader_run(slug_dir: str, metadata_name: str, *, dry_run: bool,
               structure=None, log: oc.Logger, tag: str):
    args = ["python", "/app/data/load-book.py",
            "--book", f"/app/otzar-data/{STAGING_ROOT.relative_to(oc.DATA_DIR) / slug_dir}/book.json",
            "--metadata",
            f"/app/otzar-data/{STAGING_ROOT.relative_to(oc.DATA_DIR) / slug_dir}/{metadata_name}"]
    if dry_run:
        args.append("--dry-run")
    else:
        # Publish first, embed later (owner's ruling, Nov 18,
        # 2026): the semantic embed is the slow step (tens of
        # minutes for long-segment books) and only the Library
        # Assistant's search needs it -- the book is readable on
        # the site as soon as the text load lands. The nightly
        # embed sweep backfills every title with a shortfall.
        args.append("--no-embed")
    if structure:
        args += ["--structure", structure]
    rc, out = oc.run_container(args, name=f"otzar-ingest-{tag}",
                               timeout=60 * 60 * 3)
    for line in out.splitlines():
        log.log(f"  loader[{tag}]: {line}")
    return rc, out


# Step 4 script (links-pilot alt-titles writer). It exists in
# neither this fork nor the layer repo (PNSFR-9): the step is
# explicitly guarded below so ingest skips it loudly instead of
# failing inside a container on a missing file. Do not invent
# the script here; when it is written, drop it at this path in
# the host data dir and the step runs again with no code change.
ALT_TITLES_SCRIPT = oc.DATA_DIR / "links-pilot" / "apply_alt_titles.py"


def apply_alt_titles(log: oc.Logger) -> tuple:
    if not ALT_TITLES_SCRIPT.is_file():
        msg = (f"SKIP alt-titles: {ALT_TITLES_SCRIPT} does not exist "
               "(links-pilot writer not in any repo, PNSFR-9); "
               "alternate titles were NOT re-applied after this load")
        log.log(f"  alt-titles: {msg}")
        return 0, msg
    rc, out = oc.run_container(
        ["python", "/app/otzar-data/links-pilot/apply_alt_titles.py"],
        name="otzar-ingest-alttitles", timeout=1800)
    tail = out.strip().splitlines()[-3:] if out.strip() else []
    for line in tail:
        log.log(f"  alt-titles: {line}")
    return rc, out


def census(log: oc.Logger):
    rc, out = oc.run_django_script(
        "/app/data/automation/site_census.py",
        name="otzar-ingest-census", timeout=1800)
    if rc != 0:
        log.log(f"census FAILED rc={rc}: {out[-500:]}")
        return None
    try:
        line = [ln for ln in out.splitlines()
                if ln.lstrip().startswith("{")][-1]
        return json.loads(line)
    except (json.JSONDecodeError, IndexError):
        log.log(f"census output unparsable: {out[-500:]}")
        return None


def smoke_checks(title_en: str, want_segments: int,
                 staged_book: Path, log: oc.Logger):
    """A.2.4, against the local origin (the public name sits behind
    the Cloudflare Access wall by design):
      * segment counts via the site's API equal the workspace
        counts in both languages (per-section lengths from
        /api/shape, cross-checked on the first and last sections
        through /api/texts);
      * the book's reader page returns 200 and renders its first
        segment;
      * the TOC entry exists (/api/shape names the book)."""
    import html as html_mod
    title_url = urllib.parse.quote(title_en.replace(" ", "_"), safe="")
    results = []

    def get(path):
        with urllib.request.urlopen(VERIFY_BASE + path,
                                    timeout=60) as r:
            return r.status, r.read().decode("utf-8",
                                             errors="replace")

    def get_json(path):
        _s, body = get(path)
        return json.loads(body)

    # (api ref, reader page ref, segment count) per section. For
    # a flat text the refs are the numeric dotted form; for a
    # named (complex) text the shape carries one entry per named
    # node, whose sections are addressed by the node's own ref.
    sections = []
    try:
        shape = get_json(f"/api/shape/{title_url}")
        entry = shape[0] if isinstance(shape, list) and shape \
            else {}
        ok = entry.get("book") == title_en
        results.append((f"TOC (shape) entry names "
                        f"{entry.get('book')!r}", ok))

        if entry.get("isComplex"):
            for node in entry.get("chapters") or []:
                node_title = node.get("title") or ""
                counts = node.get("chapters")
                if isinstance(counts, list):
                    for j, n in enumerate(counts, start=1):
                        ref = f"{node_title} {j}"
                        sections.append((ref, ref, n))
                elif isinstance(counts, int):
                    sections.append(
                        (node_title, node_title, counts))
        else:
            def flatten(node, prefix=()):
                if isinstance(node, int):
                    ref = title_en + "." + ".".join(
                        map(str, prefix))
                    sections.append((ref, ref + ".1", node))
                elif isinstance(node, list):
                    for i, x in enumerate(node, start=1):
                        flatten(x, prefix + (i,))

            flatten(entry.get("chapters") or entry.get("lengths")
                    or [])
        total = sum(n for _r, _p, n in sections)
        results.append((f"API (shape) total segments {total} "
                        f"== workspace {want_segments}",
                        total == want_segments))
    except Exception as e:
        results.append((f"shape check failed: {e}", False))

    book = oc.load_json_file(staged_book, {})
    first_seg_he = ""
    try:
        seg = book["units"][0]["chapters"][0]["paragraphs"][0] \
            ["segments"][0]
        first_seg_he = re.sub(r"<[^>]+>", "", seg.get("he") or "")
    except Exception:
        pass
    if sections:
        for ref, _page_ref, want_n in (sections[0], sections[-1]):
            try:
                data = get_json(
                    f"/api/texts/"
                    f"{urllib.parse.quote(ref, safe='')}"
                    f"?lang=bi")
                n_he = _count_jagged(data.get("he") or [])
                n_en = _count_jagged(data.get("text") or [])
                ok = n_he == want_n and n_en == want_n
                results.append(
                    (f"API section {ref}: he {n_he} / en {n_en} "
                     f"== {want_n}", ok))
            except Exception as e:
                results.append((f"API section {ref} failed: {e}",
                                False))
        first_ref = sections[0][1]
        try:
            status, page = get(
                "/" + urllib.parse.quote(first_ref.replace(" ", "_"), safe=""))
            plain = html_mod.unescape(
                re.sub(r"<[^>]+>", " ", page))
            # The reader carries the segment text in an embedded
            # JSON payload, where a double quote is backslash-
            # escaped; a probe whose first characters contain a
            # quote (e.g. הקב"ה) never matches verbatim. Undo the
            # JSON escaping before searching.
            plain = plain.replace('\\"', '"').replace("\\'", "'")
            probe = first_seg_he.strip()[:25]
            found = bool(probe) and probe in plain
            ok = status == 200 and found
            results.append(
                (f"reader page /{first_ref} -> {status}, first "
                 f"segment {'found' if found else 'NOT found'}", ok))
        except Exception as e:
            results.append((f"reader page failed: {e}", False))
    for name, ok in results:
        log.log(f"  smoke: {'OK  ' if ok else 'FAIL'} {name}")
    return all(ok for _n, ok in results)


def version_brand_check(title_en: str, log: oc.Logger) -> bool:
    """Post-load brand verification: the book's version records
    must carry the current site naming. The English version must
    be exactly 'OpenSefer Translation' / source 'OpenSefer', and
    no version record (either language) may carry the legacy
    brand in its title or source. The deployed loader has no
    version-title guard, so a reload from a workspace whose site
    record still names the legacy brand would silently rewrite
    the version records with it; this check makes such a load
    fail verification instead (the loaded hash is not recorded,
    so the book is retried once its record is corrected)."""
    title_url = urllib.parse.quote(title_en.replace(" ", "_"), safe="")
    try:
        with urllib.request.urlopen(
                VERIFY_BASE + f"/api/texts/versions/{title_url}",
                timeout=60) as r:
            versions = json.loads(r.read().decode("utf-8"))
    except Exception as e:
        log.log(f"  brand: versions fetch failed: {e}")
        return False
    ok = True
    en = [v for v in versions if v.get("language") == "en"]
    if not en:
        log.log("  brand: FAIL no English version record")
        ok = False
    for v in versions:
        vt = v.get("versionTitle") or ""
        vs = v.get("versionSource") or ""
        if "Otzar Patuach" in vt or "Otzar Patuach" in vs:
            log.log(f"  brand: FAIL legacy brand in version "
                    f"record ({v.get('language')}): {vt!r} / {vs!r}")
            ok = False
    for v in en:
        if v.get("versionTitle") != "OpenSefer Translation" or \
                v.get("versionSource") != "OpenSefer":
            log.log(f"  brand: FAIL English version is "
                    f"{v.get('versionTitle')!r} / "
                    f"{v.get('versionSource')!r}, want "
                    f"'OpenSefer Translation' / 'OpenSefer'")
            ok = False
    if ok:
        log.log(f"  brand: OK version records for {title_en!r} "
                f"carry the OpenSefer naming")
    return ok


def _count_jagged(node):
    if isinstance(node, str):
        return 1 if node.strip() else 0
    if isinstance(node, list):
        return sum(_count_jagged(x) for x in node)
    return 0
# ---------------------------------------------------------------- updates


def regenerate_updates_figures(census_data, log: oc.Logger) -> bool:
    """A.2.5: rewrite the census block of /updates from the DB
    recount — the 'N seforim' heading, the totals sentence, and the
    per-book shelf list. Prose entries for individual books are
    written by humans; the automation never invents them. If a
    loaded title has no shelf line yet, that is reported loudly."""
    updates_path = oc.REPO_ROOT / "sites" / "otzar" / \
        "templates" / "static" / "updates.html"
    if not updates_path.is_file():
        log.log("updates: template not found — figures NOT "
                "regenerated")
        return False
    titles = sorted(census_data["titles"],
                    key=lambda t: t["title"])
    totals = census_data["totals"]
    n = totals["titles"]
    total_segments = totals["segments_per_language"]
    from datetime import datetime
    month = datetime.now().strftime("%B %Y")
    from html import escape

    def label(value):
        return escape(value or "—").replace("{", "&#123;")

    shelf = []
    for t in titles:
        shelf.append(
            f"<b>{label(t['title'])}</b>, by {label(t['author_en'])} — "
            f"{t['segments'].get('he', 0):,} segments "
            f"({label(t['category'])}).<br>")
    block = (
        f"<h2>{month} — {number_word(n).capitalize()} seforim</h2>\n"
        f"            <p>The library has grown to "
        f"{number_word(n)} seforim — {total_segments:,} segments "
        f"in all, each presented in Hebrew with our English "
        f"translation alongside, segment by segment. The full "
        f"shelf:</p>\n"
        f"            <p>" + "\n".join(shelf) + "</p>")
    text = updates_path.read_text(encoding="utf-8")
    pat = re.compile(
        r"<h2>[^<]*— [^<]*seforim</h2>\s*<p>The library has grown "
        r"to .*?</p>\s*<p>.*?</p>", re.S)
    if not pat.search(text):
        log.log("updates: census block pattern not found — figures "
                "NOT regenerated")
        return False
    new_text = pat.sub(lambda _: block, text, count=1)
    if new_text != text:
        updates_path.write_text(new_text, encoding="utf-8")
        log.log(f"updates: census block regenerated "
                f"({n} titles, {total_segments:,} segments) in "
                "the fork checkout")
        # No deploy script lives in the fork (the layer's
        # deploy-layer.sh is retired with the layer machinery):
        # the operator redeploys the site to publish the new
        # figures (deployment is PNSFR-11 / PNSFR-13 work).
        log.log("updates: template updated in the fork checkout "
                "— redeploy the site to publish it")
    else:
        log.log("updates: census figures already current")
    return True


# ---------------------------------------------------------------- fetch


def fetch_translations(log: oc.Logger) -> str:
    """Fetch + fast-forward the translations clone; return the
    master commit. Aborts the run if the clone is dirty — the
    poller never tramples a human's working tree."""
    def git(*args):
        return subprocess.run(
            ["git", "-C", str(TRANSLATIONS), *args],
            capture_output=True, text=True, timeout=600)
    if not (TRANSLATIONS / ".git").exists():
        # The poller's own clone — never the human's ~/git clone,
        # which may sit on a work branch with state of its own.
        TRANSLATIONS.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(
            ["git", "clone", "--branch", "master",
             "https://github.com/Otzar-Patuach/translations.git",
             str(TRANSLATIONS)],
            capture_output=True, text=True, timeout=1800)
        if r.returncode != 0:
            raise RuntimeError(
                f"poller clone failed: {r.stderr[-300:]}")
    st = git("status", "--porcelain")
    # Untracked __pycache__ dirs are bytecode litter from the
    # converter running workspace tools — not a human working
    # tree. Everything else (tracked changes, other untracked
    # paths) still aborts the poll.
    dirty = [ln for ln in st.stdout.splitlines()
             if not (ln.startswith("?? ") and "__pycache__" in ln)]
    if dirty:
        raise RuntimeError(
            "translations clone is dirty — aborting this poll "
            f"(first entries: {dirty[:3]})")
    branch = git("branch", "--show-current").stdout.strip()
    if branch != "master":
        raise RuntimeError(
            f"poller clone is on branch {branch!r}, not master — "
            "aborting this poll rather than merging master into "
            "someone's work branch")
    r = git("fetch", "origin", "master")
    if r.returncode != 0:
        raise RuntimeError(f"git fetch failed: {r.stderr[-300:]}")
    r = git("merge", "--ff-only", "origin/master")
    if r.returncode != 0:
        raise RuntimeError(f"git ff-merge failed: {r.stderr[-300:]}")
    head = git("rev-parse", "--short", "HEAD").stdout.strip()
    return head


# ---------------------------------------------------------------- main


def main():
    log = oc.Logger("ingest")
    # One poller at a time: a long load must not be doubled by the
    # next timer tick.
    import fcntl
    oc.ensure_dirs()
    run_lock = open(oc.AUTO_DIR / "ingest.lock", "a+")
    try:
        fcntl.flock(run_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log.log("another ingest poll is already running — exiting")
        return 0
    state = oc.load_json_file(STATE_PATH, {"books": {}}) or \
        {"books": {}}
    books_state = state.setdefault("books", {})
    current_code = code_hash()
    code_changed = state.get("code_hash") != current_code
    if code_changed:
        log.log("pipeline code changed since the last recorded run "
                "— failed books will be retried")
    summary = []
    loaded, failed, deferred, gaps, skipped = [], [], [], [], []

    try:
        commit = fetch_translations(log)
    except Exception as e:
        log.summary_block("INGEST RUN ABORTED", [str(e)])
        return 1
    log.log(f"ingest poll: translations master at {commit}")

    workspaces = []
    for child in sorted(TRANSLATIONS.iterdir()):
        if not child.is_symlink() and child.is_dir() and (child / "site.json").is_file():
            workspaces.append(child)
    all_book_dirs = [d.name for d in sorted(TRANSLATIONS.iterdir())
                     if d.is_dir() and not d.name.startswith(".")
                     and d.name not in ("changelog.d", "scouting")]
    no_config = [d for d in all_book_dirs
                 if d not in {w.name for w in workspaces}]
    if no_config:
        log.log("workspaces without site.json (not loadable, not "
                f"guessed): {', '.join(no_config)}")

    changed = []
    candidates = []
    from collections import Counter
    for ws in workspaces:
        try:
            cfg = stage_book.load_site_config(ws)
            candidates.append((ws, cfg))
        except (ValueError, OSError, stage_book.ConvertError) as e:
            failed.append((ws.name, "config", str(e)))
    destinations = Counter(stage_book.staged_as(cfg) for _, cfg in candidates)
    slugs = Counter(cfg["slug"] for _, cfg in candidates)
    for ws, cfg in candidates:
        slug = cfg["slug"]
        destination = stage_book.staged_as(cfg)
        if {slug, destination, ws.name} & PINNED_SLUGS:
            skipped.append(slug + " (pinned)")
            continue
        if destinations[destination] > 1 or slugs[slug] > 1:
            failed.append((slug, "config", "duplicate slug or staging directory"))
            continue
        try:
            files = loadable_inputs(ws, cfg)
            h = tree_hash(ws, files)
        except (ValueError, OSError, stage_book.ConvertError) as e:
            failed.append((slug, "inputs", str(e)))
            continue
        st = books_state.get(slug, {})
        if st.get("status") == "loaded" and h == st.get("loaded_hash"):
            skipped.append(slug)
        elif h == st.get("attempted_hash") and \
                st.get("status") in ("failed", "smoke-failed") and not code_changed:
            skipped.append(slug + " (failed, unchanged)")
        else:
            changed.append((ws, cfg, h))
    log.log(f"changed books: {[c[1]['slug'] for c in changed] or 'none'}")

    def process_book(ws, cfg, h):
        slug = cfg["slug"]
        staged_name = stage_book.staged_as(cfg)
        entry = books_state.setdefault(slug, {})
        entry.update({"attempted_hash": h, "last_run": oc.now_iso()})
        # LICENCE FLAG (A.5): warning only, never blocks.
        lic = (cfg["metadata"].get("hebrew") or {}).get("license")
        if lic != "Public Domain" or cfg.get("licence_flag"):
            note = cfg.get("licence_flag_note") or \
                f"hebrew licence is {lic!r}"
            log.log(f"LICENCE FLAG: {slug}: {note}")
            summary.append(f"LICENCE FLAG: {slug}: {note}")
        # 1. convert
        staging_dir = STAGING_ROOT / staged_name
        try:
            report = stage_book.convert_isolated(ws, staging_dir,
                                        source_ref=commit)
        except stage_book.ConvertError as e:
            stage_name = "convert"
            if str(e).startswith("CONVERTER GAP"):
                stage_name = "converter-gap"
                gaps.append((slug, str(e)))
            else:
                failed.append((slug, stage_name, str(e)))
            entry.update({"status": "failed",
                          "last_error": f"{stage_name}: {e}"})
            oc.save_json_file(STATE_PATH, state)
            return
        for d in report["drops"]:
            log.log(f"  drop[{slug}]: {d['what']} — {d['why']}")
        log.log(f"converted {slug}: {report['segments']} segments, "
                f"{report['chapters']} chapters, "
                f"{report['units']} units")
        # 2. dry-run validation
        meta_name = f"{staged_name}.metadata.json"
        structure = (cfg["metadata"].get("structure")
                     or cfg.get("structure"))
        rc, out = loader_run(staged_name, meta_name, dry_run=True,
                             structure=structure, log=log,
                             tag=f"dry-{slug}")
        if rc != 0:
            failed.append((slug, "dry-run",
                           out.strip().splitlines()[-1]
                           if out.strip() else f"rc={rc}"))
            entry.update({"status": "failed",
                          "last_error": f"dry-run rc={rc}"})
            oc.save_json_file(STATE_PATH, state)
            return
        # 3. embed coordination + real load
        lock = oc.EmbedLock()
        if not lock.acquire():
            deferred.append((slug, "embed lock held"))
            entry.update({"status": "deferred"})
            oc.save_json_file(STATE_PATH, state)
            return
        try:
            embed_alive, embed_current, _p = oc.embed_pass_status()
            load_alive, _lp = oc.load_in_progress()
            if embed_alive or load_alive:
                why = (f"embed pass running "
                       f"({embed_current or 'unknown index'})"
                       if embed_alive else "another load running")
                deferred.append((slug, why))
                entry.update({"status": "deferred"})
                oc.save_json_file(STATE_PATH, state)
                return
            rc, out = loader_run(staged_name, meta_name,
                                 dry_run=False, structure=structure,
                                 log=log, tag=slug)
            if rc != 0:
                failed.append((slug, "load",
                               out.strip().splitlines()[-1]
                               if out.strip() else f"rc={rc}"))
                entry.update({"status": "failed",
                              "last_error": f"load rc={rc}"})
                oc.save_json_file(STATE_PATH, state)
                return
        finally:
            lock.release()
        # 4. alt titles
        arc, _aout = apply_alt_titles(log)
        if arc != 0:
            log.log(f"WARNING: alt-titles writer returned {arc} "
                    f"after loading {slug}")
        # 5. smoke checks
        ok = smoke_checks(cfg["title"]["en"], report["segments"],
                          staging_dir / "book.json", log)
        ok = version_brand_check(cfg["title"]["en"], log) and ok
        if not ok:
            failed.append((slug, "smoke",
                           "post-load smoke checks failed (the "
                           "load itself completed — see log)"))
            entry.update({"status": "smoke-failed", "last_error": "post-load smoke checks failed",
                          "attempted_hash": h})
            oc.save_json_file(STATE_PATH, state)
            return
        entry.update({"loaded_hash": h, "attempted_hash": h,
                      "status": "loaded",
                      "title": cfg["title"]["en"],
                      "segments": report["segments"],
                      "last_error": None})
        loaded.append((slug, cfg["title"]["en"],
                       report["segments"], h[:12]))
        oc.save_json_file(STATE_PATH, state)


    for ws, cfg, h in changed:
        try:
            process_book(ws, cfg, h)
        except Exception as e:
            slug = cfg['slug']
            failed.append((slug, 'internal', f'{type(e).__name__}: {e}'))
            books_state.setdefault(slug, {}).update(
                {'status': 'failed', 'attempted_hash': h,
                 'last_error': f'internal: {e}'})
            oc.save_json_file(STATE_PATH, state)
            log.log(f'ERROR processing {slug}: {type(e).__name__}: {e}')
    # 6. census + updates figures — only when something loaded.
    census_data = None
    if loaded:
        census_data = census(log)
        if census_data:
            t = census_data["totals"]
            log.log(f"census: {t['titles']} titles, "
                    f"{t['segments_per_language']:,} segments per "
                    f"language, ES docs {t['es_text_docs']}")
            regenerate_updates_figures(census_data, log)

    standing = [(slug, st.get("last_error"))
                for slug, st in sorted(books_state.items())
                if st.get("status") in ("failed", "smoke-failed")]
    state["code_hash"] = current_code
    oc.save_json_file(STATE_PATH, state)
    lines = [
        f"loaded: {len(loaded)}",
        *[f"  + {t} — {n} segments/language, hash {h}"
          for _s, t, n, h in loaded],
        f"failed: {len(failed)}",
        *[f"  ! {s} [{stage}] {err}" for s, stage, err in failed],
        f"converter gaps: {len(gaps)}",
        *[f"  ? {s}: {err}" for s, err in gaps],
        f"deferred: {len(deferred)}",
        *[f"  ~ {s}: {why}" for s, why in deferred],
        f"unchanged/skipped: {len(skipped)}",
        f"standing failures: {len(standing)}",
        *[f"  ! {s}: {e}" for s, e in standing],
        f"workspaces without site.json: {len(no_config)}",
        *([f"  - {', '.join(no_config)}"] if no_config else []),
    ]
    if census_data:
        t = census_data["totals"]
        lines.append(
            f"census: {t['titles']} titles / "
            f"{t['segments_per_language']:,} segments per language")
    log.summary_block("INGEST RUN SUMMARY", lines)
    (oc.STATE_DIR / "last-ingest-summary.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
