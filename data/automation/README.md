# OpenSefer — site automations

Two unattended automations for the reading site (specs of
Nov 12, 2026; they run on the VPS, against the deployed instance at
`~/sefaria-otzar/`):

| Piece | What it does |
|---|---|
| `stage_book.py` | **The canonical staging converter (A.4).** One converter, workspace → the staging shape `load-book.py` consumes. Replaces the per-book one-off converters of the Nov 12 imports. |
| `markup_to_html.py` | The staging-boundary asterisk→HTML converter (Addenda 53/61), applied by `stage_book.py` at staging time. Pipeline sources keep their `**` print markup; only staged files are converted. |
| `otzar_ingest.py` | **Spec A poller.** Every 15 min (systemd timer): fetch translations master, tree-hash each book's loadable inputs, convert and load changed books with deferred embedding, re-apply alt titles, smoke-check, recount the library, regenerate the /updates census figures. |
| `embed_sweep.py` | **Spec B sweep.** Nightly 03:30 America/New_York: census embedding coverage per title; check every title for edited or removed content through the loader's own embed path (`embed_library_local.py`). |
| `site_census.py` | Read-only census run inside a one-off web container (Mongo segment counts — the Nov 12 method — ES totals, pgvector coverage). Shared by both automations. |
| `otzar_common.py` | Shared machinery: the one embed lock, one-off-container runner, deferral checks, logging. |
| `otzar-ingest.service/.timer`, `otzar-embed-sweep.service/.timer` | systemd units (installed to `/etc/systemd/system/`). |

Run the timers from the fork checkout with the deployment's Compose project name and environment. Export `OTZAR_DATA_DIR` to the same host path supplied to Compose if overriding its default. The poller stages books in this directory, or in its `OTZAR_STAGING_DIR` subdirectory. Each conversion runs in a separate network-isolated Python container. The web jobs use the deployed Compose configuration and the internal web service for verification.

## The shared lock and deferral (B.3)

One file lock: `~/sefaria-otzar/automation/embed.lock`. Neither
automation embeds while the lock is held **or** while an
`embed_library_local.py` process it did not start is alive — which
is how both defer to manually launched embed passes (the
full-library pass of Nov 12, 2026 predates the lock; it announces
itself by its process and by `~/sefaria-otzar/embed-full.log`).
Deferral is logged, exits the sweep with code 3, and is **not** a
load attempt: deferred books are retried on the next poll.

## State and logs (on the VPS, outside any repo)

```
~/sefaria-otzar/automation/
  embed.lock                     the shared embed lock
  translations-clone/            the poller's OWN clone of the
                                 translations repo (master only —
                                 never the human's ~/git clone,
                                 which may sit on a work branch)
  state/ingest-state.json        per book: loaded_hash, attempted_hash, status
  state/last-ingest-summary.txt  one-screen summary of the last poll
  state/last-sweep-summary.txt   one-screen summary of the last sweep
  logs/ingest.log                append-only (A.5)
  logs/embed-sweep.log           append-only (B.4)
```

## site.json — the per-book config (A.4)

Per-book differences are declared in a small `site.json` inside the
book's workspace in the translations repo — never hard-coded by
book name in the converter. Required: `slug`, `shape`, `title`
{en, he}, `metadata` (the loader metadata: author, categories,
hebrew {version_title, license, source}, english — the licence is
required, a book is never staged without it). Optional: `staged_as`
(staging dir name, for books staged under a shorter name in Nov 12),
`author_record` / `source_record` (carried onto the staged
book.json), `licence_basis`, `licence_flag` + `licence_flag_note`
(A.5: a licence other than Public Domain, or a rights notice,
prints a LICENCE FLAG line in every load report for the book —
warning only), `structure` ("flat"/"parts" — a recorded human
decision for the loader's structure gate), and `shape_options`:

- `schema3`: `book_json` (default `book.json`), `english_files`
  (workspace-relative globs copied into staging `en/`),
  `apparatus_not_loaded` (declared drops).
- `flat-items`: `book_json`, `en_json`, `parts`
  ([{match, title_en, title_he}] — unit titles by source part
  value), `drop_types` (default ["fig"]), `kind_map`,
  `strip_kept_markers` (default true), `apparatus_not_loaded`.
- `md-pairs`: `batches_dir`, `batches_index`, `first_batch`,
  `parser_dir`, `parts` ([start_page, title_he, title_en]),
  `apparatus_not_loaded`.
- `rows`: `book_json` (default `data/book.json`), `tools_dir`
  (default `tools` — the bundle's own `inline.py`),
  `apparatus_not_loaded` (entries may interpolate the exclusion
  counts `{story}` / `{single}` / `{epigraph}`).
- `unsupported`: `note` — the workspace has no converter-supported
  loadable source yet; any change to it reports a loud CONVERTER
  GAP instead of loading anything.

A workspace with no `site.json` is reported by name in every poll
and never guessed at.

## Failure semantics (A.3)

The converter builds staging in a temp dir and swaps it into place
only on success, and the loader validates totally before any write
and prints its plan on `--dry-run` (which the poller always runs
first) — so conversion/validation failures leave the live site
exactly as it was. A failed book is recorded with its attempted
hash and is not retried until its files change. One book's failure
never stops the run.

## Running by hand

```sh
# one poll / one sweep, exactly as the timers run them
sudo systemctl start otzar-ingest.service
sudo systemctl start otzar-embed-sweep.service
systemctl list-timers otzar-ingest.timer otzar-embed-sweep.timer

# convert one book without loading (converter acceptance work)
python3 stage_book.py --workspace ~/git/translations/tal-oros \
    --out /tmp/staging/tal-oros
```
