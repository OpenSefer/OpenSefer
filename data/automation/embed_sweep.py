#!/usr/bin/env python3
"""embed_sweep.py — Spec B: the nightly embedding catch-up sweep.

Books loaded with --no-embed are on the site but invisible to
semantic search. This sweep makes that debt self-clearing:

  1. Census every title in the site's Index (site_census.py, the
     Nov 12 counting method): segments per language vs segments
     covered by embedding, per title.
  2. For every title with a shortfall, embed the missing chunks
     through the SAME embed path the loader's step 10 uses —
     data/embed_library_local.py, invoked per title. That job is
     change-detected and resumable at unit granularity, so a title
     with no shortfall costs one no-op pass, a killed sweep resumes
     where it left off, and chunks are never duplicated.
  3. Re-census and report: titles checked, titles with shortfall,
     chunks embedded per title, totals before/after, any title
     still short (with the error).

Coordination (B.3): the sweep takes the ONE shared embed lock
(otzar_common.EmbedLock). If the lock is held, or an
embed_library_local.py process the sweep did not start is alive —
the manually launched full-library pass of Nov 12, 2026 is the
standing example — the sweep DEFERS: it logs why and exits 3,
embedding nothing, so it can never run concurrently with another
embed job or starve/corrupt the running pass. It also refuses to
start while a book load is in flight.

Exit codes: 0 = library fully covered; 1 = a title remains short
after the run (B.4); 3 = deferred (lock held / sibling embed job
running); 2 = census failure.

Runs nightly at 03:30 America/New_York under a systemd timer.
Report: logs/embed-sweep.log (append-only) + a one-screen summary,
also written to state/last-sweep-summary.txt.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import otzar_common as oc  # noqa: E402

EXIT_OK, EXIT_SHORT, EXIT_ERROR, EXIT_DEFERRED = 0, 1, 2, 3


def census(log):
    rc, out = oc.run_django_script(
        "/app/otzar-automation/site_census.py",
        name="otzar-sweep-census", timeout=1800)
    if rc != 0:
        log.log(f"census FAILED rc={rc}: {out[-800:]}")
        return None
    try:
        line = [ln for ln in out.splitlines()
                if ln.lstrip().startswith("{")][-1]
        return json.loads(line)
    except (json.JSONDecodeError, IndexError):
        log.log(f"census output unparsable: {out[-800:]}")
        return None


def shortfall(title_row):
    """Segments missing coverage, summed over both languages."""
    seg = title_row["segments"]
    cov = title_row["segments_covered"]
    return (seg.get("he", 0) - cov.get("he", 0)) + \
        (seg.get("en", 0) - cov.get("en", 0))


def embed_title(title, log):
    rc, out = oc.run_container(
        ["python", "/app/otzar-data/embed_library_local.py",
         "--index-title", title],
        name="otzar-sweep-embed", timeout=60 * 60 * 6)
    chunks = None
    units = None
    for line in out.splitlines():
        log.log(f"  embed[{title}]: {line}")
        if "Chunks written:" in line:
            chunks = line.rsplit(":", 1)[1].strip()
        if "Units embedded:" in line:
            units = line.rsplit(":", 1)[1].strip()
    return rc, chunks, units, out


def main():
    log = oc.Logger("embed-sweep")
    lock = oc.EmbedLock()
    if not lock.acquire():
        log.summary_block(
            "EMBED SWEEP DEFERRED",
            ["the shared embed lock is held by another job — "
             "embedding nothing this run"])
        (oc.STATE_DIR / "last-sweep-summary.txt").write_text(
            "DEFERRED: embed lock held\n", encoding="utf-8")
        return EXIT_DEFERRED
    try:
        alive, current, _pids = oc.embed_pass_status()
        load_alive, _lp = oc.load_in_progress()
        if alive or load_alive:
            why = (f"a sibling embed job is running "
                   f"(full-library pass: on "
                   f"{current or 'unknown index'})" if alive
                   else "a book load is in flight")
            log.summary_block(
                "EMBED SWEEP DEFERRED",
                [why + " — the sweep defers to it (Spec B.3); "
                       "nothing embedded this run"])
            (oc.STATE_DIR / "last-sweep-summary.txt").write_text(
                f"DEFERRED: {why}\n", encoding="utf-8")
            return EXIT_DEFERRED

        before = census(log)
        if before is None:
            return EXIT_ERROR
        bt = before["totals"]
        log.log(f"sweep census BEFORE: {bt['titles']} titles, "
                f"{bt['segments_per_language']:,} segments/language "
                f"({2 * bt['segments_per_language']:,} segment-"
                f"language units), covered "
                f"{bt['segments_covered_per_language']:,}, "
                f"chunks {bt['chunks']:,}")

        short = [t for t in before["titles"] if shortfall(t) > 0]
        log.log(f"titles with shortfall: "
                f"{[t['title'] for t in short] or 'none'}")
        embedded = []
        errors = []
        for t in short:
            rc, chunks, units, _out = embed_title(t["title"], log)
            if rc != 0:
                errors.append((t["title"], f"embed rc={rc}"))
            embedded.append((t["title"], units, chunks))

        after = census(log)
        if after is None:
            return EXIT_ERROR
        at = after["totals"]
        still_short = [t for t in after["titles"]
                       if shortfall(t) > 0]
        lines = [
            f"titles checked: {at['titles']}",
            f"titles with shortfall at start: {len(short)}",
            *[f"  ~ {title}: {units} units embedded, "
              f"{chunks} chunks written"
              for title, units, chunks in embedded],
            f"totals before: covered "
            f"{bt['segments_covered_per_language']:,} / "
            f"{2 * bt['segments_per_language']:,} segment-language "
            f"units; chunks {bt['chunks']:,}",
            f"totals after:  covered "
            f"{at['segments_covered_per_language']:,} / "
            f"{2 * at['segments_per_language']:,} segment-language "
            f"units; chunks {at['chunks']:,}",
            f"titles still short: {len(still_short)}",
            *[f"  ! {t['title']}: short "
              f"{shortfall(t)} segment-language units"
              for t in still_short],
            *[f"  ! {title}: {err}" for title, err in errors],
        ]
        log.summary_block("EMBED SWEEP SUMMARY", lines)
        (oc.STATE_DIR / "last-sweep-summary.txt").write_text(
            "\n".join(lines) + "\n", encoding="utf-8")
        return EXIT_SHORT if (still_short or errors) else EXIT_OK
    finally:
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
