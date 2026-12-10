# Divergence list — OpenSefer fork of Sefaria

This file records every way this fork departs from upstream Sefaria.
It replaces the layer repo's `PIN` and `OVERRIDES.md` bookkeeping.
Read it before you merge an upstream update. An unrecorded
divergence is a bug (see `FORK.md`).

- **Fork base:** upstream `Sefaria/Sefaria-Project` at `05822a4`
  (2026-12-07).
- **Layer pin:** `OpenSefer/sefaria` at `a217954` (2026-11-11).
  The layer repo is the source of truth for the Otzar work. It stays
  read-only while the fork is built.
- **Written:** 2026-12-09, Phase 11 of
  [PNSFR-9](https://wikiteq.atlassian.net/browse/PNSFR-9).
  Verified against `git diff 05822a4..HEAD` (90 files), not copied
  from the plan outline.
- **Status:** Phases 1, 3, 4, 6, 7, 9, 10 are in the fork. Phases 2,
  5, 8 are pending. They need decisions D4, D2, D1 (section 5).
  Nothing in section 5 is done. Do not claim it is.

## 1. Upstream files the fork modifies directly

Each entry names the file, the change, the reason, and the phase
that made it. "Upstream version" is the fork base `05822a4`
throughout, unless the entry says otherwise.

### 1.1 Code

| File | Change | Reason | Phase |
|---|---|---|---|
| `api/views.py` | `KnnSearch.post` accepts the request when a Gemini key exists OR the local embedder backend is selected. | The local embedder needs no Gemini key. `GEMINI_API_KEY` stays empty by design. | 6, commit `626728019` |
| `api/views.py` | `KnnSearch.post` requires `Authorization: Bearer <SEMANTIC_SEARCH_API_TOKEN>`, compared in constant time, and fails closed when the setting is unset or empty. `reader/tests/test_knn_search_authorization.py` tests the restored check. | Upstream removed the check and delegates to its auth service. This deployment has no such service, so the endpoint must not stay open. Decision on PNSFR-9, 2026-12-10. | 6 follow-up |
| `semantic_search/embedder.py` | Adds `LocalEmbedder`, `semantic_embedder_backend()`, `_local_embedder_url()`, and backend dispatch in `embed_query` / `embed_documents`. The Gemini path is untouched. `_DIM` stays 1536 for Gemini; the local path uses `_LOCAL_DIM` 1024 and rejects any other dimension. | Semantic search runs against the self-hosted embedder service (`deploy/embedder`, BAAI/bge-m3). One model serves the query path and the batch job. | 6, commit `626728019` |
| `semantic_search/search.py` | `get_query_embedding` returns the local embedding when the backend is `local`, before it checks for a Gemini key. | The local backend needs no key. | 6, commit `626728019` |
| `semantic_search/models.py` | Both `VectorField` dimensions change 1536 to 1024 (`SemanticTextChunk`, `Vector`). | bge-m3 emits 1024-dim vectors. | 6, commit `626728019` |
| `semantic_search/sql/schema.sql` | `vector(1536)` becomes `vector(1024)`. The `chunking_schemes` and `embedding_models` lookup descriptions now name the Otzar section chunker and bge-m3. | Same reason. The lookup rows must describe what actually runs. | 6, commit `626728019` |
| `static/js/sefaria/sefaria.js` | `getDescriptions` guards the index lookup: `d[(Sefaria.index(keyName) || {}).collectiveTitle]`. One line, at line 2248. | A missing index threw on the first render of a connections panel. A missing index now falls through to the other fallbacks. No behaviour change when the data resolves. | 6, commit `3648bbec6` |

### 1.2 Brand surfaces (replaced in place)

The layer could never reach these paths. The fork replaces the
upstream files with OpenSefer artwork. The masters live in
`theme/logos/source/`. Regenerate derived files with
`data/build-logos.py`. Never hand-edit a derived file.

| Files | Change | Phase |
|---|---|---|
| `static/img/library-logo-english.svg`, `static/img/library-logo-hebrew.svg` | Replaced with the OpenSefer lockup. The Hebrew file serves the same Latin lockup: no Hebrew wordmark art exists (known gap, section 6). | 4, commit `4679fb008` |
| `static/img/logo.svg`, `static/img/logo-hebrew.png` | Replaced with the OpenSefer lockup (account dropdown). Same Latin-lockup gap for Hebrew. | 4 |
| `static/icons/library/favicon.ico`, `favicon.png`, `favicon.svg`, `apple-touch-icon.png`, `library-192.png`, `library-512.png`, `library-maskable.png` | Replaced with OpenSefer art. | 4 |
| `static/img/library-logo-english.png`, `library-logo-english-white.png`, `library-logo-hebrew.png`, `library-logo-hebrew-white.png` | Replaced with OpenSefer art in the transparent treatment `LOGOS.md` specifies. New coverage: the layer could not reach these. `build-logos.py` does not emit them; they were derived from the same masters with the same functions. | 4 |

Verified 2026-12-09: the 11 files that exist in the layer
(`sites/otzar/static/` copies) are byte-identical to the layer
files (SHA-256). The 4 social images have no layer copy to compare
against; they come from the same masters. The 2 tablet-header
files (`static/otzar/logos/otzar-mark.png`,
`static/otzar/logos/otzar-lockup.png`) are byte-identical to the
layer files. The manifest view and route are unchanged: name
`OpenSefer`, theme and background `#0C223A`.

### 1.3 Fork-owned documentation

| File | Change | Reason |
|---|---|---|
| `README.mkd` | Rebranded for OpenSefer. | PNSFR-17, commit `153e95f34` |
| `AGENTS.md` | Reframed for the fork. Points at `FORK.md`. | PNSFR-17 |
| `FORK.md` (new) | Fork relationship, working rules, doc map. | PNSFR-17 |
| `.github/CODEOWNERS` | Upstream spec editors replaced with this project's owner. | PNSFR-17 |
| `.github/FUNDING.yml` | Deleted. | PNSFR-17: upstream's donation links do not apply. |
| `docs/agent_docs/.stamp` | Header line rebranded for OpenSefer. The stamp commit itself is unchanged. | PNSFR-17 |

## 2. New files (not divergences, listed for completeness)

| Area | Files | Phase |
|---|---|---|
| Site package | `sites/otzar/` (32 files: `__init__.py`, `site_settings.py`, `categories.py`, `titles.py`, `middleware.py`, `urls.py`, `views.py`, `pdfs.py`, `locale/en` and `locale/he` `django.po` + `django.mo`, `static/`, `templates/`) | 1, commit `30f806d10` |
| Theme | `static/otzar/otzar.css`, `static/otzar/load-otzar-css.js`, `static/otzar/pdf-link.js`, `static/otzar/fonts.md`, `static/otzar/logos/otzar-mark.png`, `static/otzar/logos/otzar-lockup.png` | 3, commit `dab525a46` |
| Logo masters | `theme/logos/source/logo.png`, `theme/logos/source/logo-icon.png` | 4 |
| Semantic search | `deploy/embedder/` (`Dockerfile`, `app.py`, `requirements.txt`) | 7, commit `d33949c67` |
| Data tooling | `data/load-book.py`, `data/embed_library_local.py`, `data/generate-schedule.py`, `data/build-logos.py`, `data/build-ranges.mjs`, `data/tomer-devorah.metadata.json`, `data/fix_entity_search.py`, `data/README.md`, `data/automation/` (`stage_book.py`, `markup_to_html.py`, `otzar_ingest.py`, `embed_sweep.py`, `site_census.py`, `otzar_common.py`, `README.md`) | 9, commits `479850f66`, `78c05be4c` |
| Components spec | `docs/arch_docs/otzar-components.md` | 10, commit `37bae54ad` |
| This list and the runbook | `DIVERGENCE.md`, `RUNBOOK.md` | 11 |

Notes on the new files:

- `sites/otzar/middleware.py` differs from the layer copy. The
  root-path claim is removed. The fork serves the home page through
  the URLconf once Phase 5 moves the root route (section 5). The
  comment header in `middleware.py` already speaks of the native
  route as done. That is wrong today: the move is Phase 5 work and
  is still pending. See the flag in section 6.
- `sites/otzar/urls.py` and `sites/otzar/views.py` differ from the
  layer copies only in path references (`theme/` became
  `static/otzar/`) and in the `urls.py` comment that records the
  pending Phase 5 root-route move.
- `static/otzar/otzar.css` differs from the layer `theme/otzar.css`
  only in the same path references (3 lines).
- `static/otzar/load-otzar-css.js`, `static/otzar/pdf-link.js`, and
  `static/otzar/fonts.md` are byte-identical to the layer files.
- The `.mo` catalogs are byte-identical to the layer files. They
  were regenerated from the `.po` files with `compilemessages`.
  Never hand-edit a `.mo` file.
- `data/README.md` differs from the layer copy only in the stale
  path fix: `markup-to-html.py` is cited at its real path,
  `data/automation/markup_to_html.py`.
- `data/build-ranges.mjs` arrived with the Phase 9 data tooling.
  It produces `overrides/parashah-ranges.json`, which Phase 5
  consumes. The ranges file itself is still pending (section 5).
- `data/fix_entity_search.py` is a rewrite from the `data/README.md`
  spec (section 6). No copy of the original exists in either repo.
- Brand art exists twice in the fork: the upstream paths in
  section 1.2 and the package copies under `sites/otzar/static/`.
  The package copies are the layer originals. The upstream paths
  are the ones the site serves. Keep both sets in step.
- `docs/assets/opensefer-lockup.png` and
  `docs/assets/opensefer-mark.png` are PNSFR-17 README art, not
  layer files.

## 3. Upstream files the fork does NOT modify

- `node/webpack.config.js` — the stock config builds the bundles.
  The webpack-alias lane is gone (section 5).
- `templates/base.html` — the theme arrives through the middleware,
  not through a template edit.
- `sites/sefaria`, `sites/generic`, `sites/s4d` — untouched.
- `sefaria/settings.py` — the operator file carries the delta
  (Phase 2, pending).
- `sefaria/image_generator.py` — only its input files change
  (section 1.2).
- `reader/views.py` — the `biLayout` default change is pending
  (decision D2, section 5).
- `sefaria/urls_library.py` — the root-route move is pending
  (Phase 5, section 5).
- `semantic_search/tests/semantic_search_test.py` — untouched, but
  its mocks still use 1536-dim vectors (section 6).

## 4. What the fork base already changed (drift, not our work)

Upstream moved between the layer pin `a217954` and the fork base
`05822a4`. The fork inherits these changes. They are not Otzar
divergences, but the Otzar work depends on them.

- `api/views.py`: upstream removed the Bearer-token auth check from
  `KnnSearch.post` between the pin and the base. The endpoint now
  takes no `Authorization` header. The layer
  `semantic-search/README.md` still says auth is upstream's Bearer
  token. That statement is stale at the fork base. Any caller that
  sends the token gets the same answer as one that does not. The
  fork restores the check as a recorded divergence (section 1.1),
  per the PNSFR-9 decision of 2026-12-10.
- `static/js/sefaria/sefaria.js`: the guarded line sits at line
  2248 at the fork base, not 2240 as at the pin.

## 5. Pending work (never claim it done)

### Phase 2 — Operator settings and compose (decision D4)

- `deploy/local_settings.py` does not exist yet. Build it from
  `sefaria/local_settings_example.py` plus the six blocks in the
  layer `deploy/local-settings-additions.py`. Secrets come from
  environment files only. Never commit a real value.
- `deploy/docker-compose.otzar.yml` does not exist yet. Fold the
  layer file into the fork. Keep the service set: web, node, db,
  cache, elasticsearch, pgvector, embedder. Fix the embedder build
  path to the fork path (`deploy/embedder`).
- The ES plugin provisioning (`deploy/es-plugins/`,
  `deploy/es-plugins-manifest.json`,
  `deploy/install-es-plugins.sh`, `deploy/es-plugin-src/`) moves
  with the compose file.
- The remote-config rows, the `CHATBOT_*` settings, and the
  `DEBUG` off-switch are recorded in `RUNBOOK.md`. The operator
  file itself is still pending.
- Decision D4: confirm the committed operator template before
  Phase 2 starts.

### Phase 5 — React overrides as native edits (decision D2)

- `static/js/NavSidebar.jsx`: filter SupportSefaria and SponsorADay
  out of the sidebar modules. Keep the composed Learning Schedules
  module. Uses `overrides/parashah-ranges.json` (computed by
  `data/build-ranges.mjs` / `data/generate-schedule.py`).
- `static/js/Misc.jsx`: `DonateLink` renders nothing (user ruling,
  2026-11-11).
- `static/js/common/DropdownMenu.jsx`: add the System, Light, Dark
  display-mode control under the language toggle. LocalStorage key
  `otzar-color-mode`.
- `static/js/sefaria/strings.js`: re-point `header.about_sefaria`
  at upstream `common.about`. Add the `otzar.display_mode` keys.
- `sefaria/urls_library.py`: move `path("", reader_views.home)` to
  after the shared_patterns include, so the package `path("")`
  matches first. Until this lands, `/` redirects to `/texts` and
  the package home page is not served at `/`.
- Delete the webpack-alias lane: `overrides/webpack.config.otzar.js`
  and the otzar-overrides copy step. Build with the stock config.
- Decision D2: set `biLayout` to side-by-side by default in
  `reader/views.py` `initialSettings`. The Proof Sheet design
  assumes facing columns. The reader menu still lets a visitor
  switch back.

### Phase 8 — Library Assistant, Django side only (decision D1)

- The fork carries only the Django side: the `CHATBOT_*` settings
  in the operator file, the chatbot bundle URL wiring, and the
  remote-config rows. Those settings are pending with Phase 2.
- The ai-chatbot service itself is a separate repo. Its seven
  patches, four prompt files, compose file, and deploy script do
  NOT move into this fork. They stay a patch-and-deploy assembly
  against `Sefaria/ai-chatbot` at the pin in
  `assistant/upstream.pin`.
- Decision D1: where that assembly lives after the layer retires
  (keep the layer repo as the assistant home, move it to a small
  new repo, or keep it in the fork under a clearly marked
  directory). Recommendation in the plan: keep the layer repo as
  the assistant home for now.

## 6. Known gaps and flags

These are open. They are not silent defaults.

1. `static/otzar/otzar.css` holds 163 `!important` occurrences,
   not just the two named exceptions (nav `.textLinks` hide,
   `.linkCount` hide). The plan said to keep only the two named
   exceptions. The file as moved carries 163. Treat any new
   `!important` as a named exception with a comment. Do not add
   more without naming it.
2. No Hebrew wordmark lockup exists. Hebrew UI serves the Latin
   `OPENSEFER` lockup everywhere. That is a gap, not a design
   choice.
3. `data/fix_entity_search.py` is a rewrite from the README spec.
   No copy of the original was recoverable. It was not run against
   a live instance. The first live run must check the counts it
   prints before the result is trusted.
4. `data/automation/otzar_ingest.py` step 4 calls
   `/app/otzar-data/links-pilot/apply_alt_titles.py`. That script
   exists in neither repo. The ingest step fails until the script
   exists or the step is removed.
5. `semantic_search/tests/semantic_search_test.py` still uses
   1536-dim mock vectors. The test file is upstream's and is
   untouched. The mocks feed mocked embedders, so the dimension
   does not matter on the mocked path. Any test that passes a real
   1536-dim vector to a `VectorField` now fails against the
   1024-dim schema.
6. `LocalEmbedder` docstring says it implements the same surface
   as `GeminiEmbedder`. That is true for `embed_text` and
   `embed_texts` only. It does not copy the retry and backoff
   behaviour. A local embedder failure raises at once. The
   docstring overstates parity.
7. Upstream removed the Bearer-token auth check from
   `KnnSearch.post` (section 4). The fork restores it (section 1.1).
   The live pass must confirm the staging settings set
   `SEMANTIC_SEARCH_API_TOKEN`, or every request gets a 401 by
   design.
8. `sites/otzar/middleware.py` says the fork routes `/` natively.
   That is not true yet. The root-route move is Phase 5 work
   (section 5). Until it lands, `/` redirects to `/texts`. The
   comment needs a fix in the Phase 5 change.
9. `semantic-search/sanity_check.py` from the layer has no fork
   copy. The Phase 6 plan cites a semantic-search sanity check.
   The script that runs it is not in the fork. Carry it in with
   Phase 6 follow-up or write the check from the layer README.
10. Two removals already in `otzar.css` stay removed: the blank
    margin-column block and the facing-columns float block (both
    removed 2026-11-11). Do not restore either silently. Facing
    columns are governed by the reader `biLayout` setting (decision
    D2, section 5).
11. `deploy/embedder` has no health or readiness gate in the
    compose file yet, because the compose file itself is Phase 2
    work. The service exposes `GET /health` and reports its
    dimension at runtime.

## 7. Layer-file accounting

Every file in the layer repo tree (`OpenSefer/sefaria`, 112 files
in this checkout) is accounted for exactly once below. Status
words: **Reimplemented** (the work is in the fork), **Spec/doc**
(carried as documentation, no code), **Dropped** (explicitly not
carried, with a reason), **Pending** (a later phase carries it),
**Historical** (stays in the layer repo as the record).

| Layer file | Status | Fork location or reason |
|---|---|---|
| `README.md` | Historical | Layer record. The fork has its own `README.mkd`. |
| `SETTINGS.md` | Historical | Live rules folded into `RUNBOOK.md` and this file. |
| `OVERRIDES.md` | Historical | Superseded by this file. |
| `LOGOS.md` | Historical | Live rules folded into section 1.2 and `RUNBOOK.md`. |
| `LAYOUT-FEASIBILITY.md` | Historical | Decision D2 lives in section 5. |
| `LIVE-VERIFICATION.md` | Historical | Live probes stay the acceptance reference for Phase 11. Not re-run here: no live instance exists in this VM. |
| `PIN` | Historical | Superseded by the fork-base and layer-pin lines at the top of this file. |
| `preview.html` | Historical | Layer preview page. No fork use. |
| `arranger/arranger.js` | Dropped | Shelved. Lanes 4 and 6 superseded it. Its three hide entries are disabled. Its only enabled entry is the mode-toggle hook, which the middleware and the DropdownMenu override already cover. Do not install it. |
| `assistant/ARCHITECTURE.md` | Pending (Phase 8, D1) | Assistant home decision. |
| `assistant/deploy-assistant.sh` | Pending (Phase 8, D1) | Same. |
| `assistant/docker-compose.otzar.yml` | Pending (Phase 8, D1) | Same. |
| `assistant/env.template` | Pending (Phase 8, D1) | Same. |
| `assistant/patches/README.md` | Pending (Phase 8, D1) | Same. |
| `assistant/patches/0001-local-prompt-source.patch` | Pending (Phase 8, D1) | Same. |
| `assistant/patches/0002-restrict-builtin-tools.patch` | Pending (Phase 8, D1) | Same. |
| `assistant/patches/0003-guardrail-fence-and-control-chars.patch` | Pending (Phase 8, D1) | Same. |
| `assistant/patches/0004-validator-own-host-gate.patch` | Pending (Phase 8, D1) | Same. |
| `assistant/patches/0005-widget-colour-tokenisation.patch` | Pending (Phase 8, D1) | Same. |
| `assistant/patches/0006-docked-mode-geometry-tokens.patch` | Pending (Phase 8, D1) | Same. |
| `assistant/patches/0007-front-door-campaign.patch` | Pending (Phase 8, D1) | Same. |
| `assistant/prompts/core.md` | Pending (Phase 8, D1) | Same. |
| `assistant/prompts/guardrail.md` | Pending (Phase 8, D1) | Same. |
| `assistant/prompts/response_format.md` | Pending (Phase 8, D1) | Same. |
| `assistant/prompts/router.md` | Pending (Phase 8, D1) | Same. |
| `assistant/upstream.pin` | Pending (Phase 8, D1) | Same. |
| `components/README.md` | Spec/doc | `docs/arch_docs/otzar-components.md` (Phase 10). Spec with stub service contracts. No backend exists. |
| `data/README.md` | Reimplemented | `data/README.md` (Phase 9). Stale path fixed. |
| `data/automation/README.md` | Reimplemented | `data/automation/README.md` (Phase 9). |
| `data/automation/embed_sweep.py` | Reimplemented | `data/automation/embed_sweep.py` (Phase 9). |
| `data/automation/markup_to_html.py` | Reimplemented | `data/automation/markup_to_html.py` (Phase 9). |
| `data/automation/otzar_common.py` | Reimplemented | `data/automation/otzar_common.py` (Phase 9). |
| `data/automation/otzar_ingest.py` | Reimplemented | `data/automation/otzar_ingest.py` (Phase 9). Step 4 calls a script that exists in neither repo (section 6, flag 4). |
| `data/automation/site_census.py` | Reimplemented | `data/automation/site_census.py` (Phase 9). |
| `data/automation/stage_book.py` | Reimplemented | `data/automation/stage_book.py` (Phase 9). |
| `data/build-logos.py` | Reimplemented | `data/build-logos.py` (Phase 9). |
| `data/build-ranges.mjs` | Reimplemented | `data/build-ranges.mjs` (Phase 9). Its output feeds Phase 5. |
| `data/embed_library_local.py` | Reimplemented | `data/embed_library_local.py` (Phase 9). |
| `data/generate-schedule.py` | Reimplemented | `data/generate-schedule.py` (Phase 9). |
| `data/load-book.py` | Reimplemented | `data/load-book.py` (Phase 9). |
| `data/tomer-devorah.metadata.json` | Reimplemented | `data/tomer-devorah.metadata.json` (Phase 9). |
| `deploy/apache-otzar.rabbihecht.com.conf` | Dropped | Deployment-specific. The Apache vhost and the TLS certificates stay host-side. They do not move into the fork. |
| `deploy/deploy-layer.sh` | Dropped | Retired in Phase 12. The fork needs no deploy-time patch application. Do not carry the machinery forward. |
| `deploy/docker-compose.otzar.yml` | Pending (Phase 2, D4) | Fork compose file. |
| `deploy/embedder/Dockerfile` | Reimplemented | `deploy/embedder/Dockerfile` (Phase 7). |
| `deploy/embedder/app.py` | Reimplemented | `deploy/embedder/app.py` (Phase 7). |
| `deploy/embedder/requirements.txt` | Reimplemented | `deploy/embedder/requirements.txt` (Phase 7). |
| `deploy/es-plugin-src/sefaria-naive-lemmatizer-less-prefixes/named_components.json` | Pending (Phase 2, D4) | ES plugin provisioning moves with the compose file. |
| `deploy/es-plugin-src/sefaria-naive-lemmatizer-less-prefixes/sefaria-naive-lemmatizer-less-prefixes-v1.1.6.jar` | Pending (Phase 2, D4) | Same. |
| `deploy/es-plugin-src/sefaria-naive-lemmatizer-less-prefixes/stable-plugin-descriptor.properties` | Pending (Phase 2, D4) | Same. |
| `deploy/es-plugin-src/sefaria-naive-lemmatizer/named_components.json` | Pending (Phase 2, D4) | Same. |
| `deploy/es-plugin-src/sefaria-naive-lemmatizer/sefaria-naive-lemmatizer-v1.1.6.jar` | Pending (Phase 2, D4) | Same. |
| `deploy/es-plugin-src/sefaria-naive-lemmatizer/stable-plugin-descriptor.properties` | Pending (Phase 2, D4) | Same. |
| `deploy/es-plugins-manifest.json` | Pending (Phase 2, D4) | Same. |
| `deploy/es-plugins/sefaria-naive-lemmatizer-less-prefixes-v1.1.6.zip` | Pending (Phase 2, D4) | Same. |
| `deploy/es-plugins/sefaria-naive-lemmatizer-v1.1.6.zip` | Pending (Phase 2, D4) | Same. |
| `deploy/install-es-plugins.sh` | Pending (Phase 2, D4) | Same. |
| `deploy/local-settings-additions.py` | Pending (Phase 2, D4) | Source for the `deploy/local_settings.py` template. |
| `deploy/patches/0001-client-getdescriptions-guard.patch` | Reimplemented | Applied as a commit in `static/js/sefaria/sefaria.js` (Phase 6). The patch file itself retires in Phase 12. |
| `deploy/patches/README.md` | Historical | Patch record. The patch is a commit now. |
| `deploy/systemd/otzar-embed-sweep.service` | Dropped | Operator-side. The systemd timers stay host-side. The fork carries the scripts. The host carries the timers. |
| `deploy/systemd/otzar-embed-sweep.timer` | Dropped | Same. |
| `deploy/systemd/otzar-ingest.service` | Dropped | Same. |
| `deploy/systemd/otzar-ingest.timer` | Dropped | Same. |
| `overrides/DropdownMenu.jsx` | Pending (Phase 5, D2) | Native edit to `static/js/common/DropdownMenu.jsx`. |
| `overrides/Misc.jsx` | Pending (Phase 5, D2) | Native edit to `static/js/Misc.jsx`. |
| `overrides/NavSidebar.jsx` | Pending (Phase 5, D2) | Native edit to `static/js/NavSidebar.jsx`. |
| `overrides/parashah-ranges.json` | Pending (Phase 5, D2) | Computed data. Produced by `data/build-ranges.mjs` / `data/generate-schedule.py`. |
| `overrides/strings.js` | Pending (Phase 5, D2) | Native edit to `static/js/sefaria/strings.js`. |
| `overrides/webpack.config.otzar.js` | Dropped | The webpack-alias lane is deleted in Phase 5. The stock config builds the bundles. |
| `semantic-search/0001-local-embedder.patch` | Reimplemented | Applied as commits (Phase 6). The patch file retires in Phase 12. |
| `semantic-search/README.md` | Historical | Design record. The live rules are in `RUNBOOK.md` and section 1.1. One claim in it is stale (Bearer auth, section 4). |
| `semantic-search/patches/0001-local-embedder.patch` | Reimplemented | Same patch as the top-level copy. Applied as commits (Phase 6). |
| `semantic-search/sanity_check.py` | Pending | No fork copy yet (section 6, flag 9). Carry it in or write the check from the layer README. |
| `sites/otzar/__init__.py` | Reimplemented | `sites/otzar/__init__.py` (Phase 1). |
| `sites/otzar/categories.py` | Reimplemented | `sites/otzar/categories.py` (Phase 1). Kabbalah and Mussar only. |
| `sites/otzar/locale/en/LC_MESSAGES/django.mo` | Reimplemented | Regenerated from the `.po` file. Byte-identical to the layer file. |
| `sites/otzar/locale/en/LC_MESSAGES/django.po` | Reimplemented | `sites/otzar/locale/en/LC_MESSAGES/django.po` (Phase 1). |
| `sites/otzar/locale/he/LC_MESSAGES/django.mo` | Reimplemented | Regenerated from the `.po` file. Byte-identical to the layer file. |
| `sites/otzar/locale/he/LC_MESSAGES/django.po` | Reimplemented | `sites/otzar/locale/he/LC_MESSAGES/django.po` (Phase 1). |
| `sites/otzar/middleware.py` | Reimplemented | `sites/otzar/middleware.py` (Phase 1). Root-path claim removed. See the flag in section 6. |
| `sites/otzar/pdfs.py` | Reimplemented | `sites/otzar/pdfs.py` (Phase 1). |
| `sites/otzar/site_settings.py` | Reimplemented | `sites/otzar/site_settings.py` (Phase 1). Key set matches `sites/s4d` at the fork base. |
| `sites/otzar/static/icons/library/apple-touch-icon.png` | Reimplemented | `sites/otzar/static/icons/library/apple-touch-icon.png` (Phase 1). |
| `sites/otzar/static/icons/library/favicon.ico` | Reimplemented | `sites/otzar/static/icons/library/favicon.ico` (Phase 1). |
| `sites/otzar/static/icons/library/favicon.png` | Reimplemented | `sites/otzar/static/icons/library/favicon.png` (Phase 1). |
| `sites/otzar/static/icons/library/favicon.svg` | Reimplemented | `sites/otzar/static/icons/library/favicon.svg` (Phase 1). |
| `sites/otzar/static/icons/library/library-192.png` | Reimplemented | `sites/otzar/static/icons/library/library-192.png` (Phase 1). |
| `sites/otzar/static/icons/library/library-512.png` | Reimplemented | `sites/otzar/static/icons/library/library-512.png` (Phase 1). |
| `sites/otzar/static/icons/library/library-maskable.png` | Reimplemented | `sites/otzar/static/icons/library/library-maskable.png` (Phase 1). |
| `sites/otzar/static/img/library-logo-english.svg` | Reimplemented | `sites/otzar/static/img/library-logo-english.svg` (Phase 1). |
| `sites/otzar/static/img/library-logo-hebrew.svg` | Reimplemented | `sites/otzar/static/img/library-logo-hebrew.svg` (Phase 1). |
| `sites/otzar/static/img/logo-hebrew.png` | Reimplemented | `sites/otzar/static/img/logo-hebrew.png` (Phase 1). |
| `sites/otzar/static/img/logo.svg` | Reimplemented | `sites/otzar/static/img/logo.svg` (Phase 1). |
| `sites/otzar/static/otzar/logos/otzar-lockup.png` | Reimplemented | `sites/otzar/static/otzar/logos/otzar-lockup.png` (Phase 1). |
| `sites/otzar/static/otzar/logos/otzar-mark.png` | Reimplemented | `sites/otzar/static/otzar/logos/otzar-mark.png` (Phase 1). |
| `sites/otzar/templates/home/en.html` | Reimplemented | `sites/otzar/templates/home/en.html` (Phase 1). |
| `sites/otzar/templates/home/he.html` | Reimplemented | `sites/otzar/templates/home/he.html` (Phase 1). |
| `sites/otzar/templates/static/en/about.html` | Reimplemented | `sites/otzar/templates/static/en/about.html` (Phase 1). |
| `sites/otzar/templates/static/he/about.html` | Reimplemented | `sites/otzar/templates/static/he/about.html` (Phase 1). |
| `sites/otzar/templates/static/privacy-policy.html` | Reimplemented | `sites/otzar/templates/static/privacy-policy.html` (Phase 1). |
| `sites/otzar/templates/static/terms.html` | Reimplemented | `sites/otzar/templates/static/terms.html` (Phase 1). |
| `sites/otzar/templates/static/updates.html` | Reimplemented | `sites/otzar/templates/static/updates.html` (Phase 1). |
| `sites/otzar/titles.py` | Reimplemented | `sites/otzar/titles.py` (Phase 1). Wrapper around `reader.views.get_page_title`. |
| `sites/otzar/urls.py` | Reimplemented | `sites/otzar/urls.py` (Phase 1). Path references updated. |
| `sites/otzar/views.py` | Reimplemented | `sites/otzar/views.py` (Phase 1). Path reference updated. |
| `theme/fonts.md` | Reimplemented | `static/otzar/fonts.md` (Phase 3). |
| `theme/load-otzar-css.js` | Reimplemented | `static/otzar/load-otzar-css.js` (Phase 3). Byte-identical. |
| `theme/logos/source/logo-icon.png` | Reimplemented | `theme/logos/source/logo-icon.png` (Phase 4). |
| `theme/logos/source/logo.png` | Reimplemented | `theme/logos/source/logo.png` (Phase 4). |
| `theme/otzar.css` | Reimplemented | `static/otzar/otzar.css` (Phase 3). 3 path-reference lines differ. |
| `theme/pdf-link.js` | Reimplemented | `static/otzar/pdf-link.js` (Phase 3). Byte-identical. |

Nothing is silently left behind. Count: 112 layer files, 112 rows
above.

## 8. Phase 11 verification record (2026-12-09, this VM)

Static checks only. No live instance exists in this VM, so no boot,
no `collectstatic`, and no headless-browser check ran. Those stay
unverified. Do not treat this section as acceptance.

Passed:

- `py_compile` on every moved Python file (21 files:
  `sites/otzar` 8, `data` 5, `data/automation` 6,
  `deploy/embedder/app.py`, `semantic_search/embedder.py`,
  `semantic_search/search.py`, `semantic_search/models.py`,
  `api/views.py`). All compile.
- `node --check` on every moved JS file
  (`static/otzar/load-otzar-css.js`, `static/otzar/pdf-link.js`,
  `data/build-ranges.mjs`) and on the patched
  `static/js/sefaria/sefaria.js`. All pass.
- `.mo` catalogs byte-identical to the layer files (SHA-256, both
  locales).
- Brand paths byte-identical to the layer files (SHA-256): the 11
  files with a layer copy, plus the 2 tablet-header files. The 4
  social images have no layer copy; they come from the same
  masters.
- No upstream Sefaria art remains at the 17 brand paths in section
  1.2. The files at those paths are the OpenSefer files from Phase
  4.
- Theme classes `.otzar-sheet`, `.otzar-cols`, `.otzar-segnum`,
  `.otzar-he`, `.otzar-en`, `.otzar-margin` all exist in
  `static/otzar/otzar.css`.
- 1024-dim consistency: `deploy/embedder/app.py` reports its model
  dimension at runtime from the loaded model (bge-m3, 1024);
  `semantic_search/models.py` uses `VectorField(dimensions=1024)`
  in both models; `semantic_search/sql/schema.sql` uses
  `vector(1024)`; `data/embed_library_local.py` embeds through
  `LocalEmbedder`, which rejects any vector that is not 1024-dim.
- Full-accounting diff: `git diff 05822a4..HEAD --name-only`
  lists 90 files: 25 modified, 64 added, 1 deleted. They reconcile
  exactly against this file: section 1 covers the 25 modified
  upstream files plus the new `FORK.md`; section 2 covers the
  other 63 new files.

Not verified (needs a live instance):

- Boot with `SITE_PACKAGE = "sites.otzar"`. Home page, `/about`,
  `/terms`, `/privacy-policy`, `/updates`, `/site.webmanifest`,
  `/pdfs/index.json`, page titles.
- Reader, search (including semantic search), Library Assistant,
  edition-PDF links, static pages, against the Phase 0 census.
- Headless-browser probes from `LIVE-VERIFICATION.md` (home,
  reader, `/texts`, `/calendars`, static pages, local and public).
  Zero page errors.
- Bundle grep for the override markers (Phase 5 work is pending,
  so there are no markers to grep yet).
- The full embed pass and a Hebrew and an English
  `/api/knn-search` probe with real results.
- A dry-run `load-book.py` on a staged book.
- The `fix_entity_search.py` first live run (section 6, flag 3).
- The `otzar_ingest.py` step 4 script (section 6, flag 4).
