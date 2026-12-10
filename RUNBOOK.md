# Runbook — OpenSefer setup and operations

This runbook sets up an OpenSefer instance from this fork and keeps
it running. It is the operator's copy of the layer repo's live
rules (`SETTINGS.md`, `data/README.md`,
`semantic-search/README.md`). The layer repo stays the historical
record. This file is the live one.

Status: the fork is not yet bootable as OpenSefer. Phase 2 (operator
settings and compose) is pending. Every step below that needs Phase 2
says so. Do not run a step whose dependency is pending and expect it
to work.

## 1. What this stack is

- **Web:** Django + MongoDB + React, from this fork.
- **Site package:** `sites.otzar`. `SITE_PACKAGE = "sites.otzar"`
  in the operator file selects it. That line is the one
  indispensable setting.
- **Search:** Elasticsearch 8.8.2 on the compose network, plus a
  pgvector Postgres for semantic search.
- **Embedder:** a small service (`deploy/embedder`) that runs
  BAAI/bge-m3 (1024-dim, L2-normalized, CPU only). It serves the
  query path and the batch embed job. One model serves both sides.
  Different models' vectors are incomparable.
- **Assistant:** the Library Assistant (ai-chatbot) is a separate
  repo. This fork carries only the Django-side settings. See
  section 7.

## 2. First setup (fresh host)

### 2.1 Check out the fork

Check out this fork at the branch that holds the Otzar work. The
work lands as one branch per phase. Do not deploy from a branch
that is mid-phase.

### 2.2 Write the operator file — PENDING (Phase 2, decision D4)

`deploy/local_settings.py` does not exist yet. Build it from
`sefaria/local_settings_example.py` plus the six blocks in the
layer `deploy/local-settings-additions.py`. Apply the layer blocks
as direct settings where the value is fully ours. Keep the append
pattern only where it still earns its place (the `MIDDLEWARE`
append for the theme middleware).

Carry these blocks over:

- Block 1: `MIDDLEWARE` append (theme middleware).
- Block 2: `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` for the
  public hostname.
- Block 4: `SEARCH_URL = "http://elasticsearch:9200"`.
- Block 5: `TEMPLATES` `DIRS` prepend (the package templates stay
  in one place).
- Block 6: `OTZAR_PDF_DIR = "/app/otzar-pdfs"`.

Delete Block 3 (`STATICFILES_DIRS` shadowing). The logo files are
tracked files at their real paths now. Shadowing has no job left.

Apply the two body edits:

- `DOMAIN_MODULES` library and voices both point at the public
  host for `en` and `he`. Keep the voices key. `sefaria/hosts.py`
  indexes it with no guard. Removing it crash-loops web.
- `CHATBOT_USE_LOCAL_SCRIPT = False`.

Keep `DEBUG = True` for now. The user ruled that it stays on.
See section 8 for the off-switch. Do not flip it in this task.

### 2.3 Compose file — PENDING (Phase 2, decision D4)

`deploy/docker-compose.otzar.yml` does not exist yet. Fold the
layer file into the fork. Keep the service set: web, node, db,
cache, elasticsearch, pgvector, embedder. Fix the embedder build
path to the fork path (`deploy/embedder`).

Service notes (from the layer compose file):

- `web` builds from this fork. It publishes only
  `127.0.0.1:8090:8000`. It mounts the checkout at `/app` and the
  data directory read-only at `/app/otzar-data`.
- `node` runs the SSR server bundle (`node:20-bookworm`).
- `db` is `mongo:4.4`. No published port, no auth (network-only).
- `cache` is Redis. No published port.
- `elasticsearch` is `docker.elastic.co/elasticsearch/elasticsearch:8.8.2`.
  Single-node, security off, 512 MiB heap inside a 1.5 GiB cap.
  Volumes `es-data` and `es-plugins`. No published port.
- `pgvector` is `pgvector/pgvector:pg16`. Volume `pgvector-data`.
  No published port.

Host prerequisite: Elasticsearch wants `vm.max_map_count`
1048576. The live VPS is an OpenVZ container and the value cannot
be raised from inside. With single-node discovery the check is a
startup warning, not a failure. The node runs green at 65530.

### 2.4 Secrets — environment only

Secrets never enter the repo. `SECRET_KEY`, the JWT signing key,
chatbot secrets, pgvector credentials, and tokens come from
environment files on the host only. The operator file reads them
with `os.environ.get`. Never commit a real value.

Known env files on the live host (VPS only, mode 600):

- The web env file: `CHATBOT_API_BASE_URL`,
  `CHATBOT_USER_ID_SECRET`, `SEMANTIC_SEARCH_API_TOKEN`.
- `.otzar-semantic.env`: the `PGVECTOR_*` credentials for the
  `vector_db` Django alias, plus `SEMANTIC_EMBEDDER_BACKEND`
  (`local`) and `LOCAL_EMBEDDER_URL`
  (`http://embedder:8000`).

Known wart: `SECRET_KEY` and the JWT signing key are still the
example file's placeholder strings. Rotating them invalidates all
sessions. That rotation is a separate decision, not part of this
runbook.

## 3. Fresh-database checklist

Run these steps on any fresh Django database. The rows live only
in the database (runtime state). A fresh database has none of them.

### 3.1 Remote-config rows

Create exactly two rows (Django admin or shell on the live DB):

| Key | Value | Type |
|---|---|---|
| `feature.chatbot.anonymous_enabled` | `false` | bool |
| `feature.chatbot.anonymous_free_answers` | `2` | int |

Without the first row, the Library Assistant returns for
anonymous visitors. The gate defaults to on. Without the second
row, the code default applies instead of 2 free answers.

### 3.2 Entity-search standing step

After the first load that adds a book or an author, run
`data/fix_entity_search.py` inside the web container (section 6).
It pools the author topics and rebuilds the entity indexes. The
topic indexer refuses to run while the `library` TopicPool is
empty.

## 4. Elasticsearch index build

1. Start the service and wait for the cluster health endpoint to
   answer from the web container:
   `GET http://elasticsearch:9200/_cluster/health`.
2. Run upstream's own reindex inside the web container:

   ```sh
   DJANGO_SETTINGS_MODULE=sefaria.settings PYTHONPATH=/app \
     REINDEX_ALLOW_SHARED_INDEX=true \
     python scripts/scheduled/reindex_elasticsearch_cronjob.py
   ```

   It builds the indices and aliases through
   `sefaria.search.TextIndexer` (per-version `index_version`,
   alias swap). `SEARCH_INDEX_ON_SAVE = False`, so indexing stays
   a deliberate batch step. Re-run it after every book load, or
   call `TextIndexer.index_version` for just the changed version.
3. Known behaviour at this corpus: the text index builds and swaps,
   then the run fails at the sheet sanity gate (new and current
   sheet counts are both 0 — this library has no sheets — and the
   gate refuses the alias swap). The failure also skips the entity
   phase. Standing procedure after the cronjob:
   - Run `index_entities(types=("book",))` standalone via
     `manage.py shell` if the book set changed.
   - Complete the `sheet` alias by hand (finalize's own swap
     shape) so sheet queries return 200/empty instead of 500.
   - Topic and category indexes are refused by upstream's indexers
     outright (empty corpora) and stay unbuilt.
4. Post-build, set `number_of_replicas: 0` on the indexes.
   Upstream restores 1, which is unassignable on a single node
   (permanent yellow). At 0 the cluster is green.

### 4.1 ES plugins

The stock ES image ships zero plugins. Upstream's index settings
need `analysis-icu` and the text mapping needs upstream's own Java
analyzer plugins `sefaria-naive-lemmatizer` and
`sefaria-naive-lemmatizer-less-prefixes` (Sefaria/Sefaria-ElasticSearch
release 1.1.6). All three live in a dedicated `es-plugins` named
volume over `/usr/share/elasticsearch/plugins`, so they survive
container recreation.

Provisioning is Phase 2 work. The vendored zips, the manifest, and
the install script move with the compose file
(`deploy/es-plugins/`, `deploy/es-plugins-manifest.json`,
`deploy/install-es-plugins.sh`). On a fresh host, run
`deploy/install-es-plugins.sh`: it installs `analysis-icu` from
Elastic's official plugin source and the two vendored zips from
`file://` URLs, then verifies the plugin list and hashes against
the manifest.

### 4.2 Verification probes

- `POST /api/search-wrapper/es8` `{"query":"Creator","type":"text"}`
  returns 200 with Tomer Devorah hits.
- Same endpoint, a Hebrew word from the text (for example `האדם`),
  returns hits.
- Nonsense control (`zxqwvbnm`) returns 200 with zero hits.
- The reader's "Search in this Text" returns results.

## 5. pgvector schema step and embed pass

### 5.1 Schema

Apply the patched schema once, after the pgvector service first
starts. The step is idempotent. The schema is the fork's
`semantic_search/sql/schema.sql`, already patched to 1024-dim.

```sh
docker exec -i sefaria-otzar-pgvector-1 psql -U pgvector -d pgvector \
  -v ON_ERROR_STOP=1 -f - < Sefaria-Project/semantic_search/sql/schema.sql
```

### 5.2 Embed pass

Run the batch job from the web image's environment. It is
change-detected and resumable. Re-run it freely.

```sh
docker compose -f docker-compose.otzar.yml run --rm web \
  python /app/otzar-data/embed_library_local.py
```

The job chunks the library by section, embeds with the local
embedder service, and upserts into the pgvector tables through
upstream's own models. A unit's `section_text_hash` row is written
only after its chunk and vector rows are upserted, so a failed
unit is retried on the next run, never skipped forever. Stale units
are pruned on reload.

One model, both sides: the query path and the batch job both use
`LocalEmbedder` (BAAI/bge-m3). Changing the model means: change
`EMBED_MODEL`, update the dimension if it differs, wipe the
pgvector volume, and re-run the embed job for the whole library.

No external key: `GEMINI_API_KEY` stays empty. If the backend
setting were flipped back to `gemini`, the API would 503 again
(no key). It cannot silently start billing an external service.

### 5.3 API check

```sh
curl -s http://127.0.0.1:8090/api/knn-search \
  -H 'Content-Type: application/json' \
  -d '{"query": "חסד", "result_limit": 3}'
```

Note: upstream removed the Bearer-token auth check from
`KnnSearch.post` between the layer pin and the fork base
(`DIVERGENCE.md` section 4). The endpoint takes no
`Authorization` header at the fork base. The layer
`semantic-search/README.md` still shows a Bearer token. That
statement is stale. Send the token or not; the answer is the
same.

A Hebrew query and an English query should return real results.
A nonsense query should return 200 with zero hits.

## 6. Loading a book

A book is loadable when the pipeline has finished it: its
`book.json` (schema-3, segment-aligned Hebrew) plus the English
text files, and a small metadata file next to it. The metadata
carries what the site record needs that `book.json` does not: the
author (en + he), the book's place in the category tree, the Hebrew
edition's version title and licence (required — the load refuses
to run without it), and the English version title. A complete
worked example ships at `data/tomer-devorah.metadata.json`. The
full format is in the `load-book.py` docstring.

### 6.1 Staging step (standing, before every load)

Pipeline book text carries emphasis as asterisk markup (`**bold**`,
`***bold-italic***`, English `*italic*`). The site renders segment
text as HTML and would show the raw asterisks. Convert the markup
on the staged copy, every time a book is staged from pipeline
sources:

```sh
python3 data/automation/markup_to_html.py ~/sefaria-otzar/data/<book>/   # dry-run census first
python3 data/automation/markup_to_html.py --apply ~/sefaria-otzar/data/<book>/
```

Never rewrite the pipeline sources. The conversion happens on the
staged copy only.

### 6.2 Dry run, then load

Run the loader inside the web container (files under
`/app/otzar-data/`, the read-only mount of the host data
directory):

```sh
DJANGO_SETTINGS_MODULE=sefaria.settings PYTHONPATH=/app \
  python /app/otzar-data/load-book.py \
    --book /app/otzar-data/<book>/book.json \
    --metadata /app/otzar-data/<book>/<book>.metadata.json \
    --dry-run          # validate + print the plan, write nothing
```

Drop `--dry-run` to load. Re-running on the same title is a clean
replace: the title's old version documents and search entries are
removed and rewritten from the files. To correct a book, fix the
pipeline output and re-run the tool.

Invocation note: the loader's verification step probes the site
over HTTP. Only `http://127.0.0.1:8000` passes from inside the
stack (the public name is behind Cloudflare Access; the compose
service name `web` is rejected by Django's `ALLOWED_HOSTS` with
a 400). Run the loader in a container that shares the web
container's network namespace.

A successful load ends in `LOAD COMPLETE` (verification and embed
step included). Every load ends with step 10: the title is embedded
into the pgvector store. `load-book.py --no-embed` skips the step,
loudly. The title is then invisible to semantic search (and to the
Library Assistant's `semantic_search` tool) until the job is run
for it (section 5.2).

### 6.3 After the load

- Re-run the ES reindex (section 4). `SEARCH_INDEX_ON_SAVE` is
  `False`, so a load never indexes by itself.
- Run the entity-search maintenance pass
  (`data/fix_entity_search.py`) after any load that adds a book or
  a new author. It pools every current author slug into the
  `library` TopicPool and runs upstream's
  `index_entities(types=("topic", "book", "category"))`. Verify the
  counts it leaves behind (topic = number of pooled authors; book =
  number of Index records; category = number of categories holding
  at least 2 books). Spot-check
  `/api/entity-search?type=author&q=<an author>` and
  `?type=book&q=<a title>`. Run it while no `load-book` is active.
  Flag: the script is a rewrite from the README spec. It was not
  run against a live instance. Check the counts on the first live
  run before you trust the result.
- Append a dated entry to the Updates page (`/updates`) in the same
  change: title, author, category, segment count, newest first.
  The same duty applies when a user-visible feature ships. Entries
  state only what is live and verified. No coming-soon claims.

### 6.4 Automation (host-side)

The ingest poll and the embed sweep run on the host, not in the
fork. The fork carries the scripts. The host carries the timers.

- `data/automation/otzar_ingest.py`: 15-minute ingest poll.
  Publish first, embed later (the embed is the slow step; the
  nightly sweep backfills). Flag: step 4 calls
  `/app/otzar-data/links-pilot/apply_alt_titles.py`, which exists
  in neither repo. The ingest step fails until that script exists
  or the step is removed.
- `data/automation/embed_sweep.py`: nightly embed sweep at 03:30
  America/New_York.
- The systemd units (`otzar-ingest.service` / `.timer`,
  `otzar-embed-sweep.service` / `.timer`) stay operator-side.
  They are not fork files.

## 7. Library Assistant — what this fork does and does not do

The fork carries only the Django side: the `CHATBOT_*` settings
in the operator file, the chatbot bundle URL wiring, and the
remote-config rows (section 3.1). Those settings are pending with
Phase 2.

The ai-chatbot service itself is a separate repo. Its seven
patches, four prompt files, compose file, and deploy script do NOT
live in this fork. They stay a patch-and-deploy assembly against
`Sefaria/ai-chatbot` at the pin in the layer
`assistant/upstream.pin`. Where that assembly lives after the
layer retires is decision D1 (`DIVERGENCE.md` section 5).

Live behaviour to confirm after Phase 2 and Phase 8:

- The assistant widget loads for a logged-in user.
- It stays off for anonymous visitors (remote-config row,
  section 3.1).
- One trial question answers end to end through the self-hosted
  chat service.
- The assistant answers from this library only.

## 8. DEBUG off-switch

`DEBUG` stays `True` for now (user ruling, 2026-11-11). This is
the record of the off-switch for when that changes.

1. Change the `DEBUG = True` line in the operator file to
   `DEBUG = False`, then restart the web service. Nothing else in
   the chain overrides it.
2. `ALLOWED_HOSTS` is already satisfied: the base list covers
   localhost and Block 2 adds the public hostname. Django will not
   reject our hosts with DEBUG off.
3. Solve statics first. The web service is Django's `runserver`
   (upstream Dockerfile `CMD`) and there is no whitenoise in
   `settings.py`. Runserver serves `/static/` only under DEBUG
   (or `--insecure`). Flipping DEBUG without a static plan (Apache
   serving the statics, or whitenoise) breaks all CSS, JS, and
   images. Do not flip it alone.
4. Template caching turns on with the flip (`settings.py` sets the
   cached loader's `CACHE: not DEBUG`). Template edits then need a
   restart to show. Harmless, but know it.
5. Error mail goes to `ADMINS`, currently a placeholder address.
   Set a real one in the same change or errors go nowhere.

## 9. Reindex procedure (full)

Use this after a data restore, a schema change, or a bulk load.

1. Rebuild the ES indexes (section 4). Expect the sheet-gate
   failure and handle it as section 4 step 3 describes.
2. Rebuild the entity indexes with `data/fix_entity_search.py`
   (section 6.3).
3. Re-run the embed pass for the whole library (section 5.2).
   The job is change-detected, so it re-embeds only what changed.
4. Run the site census (`data/automation/site_census.py`) and
   compare it with the Phase 0 census baseline: book list,
   category list, schedule rows, search index state, pgvector
   coverage.
5. Probe the verification endpoints (sections 4.2 and 5.3).

## 10. What is still unverified

No live instance exists in this VM. The following were verified
only statically in Phase 11 (`DIVERGENCE.md` section 8). They need
a live fork instance before anyone calls the reimplementation
done.

- Boot with `SITE_PACKAGE = "sites.otzar"`. Home page, `/about`,
  `/terms`, `/privacy-policy`, `/updates`, `/site.webmanifest`,
  `/pdfs/index.json`, page titles.
- Reader, search (including semantic search), Library Assistant,
  edition-PDF links, static pages, against the Phase 0 census.
- Headless-browser probes (home, reader, `/texts`, `/calendars`,
  static pages, local and public). Zero page errors.
- Bundle grep for the override markers (Phase 5 is pending, so
  there are no markers yet).
- The full embed pass and the `/api/knn-search` probes.
- A dry-run `load-book.py` on a staged book.
- The `fix_entity_search.py` first live run.
- The `otzar_ingest.py` step 4 script.
