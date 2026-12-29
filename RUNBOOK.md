# Runbook — OpenSefer setup and operations

This runbook sets up an OpenSefer instance from this fork and keeps
it running. It is the operator's copy of the layer repo's live
rules (`SETTINGS.md`, `data/README.md`,
`semantic-search/README.md`). The layer repo stays the historical
record. This file is the live one.

Status: Phases 1-7, 9-11 are in the fork (decisions D1/D2/D4,
2026-12-10). The stack boots from a stock checkout plus an env
file and an operator settings file: the node image builds the JS
bundles, and web startup initializes the databases (section 2).

## 1. What this stack is

- **Web:** Django + MongoDB + React, from this fork, served by
  gunicorn with WhiteNoise serving `/static/` (section 8).
- **Site package:** `sites.otzar`. `SITE_PACKAGE = "sites.otzar"`
  in the operator file selects it. That line is the one
  indispensable setting.
- **Search:** Elasticsearch 8.8.2 on the compose network, plus a
  pgvector Postgres for semantic search.
- **Embedder:** a small service (`deploy/embedder`) that runs
  BAAI/bge-m3 (1024-dim, L2-normalized, CPU only). It serves the
  query path and the batch embed job. One model serves both sides.
  Different models' vectors are incomparable.
- **Assistant:** out of this fork (decision D1). No assistant
  service, patches, prompts, or settings are carried, and the
  widget is gated off in code. See section 7.

## 2. First setup (fresh host)

### 2.1 Check out the fork

Check out this fork at the branch that holds the Otzar work. The
work lands as one branch per phase. Do not deploy from a branch
that is mid-phase.

### 2.2 Write the operator file

The committed file is a template only (decision D4):

```sh
cp deploy/local_settings.example.py deploy/local_settings.py
```

`deploy/local_settings.py` is gitignored. Settings load it
first; the legacy `sefaria/local_settings.py` location still
works as a fallback, and when both exist the deploy file wins
and startup warns. Existing installations move by copying the
legacy file to `deploy/local_settings.py`, verifying boot, then
deleting the legacy copy. The operator derives
the real file from live settings; the template carries the
OpenSefer blocks (public host,
`SEARCH_URL` on the compose network, template `DIRS` prepend,
`OTZAR_PDF_DIR`, `SITE_PACKAGE = "sites.otzar"`,
`SEMANTIC_EMBEDDER_BACKEND = "local"`) and env-var names only.
Unused upstream integrations are dropped. `DOMAIN_MODULES`
library and voices both point at the public host; keep the
voices key (`sefaria/hosts.py` indexes it unguarded).
`DEBUG` comes from the environment and defaults to false
(section 8).

#### Upgrading an existing installation

Pulling the branch leaves the ignored operator file untouched
(`deploy/local_settings.py`, or the legacy
`sefaria/local_settings.py` on older installations). Back up
that file privately alongside the revision it belongs to.
Before starting the new web service, merge these changes
from `deploy/local_settings.example.py` while keeping host-specific
settings and secrets.

- Remove the entire `sites.otzar.middleware.OtzarThemeMiddleware`
  registration. The module has been deleted. Copy the new WhiteNoise
  middleware, storage and caching block. Reserve `/app/static-collected`
  exclusively for generated assets. Startup clears that directory.
- Remove the old `LOGGING` and `structlog.configure` overrides so
  the shared configuration scrubs request URLs. Put the site locale
  directory first in `LOCALE_PATHS`.
- Rebuild the images with
  `docker compose -f deploy/docker-compose.otzar.yml build web node`
  to install WhiteNoise and the current JS bundles, then
  recreate node and web as described in section 2.4.

The site ships compiled catalogs. When editing translations, regenerate
and commit the corresponding `django.mo` alongside `django.po`. For
Hebrew, run `msgfmt --check-format sites/otzar/locale/he/LC_MESSAGES/django.po -o sites/otzar/locale/he/LC_MESSAGES/django.mo`
on a development host with GNU gettext installed.

### 2.3 Compose file

`deploy/docker-compose.otzar.yml`, run from the repo root:

```sh
docker compose -f deploy/docker-compose.otzar.yml up
```

Service set: web, node, db, cache, elasticsearch, pgvector,
embedder (with a `/health` healthcheck). Only web publishes a
port (`127.0.0.1:8090:8000`). The checkout mounts at `/app` in
web; book data and PDFs mount read-only from `OTZAR_DATA_DIR` /
`OTZAR_PDF_HOST_DIR` (defaults `../../otzar-data`,
`../../otzar-pdfs`). There is no chatbot service. Secrets and
host options come from `deploy/.env` (section 2.5), which
Compose reads automatically.
Web waits for node to be healthy (bundles synced, SSR
answering), then initializes the databases, collects statics
into a private volume, and starts gunicorn, so the
stack serves pages and statics with `DEBUG=false` and no host
web-server static configuration (section 8). Put a reverse
proxy in front of the localhost port for public exposure; the
proxy needs no `/static/` location of its own.

On every web start, before collectstatic, the web command runs
`deploy/ensure_mongo_indices.py`, which creates the Mongo indexes
`sefaria.system.database.ensure_indices()` defines. This is load-
bearing, not cosmetic: nothing else in startup or deploy ever ran
that function, so a restored or fresh database silently had almost
no indexes and every link lookup was a full collection scan
(2026-12-15: a search reindex was on an 8-12 day ETA and
`/api/links` scanned all 393k links per request; creating the
indexes sped the reindex up ~150x). The script is idempotent
(~0.25s when the indexes already exist), waits a bounded time for
Mongo to accept connections, and is fail-open: failures are logged
with an `[ensure-mongo-indices]` prefix in the web container log
and startup continues. If pages or search are mysteriously slow
after a database restore, check that log line first. Run it
manually any time with
`docker compose -f deploy/docker-compose.otzar.yml exec web python deploy/ensure_mongo_indices.py`.

Next, `deploy/init.py` runs and fails closed: it verifies the
JS bundles and webpack stats are present, applies Django
migrations, seeds the remote-config rows (section 3.1) without
overwriting existing values, and applies the pgvector schema
(section 5.1; that step alone is fail-open, logged with an
`[init]` prefix, because a vector-store problem should degrade
semantic search rather than take the site down). Only then does
collectstatic run. A fresh host therefore needs no manual
migration, row-creation, or schema step.

Host prerequisite: Elasticsearch wants `vm.max_map_count`
1048576, and this is not warning-only: below the minimum it
refuses to start on the bootstrap check. Raise it on the host
where permitted; on hosts that cannot (for example a container
host where the sysctl belongs to the outer host), set
`node.store.allow_mmap=false` in the elasticsearch service
environment instead. On a fresh host run
`deploy/install-es-plugins.sh` before first start (section 4.1).

### 2.4 JS bundles (built into the node image)

The node service image (`deploy/node/Dockerfile`) builds the
production bundles at image-build time and ships them with the
production `node_modules` and the webpack stats files. No
manual bundle pre-build exists. On every node start, the
entrypoint clean-syncs bundles into the shared `js-bundles`
volume (web mounts it read-only for collectstatic) and stats
into the shared `js-stats` volume over web's `node/`
directory, where Django's webpack-loader reads them, then
starts the SSR server. Generated bundles/stats never land in
the checkout. The
healthcheck answers on `/healthz` only after that sync, and
web does not start collectstatic until node is healthy.

After a JS change, rebuild the image and recreate both
services so node syncs the new bundles and web re-collects
them:

```sh
docker compose -f deploy/docker-compose.otzar.yml build node
docker compose -f deploy/docker-compose.otzar.yml up -d --no-deps --force-recreate node web
```

Check both services' logs and verify a rendered page loads the
new client bundle with HTTP 200. The production webpack build
is memory-hungry; give the host several GB of free RAM (or
swap) for the image build, separate from the running stack's
footprint.

### 2.5 Secrets — environment only

Secrets never enter the repo. Required, no defaults, fail
closed when missing or empty: `SECRET_KEY`,
`JWT_SIGNING_KEY`, `SEMANTIC_SEARCH_API_TOKEN`,
`PGVECTOR_PASSWORD`. The committed `deploy/.env.example`
documents every variable the Compose file interpolates;
copy it to `deploy/.env`, generate each secret with
`openssl rand -hex 32`, and `chmod 600 deploy/.env`. Compose
reads `deploy/.env` automatically; the shell environment also
works. `deploy/.env` is gitignored. Never commit a real value.
Variables the Compose file does not interpolate do not take
effect from `deploy/.env`; set those in
`deploy/local_settings.py`.

Known wart on the live host: `SECRET_KEY` and the JWT signing
key were the example file's placeholder strings. Rotating them
invalidates all sessions. That rotation is a separate decision,
not part of this runbook.

## 3. Fresh-database checklist

Web startup initializes a fresh database automatically
(section 2.3): Mongo placeholder and indexes, Django
migrations, remote-config rows, pgvector schema. This section
records what startup does and the one standing manual step
that remains (section 3.2), before loading books.

### 3.0 Mongo database and Django migrations (automatic)

Mongo does not create the application database by itself, and
the app expects `sefaria` to exist. Web startup handles it:
`deploy/ensure_mongo_indices.py` creates the durable
placeholder collection and builds all defined Mongo indexes,
then `deploy/init.py` applies the Django migrations (auth,
sessions, remote config, and the other ORM-backed apps).
Both steps are idempotent and run on every web start; no
manual step exists. For setups that start Mongo alone, create
the placeholder by hand:

```sh
docker compose -f deploy/docker-compose.otzar.yml exec db \
  mongo --quiet --eval 'db.getSiblingDB("sefaria").createCollection("_init")'
```

Expected ordering symptom: search endpoints return 500 until the
Elasticsearch indexes and aliases exist (section 4). That is the
normal state between first boot and the first reindex, not a
boot failure. The home and reader pages serve before search
does.

### 3.1 Remote-config rows (seeded at startup)

`deploy/init.py` seeds exactly two rows on web start with
get-or-create semantics; existing rows, including
operator-changed values, are never overwritten:

| Key | `raw_value` | Type |
|---|---|---|
| `feature.chatbot.anonymous_enabled` | `0` | bool |
| `feature.chatbot.anonymous_free_answers` | `2` | int |

Bool rows store `raw_value` as the text `0` or `1` only
(`remote_config/models.py` parses exactly those); `false`/`true`
fail validation.

These rows are now belt-and-braces only: the assistant is gated
off in code (D1), so no widget loads with or without them. Keep
the rows anyway; they document intent if the gate ever lifts.

### 3.2 Entity-search standing step

After the first load that adds a book or an author, run
`data/fix_entity_search.py` inside the web container (section 6),
with `REINDEX_ALLOW_SHARED_INDEX=true` in its environment; the
entity reindex refuses to run without it. It pools the author
topics and rebuilds the entity indexes. The topic indexer
refuses to run while the `library` TopicPool is empty. The
category indexer refuses categories holding fewer than 2 books,
so on a one-book library the run can exit nonzero after the
topic and book indexes already succeeded; check the printed
counts before treating that exit as a failure of the whole run.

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
3. Known behavior at this corpus: the text index builds and swaps,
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
Compose interpolates the whole file, including the web service's
required secrets, so run it with the deployment environment
loaded (`set -a; . /path/to/opensefer.env; set +a`) even though
the script only starts the elasticsearch service.

### 4.2 Verification probes

- `POST /api/search-wrapper/es8` `{"query":"Creator","type":"text"}`
  returns 200 with Tomer Devorah hits.
- Same endpoint, a Hebrew word from the text (for example `האדם`),
  returns hits.
- Nonsense control (`zxqwvbnm`) returns 200 with zero hits.
- The reader's "Search in this Text" returns results.

## 5. pgvector schema step and embed pass

### 5.1 Schema (applied at startup)

Web startup applies `semantic_search/sql/schema.sql` to the
vector database with `otzar_local=on`, for the local BGE-M3
embedder's 1024-dimension vectors. The same schema defaults
to 1536 for deployments that use Gemini. The step is
idempotent and fail-open (section 2.3); check the web log for
`[init] pgvector schema applied` after a fresh start. To
apply it by hand, from the checkout root:

```sh
docker compose -f deploy/docker-compose.otzar.yml exec -T pgvector \
  sh -c 'exec psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -v otzar_local=on -f -' \
  < semantic_search/sql/schema.sql
```

### 5.2 Embed pass

Run the batch job from the web image's environment. It is
change-detected and resumable. Re-run it freely.

```sh
docker compose -f deploy/docker-compose.otzar.yml run --rm web \
  python /app/data/embed_library_local.py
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
  -H "Authorization: Bearer $SEMANTIC_SEARCH_API_TOKEN" \
  -d '{"query": "חסד", "result_limit": 3}'
```

The Bearer check is restored in this fork (upstream removed it;
`DIVERGENCE.md` section 1.1). No token or a wrong token gets
401. An unset token fails closed. Also run the embedder sanity
check: `python semantic_search/sanity_check.py
http://embedder:8000` from inside the compose network.

A Hebrew query and an English query should return real results.
A nonsense query should return 200 with zero hits.

## 6. Loading a book

A book is loadable when the pipeline has finished it: its
`book.json` (schema-3, segment-aligned Hebrew) plus the English
text files, and a small metadata file next to it. The metadata
carries what the site record needs that `book.json` does not: the
author (en + he), the book's place in the category tree, the Hebrew
edition's version title and license (required — the load refuses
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
  python /app/data/load-book.py \
    --book /app/otzar-data/<book>/book.json \
    --metadata /app/otzar-data/<book>/<book>.metadata.json \
    --dry-run          # validate + print the plan, write nothing
```

Drop `--dry-run` to publish both editions. Set `OTZAR_IMPORT_USER_ID` to
attribute edits to the import account. The default is the system ID 0.
The poller verifies the result at `http://web:8000` from a one-off Compose web
service. When running inside the serving web container, verification defaults
to `http://127.0.0.1:8000`.

A successful load ends in `LOAD COMPLETE` (verification and embed
step included). Every load ends with step 10: the title is embedded
into the pgvector store. `load-book.py --no-embed` skips the step,
loudly. The title is then invisible to semantic search (and to the
Library Assistant's `semantic_search` tool) until the job is run
for it (section 5.2).

### 6.3 After the load

- Re-run the ES reindex (section 4). `SEARCH_INDEX_ON_SAVE` is
  `False`, so a load never indexes by itself. Until the reindex
  and alias swap complete, search endpoints 500; that ordering
  is expected.
- Restart web and node (or clear the shared cache) after a load.
  The table-of-contents tree is cached, and a freshly loaded book
  does not appear in it until the cache turns over.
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
  nightly sweep backfills). Step 4 (links-pilot alt titles) is
  guarded: the script exists in neither repo, so the step logs
  an explicit SKIP and ingest continues. Alternate titles are
  not re-applied until the script is supplied.
- `data/automation/embed_sweep.py`: nightly embed sweep at 03:30
  America/New_York.
- The systemd units (`otzar-ingest.service` / `.timer`,
  `otzar-embed-sweep.service` / `.timer`) stay operator-side.
  They are not fork files.

## 7. Library Assistant — out of this fork (D1)

No assistant patches, prompts, service, or settings live in this
fork. The widget is gated off in code: `chatbot_access_props`
always returns disabled and mints no token, and the
`chatbot_user_token` context processor never emits a script
URL, so nothing calls a chatbot service for logged-in or
anonymous visitors. The two empty `CHATBOT_*` names in the
operator template exist only because `reader/views.py` imports
them. The layer `assistant/` tree stays in the layer repo.

Live check: rendered pages contain no `lc-chatbot` element, no
chatbot script tag, and no header assistant link; the settings
page assistant toggle row is a known leftover
(`DIVERGENCE.md` section 6).

## 8. DEBUG, gunicorn, and statics

`DEBUG` comes from the environment and defaults to false
(decision D4). Set `DEBUG=true` only for local diagnosis. The
production stack does not use Django's development server at
all: the compose web command runs `collectstatic` and then
gunicorn (`sefaria.wsgi:application`, 2 workers by default,
tunable with `WEB_WORKERS`, 4 threads each, 120s timeout), and
WhiteNoise middleware serves `/static/` from `STATIC_ROOT`
(`/app/static-collected`, an anonymous volume private to web).
This replaced `runserver --insecure` on 2026-12-11
(layer-hack retirement item 7). It is self-contained: a fresh
host following section 2 gets working statics with `DEBUG=false`
and no host web-server configuration; the reverse proxy in
front of `127.0.0.1:8090` needs no `/static/` location.

How statics flow:

1. `collectstatic --noinput --clear` runs on every web start, before
   gunicorn binds the port, copying `static/`, the
   design-system package, and every installed app's `static/`
   (Django admin included) into the volume and
   gzip-compressing text assets
   (`CompressedStaticFilesStorage`, set in the operator
   template). There is no manifest hashing and no CSS URL
   rewriting: template URLs already carry a content hash
   (`?v=...`), webpack bundles carry a hash in the filename,
   and CSS references absolute `/static/` paths.
2. For CSS or image changes, run
   `docker compose -f deploy/docker-compose.otzar.yml restart web`.
   For JS changes, rebuild the node image and recreate node
   and web (section 2.4); startup fails closed if the bundles
   or webpack stats are missing, rather than serving pages
   that reference absent assets. A clean collection removes
   stale compressed variants and deleted assets before Gunicorn
   starts. Expect a brief interruption on a single web instance.
3. Caching: files whose names carry a content hash (the
   webpack bundles) are served `immutable` with a ten-year
   max-age; everything else gets a one-hour max-age and
   revalidates by ETag. The `?v=...` template URLs are
   content-versioned in the query string, so a changed file
   gets a new URL immediately.
4. `ALLOWED_HOSTS` covers localhost and the public hostname, so
   Django accepts our hosts with DEBUG off. Keep the web port
   bound to localhost behind the reverse proxy.
5. Template caching is on with DEBUG off. Template edits need a
   restart to show.
6. Monitor `docker compose -f deploy/docker-compose.otzar.yml logs web`
   for errors. This deployment logs to the console only. Setting
   `ADMINS` alone does not enable error mail. Gunicorn uses
   `ScrubbingLogger` and structlog uses `decompose_request_info`
   to redact API keys in request URLs.

### Rollback

For a server-only rollback, keep the current operator settings and
remove just the WhiteNoise middleware, storage and caching block.
Replace the web command in `deploy/docker-compose.otzar.yml` with
`["python", "manage.py", "runserver", "--insecure", "0.0.0.0:8000"]`
and run `docker compose -f deploy/docker-compose.otzar.yml up -d --no-deps --force-recreate web`.
Keep the localhost port binding. Use this development server only
temporarily.

Restore the old operator file only with its matching code revision.
It imports the deleted theme middleware. For a full rollback, restore
the matching checkout and settings together, rebuild the images,
and recreate node and web as in section 2.4.

### Calendar modules

Learning-schedule calendar items come from the registry in
`sefaria/utils/calendars.py` (`CALENDAR_MODULES`). A module named in
`DISABLED_CALENDAR_ITEMS` in `sites/otzar/site_settings.py` is not
called at all — no schedule query, no log noise. OpenSefer disables
the modules whose works it does not host or whose schedule data it
does not have (Daf Yomi, Daily Mishnah/Rambam, Daf a Week, Halakhah
Yomit, Arukh HaShulchan, Tikkunei Zohar, Chok LeYisrael, Tanya,
Yerushalmi), keeping Parashat Hashavua, 929 and Tanakh Yomi. When a
work and its schedule data land, re-enable its module by removing
its name from that setting; no code change is needed.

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
- Reader (including the side-by-side bilingual default at
  desktop and mobile widths, and single-language texts),
  search (including semantic search with the Bearer token),
  assistant absence, edition-PDF links, static pages, against
  the Phase 0 census.
- Headless-browser probes (home, reader, `/texts`, `/calendars`,
  static pages, local and public). Zero page errors.
- Bundle grep for the override markers (`otzar-*-override-*`
  strings in the native Phase 5 files).
- The full embed pass and the `/api/knn-search` probes.
- A dry-run `load-book.py` on a staged book.
- The `fix_entity_search.py` first live run.
- The `otzar_ingest.py` step 4 SKIP log line on a real ingest.
