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
- **Status:** Phases 1-7, 9, 10, 11 are in the fork. Decisions
  D1, D2, D4 were made 2026-12-10 (section 5): the assistant is
  out (D1), bilingual side-by-side is the default (D2), and the
  operator settings ship as `deploy/local_settings.example.py`,
  a template only (D4). Phase 8 (assistant) is dropped, not
  pending. Phase 12 (retire the layer) waits on a live pass.
  Pin-to-base drift is audited in `DRIFT-AUDIT.md`.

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
| `reader/views.py` | `get_page_title` builds library suffixes from `SITE_SETTINGS["LIBRARY_NAME"]` in the active language (home/default: the library name alone; topic: `Texts from <library name>`, localized for both named and standalone topics via the `Texts from %(library_name)s` msgid). Voices suffixes unchanged. | Retires the `sites/otzar/titles.py` monkey-patch wrapper; tab titles brand from site settings, no string rewriting. | Layer-hack retirement item 4, 2026-12-11 |
| `templates/base.html` | Native OpenSefer head block: pre-paint display-mode stamp + ground style immediately after `<head>`; `otzar.css` link and deferred `load-otzar-css.js` script before `</head>`, URLs content-hash versioned by the `sefaria_tags` `{% static %}` tag. | Retires the `sites/otzar/middleware.py` response-rewrite middleware and its manual `_LOADER_VERSION` cache-buster; same order, same FOUC contract. | Layer-hack retirement items 1 + 3, 2026-12-11 |
| `reader/views.py` | `initialSettings.biLayout` defaults to `heLeft` (Hebrew left, English right) instead of `stacked`; the `biLayout` cookie a visitor sets still overrides and persists. `chatbot_access_props` always returns disabled and mints no chatbot token. | Decision D2 (side-by-side default for every visitor) and D1 (assistant out of this fork), 2026-12-10. | 5 / 2 |
| `static/js/ReaderApp.jsx` | Fallback `initialSettings.biLayout` is `heLeft`, matching the server default. | Same D2 decision; the fallback must not reintroduce stacked. | 5 |
| `sefaria/urls_library.py` | Library root route `path("", reader_views.home)` moved after `shared_patterns`, so the site package's `path("")` home page matches first and `/` serves it instead of redirecting to `/texts`. | Native home page; no middleware root claim. | 5 |
| `static/js/NavSidebar.jsx` | Donation/catalogue sidebar modules removed; About module replaced with OpenSefer text; Learning Schedules composed as unlinked text from `static/js/parashah-ranges.json`. Marker `otzar-navsidebar-override-v5`. `PdfEdition` renders the printed-edition PDF download block natively inside the Download Text module from `/pdfs/index.json` (book page only, via `showPdfEdition` from `BookPage.jsx`). | Layer webpack wrapper landed as a native edit; `PdfEdition` retires the `static/otzar/pdf-link.js` DOM-injection script (MutationObserver + URL poll). | 5; layer-hack retirement item 3, 2026-12-11 |
| `static/js/Misc.jsx` | `DonateLink` renders nothing. Marker `otzar-misc-override-v1`. | Removal, not retargeting (owner ruling 2026-11-11). | 5 |
| `static/js/common/DropdownMenu.jsx` | System/Light/Dark display-mode toggle under the language toggle (`otzar-color-mode` localStorage contract). Marker `otzar-dropdownmenu-override-v1`. | Layer wrapper landed natively. | 5 |
| `static/js/sefaria/i18n/interface/en.json`, `static/js/sefaria/i18n/interface/he.json` | `header.about_sefaria` carries the plain About value (`About` / `אודות`, the `common.about` text); `sefaria.sefaria_a_living_library_of_jewish_texts` is `OpenSefer`; `sefaria.texts_from_the_sefaria_library` names OpenSefer; `otzar.display_mode`, `otzar.display_mode_system`, `otzar.display_mode_light`, `otzar.display_mode_dark` added. `static/js/sefaria/strings.js` is unmodified upstream (no runtime mutation, no marker). | Values live in the i18n source JSON, retiring the runtime map mutation in `strings.js` (marker `otzar-strings-override-v3`). The operator template gives `sites/otzar/locale/` precedence over upstream translations. | 5; layer-hack retirement item 5, 2026-12-11 |
| `sefaria/system/context_processors.py` | `chatbot_user_token` never emits a chatbot script URL. | D1: no assistant service is configured and nothing may call one; upstream's fallback loads Sefaria's hosted bundle. | 2 |
| `semantic_search/tests/semantic_search_test.py` | Mock vectors 1536 to 1024. | Local bge-m3 dimension; mocks must match the schema. | 6 follow-up |
| `static/js/SettingsPage.jsx` | Library Assistant toggle row and its state removed from the account tab. | D1: assistant gated off; settings UI must not offer it. | 5 follow-up |
| `.gitignore` | Env files ignored; vendored ES plugin zips/jars excepted from `*.zip`/`*.jar`. | Secrets stay out; plugin provisioning is tracked. | 2 |
| `sefaria/settings.py` | The broken upstream `LOGGING` block (it referenced `sefaria.utils.log.RequireDebugTrue` and `sefaria.utils.log.ErrorTypeFilter`, neither of which exists; that module is entirely commented out) is replaced with the console JSON `LOGGING` dict plus the explicit `structlog.configure` (JSON renderer) that used to live as an override in `deploy/local_settings.example.py`. The request processor `decompose_request_info` scrubs API keys before rendering. Root level reads the `DEBUG` environment variable. A `local_settings` that defines its own `LOGGING`/`structlog.configure` (upstream example, CI) still overrides it. | Django could not boot on the upstream block, so the operator template had to replace `LOGGING` wholesale. The configuration now lives once, upstream, and the template carries no logging override. JSON rendering keeps exception logging cheap; structlog's unconfigured dev renderer cost seconds per logged exception. | Layer-hack retirement item 9, 2026-12-11 |
| `requirements.txt` | Adds `whitenoise==6.12.0` (appended with the other post-pip-compile additions). `gunicorn==23.0.0` was already pinned upstream. | WhiteNoise serves `/static/` under gunicorn with `DEBUG=false`, replacing `runserver --insecure`. The middleware/storage configuration lives in the operator template (`deploy/local_settings.example.py`), and the compose web command runs `collectstatic --clear` into a private volume before starting gunicorn (`RUNBOOK.md` section 8). No host web-server static configuration is needed on a fresh host. | Layer-hack retirement item 7, 2026-12-11 |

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
| `static/img/library-logo-english.png`, `library-logo-english-white.png`, `library-logo-hebrew.png`, `library-logo-hebrew-white.png` | Replaced with OpenSefer art in the transparent treatment `LOGOS.md` specifies. New coverage: the layer could not reach these. `build-logos.py` emits both sizes and white variants from the same masters. | 4 |

Verified 2026-12-09: the 11 files that exist in the layer are
byte-identical to the layer files (SHA-256). The four social
images have no layer copy to compare against; they come from the
same masters. The 2 tablet-header files
(`static/otzar/logos/otzar-mark.png`,
`static/otzar/logos/otzar-lockup.png`) are byte-identical to the
layer files. The manifest view and route are unchanged: name
`OpenSefer`, theme and background `#0C223A`.

The 17 files above are the whole brand set, and
`data/build-logos.py` emits all 17, including the four social
images (`library-logo-{english,hebrew}{,-white}.png`, the
`sefaria/image_generator.py` header/fallback art, derived by
upscaling the 200px lockup so regeneration reproduces the
shipped art). The duplicate package copies under
`sites/otzar/static/` (13 files) are deleted: `sites.otzar` is
not an installed app, so that `static/` tree was never served,
and nothing referenced it (layer-hack retirement item 8,
2026-12-11). Regeneration verified 2026-12-11: all 17 outputs
byte-identical to the shipped files in the reference
environment; in the staging web container the wordmark files
differ only by FreeType rendering, so the shipped bytes were
kept.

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
| Site package | `sites/otzar/` (`__init__.py`, `site_settings.py`, `categories.py`, `urls.py`, `views.py`, `pdfs.py`, `locale/en` and `locale/he` `django.po` + `django.mo`, `templates/`; no `static/` tree since item 8) | 1, commit `30f806d10` |
| Theme | `static/otzar/otzar.css`, `static/otzar/load-otzar-css.js`, `static/otzar/fonts.md`, `static/otzar/logos/otzar-mark.png`, `static/otzar/logos/otzar-lockup.png` | 3, commit `dab525a46` |
| Logo masters | `theme/logos/source/logo.png`, `theme/logos/source/logo-icon.png` | 4 |
| Semantic search | `deploy/embedder/` (`Dockerfile`, `app.py`, `requirements.txt`) | 7, commit `d33949c67` |
| Operator settings + compose | `deploy/local_settings.example.py` (template only; copy to gitignored `sefaria/local_settings.py`), `deploy/docker-compose.otzar.yml`, `deploy/es-plugins/`, `deploy/es-plugin-src/`, `deploy/es-plugins-manifest.json`, `deploy/install-es-plugins.sh` | 2 |
| React data | `static/js/parashah-ranges.json` (computed calendar data) | 5 |
| Semantic sanity check | `semantic_search/sanity_check.py` (1024-dim assertion) | 6 follow-up |
| Drift audit | `DRIFT-AUDIT.md` | 11 follow-up |
| Data tooling | `data/load-book.py`, `data/embed_library_local.py`, `data/generate-schedule.py`, `data/build-logos.py`, `data/build-ranges.mjs`, `data/tomer-devorah.metadata.json`, `data/fix_entity_search.py`, `data/README.md`, `data/automation/` (`stage_book.py`, `markup_to_html.py`, `otzar_ingest.py`, `embed_sweep.py`, `site_census.py`, `otzar_common.py`, `README.md`) | 9, commits `479850f66`, `78c05be4c` |
| Components spec | `docs/arch_docs/otzar-components.md` | 10, commit `37bae54ad` |
| This list and the runbook | `DIVERGENCE.md`, `RUNBOOK.md` | 11 |

Notes on the new files:

- `sites/otzar/middleware.py` and `sites/otzar/titles.py` are
  retired (2026-12-11): theme delivery is native in
  `templates/base.html` (section 1.1) and page-title suffixes are
  built from `LIBRARY_NAME` in `reader/views.py`. Neither file
  exists in the fork anymore; no middleware registration remains
  in `deploy/local_settings.example.py`, and `sites/otzar/urls.py`
  carries no import-time hook.
- `sites/otzar/urls.py` and `sites/otzar/views.py` differ from the
  layer copies only in path references (`theme/` became
  `static/otzar/`) and root-route comments.
- `static/otzar/otzar.css` differs from the layer `theme/otzar.css`
  only in the same path references (3 lines).
- `static/otzar/load-otzar-css.js` and `static/otzar/fonts.md`
  are byte-identical to the layer files.
- `static/otzar/pdf-link.js` is retired (2026-12-11, item 3):
  the PDF download block is rendered by `PdfEdition` in
  `static/js/NavSidebar.jsx` from `/pdfs/index.json`; no
  MutationObserver, URL poll, or DOM injection remains, and
  `templates/base.html` no longer loads the script.
- Commit compiled `.mo` catalogs alongside their `.po` sources.
  The Hebrew catalog now includes the localized topic suffix
  shared by named and standalone topic titles (RUNBOOK.md §2.2).
- `data/README.md` differs from the layer copy only in the stale
  path fix: `markup-to-html.py` is cited at its real path,
  `data/automation/markup_to_html.py`.
- `data/build-ranges.mjs` arrived with the Phase 9 data tooling.
  It produces `static/js/parashah-ranges.json`, which the
  NavSidebar Learning Schedules module consumes (Phase 5).
- `data/fix_entity_search.py` is a rewrite from the `data/README.md`
  spec (section 6). No copy of the original exists in either repo.
- Brand art exists once in the fork: the upstream paths in
  section 1.2, which are the ones the site serves. The package
  copies under `sites/otzar/static/` were deleted 2026-12-11
  (item 8); that package is not an installed app, so its
  `static/` tree was never served.
- `docs/assets/opensefer-lockup.png` and
  `docs/assets/opensefer-mark.png` are PNSFR-17 README art, not
  layer files.

## 3. Upstream files the fork does NOT modify

- `node/webpack.config.js` — the stock config builds the bundles.
  The webpack-alias lane is gone (section 5).
- `sites/sefaria`, `sites/generic`, `sites/s4d` — untouched.
- `sefaria/settings.py` apart from the logging block
  (section 1.1, item 9) — the operator template
  (`deploy/local_settings.example.py`, copied to the gitignored
  `sefaria/local_settings.py`) carries the rest of the delta,
  and carries no `LOGGING` override.
- `sefaria/image_generator.py` — only its input files change
  (section 1.2).

## 4. What the fork base already changed (drift, not our work)

Upstream moved between the layer pin `a217954` and the fork base
`05822a4`. The full audit for layer-touched files is
`DRIFT-AUDIT.md`. Headlines: the knn-search Bearer check was
removed upstream and is restored here (section 1.1); canonical
URLs now derive their host from `DOMAIN_MODULES`; the account
settings page was rebuilt with a gated developer tab;
design-system CSS loads on every page; a CORS preflight
middleware joined the stack. The guarded `getDescriptions` line
sits at line 2248 at the base, not 2240 as at the pin.

## 5. Decisions D1, D2, D4 (2026-12-10) and what remains

- **D4 — operator settings:** committed as a template only,
  `deploy/local_settings.example.py`. The real
  `sefaria/local_settings.py` stays gitignored and is derived
  from live settings by the operator. Template rules: OpenSefer
  blocks and env-var names only, no secret values, unused
  upstream integrations dropped, secrets from environment only
  with fail-closed required secrets, `DEBUG` from environment
  default false. Phase 2 compose and ES plugin provisioning
  landed with it.
- **D2 — bilingual default:** `biLayout` defaults to `heLeft`
  (side-by-side, Hebrew left) for every visitor in
  `reader/views.py` `initialSettings` and the ReaderApp
  fallback. A visitor's own choice writes the `biLayout`
  cookie and overrides the default. Narrow panels still force
  stacked below 500px panel width (`ReaderPanel.currentLayout`);
  single-language panels do not use `biLayout`. Mobile widths
  and single-language texts still need the live pass.
- **D1 — assistant out:** no assistant patches, prompts, or
  service settings in this fork or the template. The widget is
  gated off in code (`chatbot_access_props` disabled,
  `chatbot_user_token` emits no script URL), so nothing calls a
  chatbot service. Phase 8 is dropped. The layer `assistant/`
  tree stays in the layer repo; its future home is not this
  fork's problem.
- **Phase 5** native edits landed (section 1.1). The
  webpack-alias lane is gone: the stock
  `node/webpack.config.js` builds the bundles, and the override
  markers survive as greppable strings in the native files.
- **Remaining:** Phase 12 (retire layer machinery) is partly
  done: items 1 (middleware), 3 (pdf-link injection), 4 (titles
  wrapper), 5 (runtime strings mutation), 7 (runserver statics,
  now gunicorn + WhiteNoise), 8 (duplicate brand art), and 9
  (LOGGING override) retired 2026-12-11 and verified on staging
  (section 8). The remaining layer-hack items still wait on
  their own passes.

## 6. Known gaps and flags

These are open. They are not silent defaults.

1. `static/otzar/otzar.css` holds 163 `!important` occurrences,
   not just the two named exceptions (nav `.textLinks` hide,
   `.linkCount` hide). Treat any new `!important` as a named
   exception with a comment. Do not add more without naming it.
2. No Hebrew wordmark lockup exists. Hebrew UI serves the Latin
   `OPENSEFER` lockup everywhere. That is a gap, not a design
   choice.
3. `data/fix_entity_search.py` is a rewrite from the README spec.
   No copy of the original was recoverable. It was not run against
   a live instance. The first live run must check the counts it
   prints before the result is trusted.
4. `data/automation/otzar_ingest.py` step 4 calls a links-pilot
   `apply_alt_titles.py` that exists in neither repo. The step
   is now explicitly guarded: it logs a SKIP and ingest
   continues; alternate titles are not re-applied until the
   script is supplied. Supplying it at
   `<data-dir>/links-pilot/apply_alt_titles.py` re-enables the
   step with no code change.
5. The knn-search Bearer check is restored (section 1.1). The
   live pass must confirm the deployment environment sets
   `SEMANTIC_SEARCH_API_TOKEN`, or every request gets a 401 by
   design. The operator template fails closed at boot without
   it, so a missing token is loud, not silent.
6. Two removals already in `otzar.css` stay removed: the blank
   margin-column block and the facing-columns float block (both
   removed 2026-11-11). Do not restore either silently. Facing
   columns are governed by the reader `biLayout` setting, now
   defaulting to side-by-side (D2, section 5). Note the theme
   also pairs columns inside stacked bilingual at >=1024px;
   whether that stacked-scoped pairing should retire now that
   the default is heLeft is a live-pass design check.
7. Resolved 2026-12-10: the Library Assistant toggle row is
   removed from the account settings page
   (`static/js/SettingsPage.jsx`), matching the assistant
   being gated off (D1). The `libraryAssistantEnabled` prop
   remains in `_account_settings_props` for other consumers.
8. Resolved 2026-12-11 (item 7): `DEBUG` defaults false in the
   operator template, and statics no longer need
   `runserver --insecure`. The compose web service runs
   `collectstatic --clear` into a private volume and then
   gunicorn; WhiteNoise middleware (configured in the operator
   template) serves `/static/` from `STATIC_ROOT`
   (`RUNBOOK.md` section 8). The web port stays bound to
   localhost behind the reverse proxy.

Resolved since the Phase 11 list: 1536-dim test mocks (now
1024), `LocalEmbedder` docstring parity overstatement (fixed),
middleware root-route comment (root route landed, comment
corrected), missing sanity check (carried to
`semantic_search/sanity_check.py`), embedder health gate
(compose healthcheck added).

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
| `arranger/arranger.js` | Dropped | Shelved. Lanes 4 and 6 superseded it. Its three hide entries are disabled. Its only enabled entry is the mode-toggle hook, which the base.html mode stamp and the DropdownMenu override already cover. Do not install it. |
| `assistant/ARCHITECTURE.md` | Dropped (D1) | Assistant out of this fork (D1); stays in layer repo. |
| `assistant/deploy-assistant.sh` | Dropped (D1) | Same. |
| `assistant/docker-compose.otzar.yml` | Dropped (D1) | Same. |
| `assistant/env.template` | Dropped (D1) | Same. |
| `assistant/patches/README.md` | Dropped (D1) | Same. |
| `assistant/patches/0001-local-prompt-source.patch` | Dropped (D1) | Same. |
| `assistant/patches/0002-restrict-builtin-tools.patch` | Dropped (D1) | Same. |
| `assistant/patches/0003-guardrail-fence-and-control-chars.patch` | Dropped (D1) | Same. |
| `assistant/patches/0004-validator-own-host-gate.patch` | Dropped (D1) | Same. |
| `assistant/patches/0005-widget-colour-tokenisation.patch` | Dropped (D1) | Same. |
| `assistant/patches/0006-docked-mode-geometry-tokens.patch` | Dropped (D1) | Same. |
| `assistant/patches/0007-front-door-campaign.patch` | Dropped (D1) | Same. |
| `assistant/prompts/core.md` | Dropped (D1) | Same. |
| `assistant/prompts/guardrail.md` | Dropped (D1) | Same. |
| `assistant/prompts/response_format.md` | Dropped (D1) | Same. |
| `assistant/prompts/router.md` | Dropped (D1) | Same. |
| `assistant/upstream.pin` | Dropped (D1) | Same. |
| `components/README.md` | Spec/doc | `docs/arch_docs/otzar-components.md` (Phase 10). Spec with stub service contracts. No backend exists. |
| `data/README.md` | Reimplemented | `data/README.md` (Phase 9). Stale path fixed. |
| `data/automation/README.md` | Reimplemented | `data/automation/README.md` (Phase 9). |
| `data/automation/embed_sweep.py` | Reimplemented | `data/automation/embed_sweep.py` (Phase 9). |
| `data/automation/markup_to_html.py` | Reimplemented | `data/automation/markup_to_html.py` (Phase 9). |
| `data/automation/otzar_common.py` | Reimplemented | `data/automation/otzar_common.py` (Phase 9). |
| `data/automation/otzar_ingest.py` | Reimplemented | `data/automation/otzar_ingest.py` (Phase 9). Step 4 links-pilot script exists in neither repo; step is guarded with an explicit SKIP (section 6, flag 4). |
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
| `deploy/docker-compose.otzar.yml` | Reimplemented | Fork compose file. |
| `deploy/embedder/Dockerfile` | Reimplemented | `deploy/embedder/Dockerfile` (Phase 7). |
| `deploy/embedder/app.py` | Reimplemented | `deploy/embedder/app.py` (Phase 7). |
| `deploy/embedder/requirements.txt` | Reimplemented | `deploy/embedder/requirements.txt` (Phase 7). |
| `deploy/es-plugin-src/sefaria-naive-lemmatizer-less-prefixes/named_components.json` | Reimplemented | ES plugin provisioning moves with the compose file. |
| `deploy/es-plugin-src/sefaria-naive-lemmatizer-less-prefixes/sefaria-naive-lemmatizer-less-prefixes-v1.1.6.jar` | Reimplemented | Same. |
| `deploy/es-plugin-src/sefaria-naive-lemmatizer-less-prefixes/stable-plugin-descriptor.properties` | Reimplemented | Same. |
| `deploy/es-plugin-src/sefaria-naive-lemmatizer/named_components.json` | Reimplemented | Same. |
| `deploy/es-plugin-src/sefaria-naive-lemmatizer/sefaria-naive-lemmatizer-v1.1.6.jar` | Reimplemented | Same. |
| `deploy/es-plugin-src/sefaria-naive-lemmatizer/stable-plugin-descriptor.properties` | Reimplemented | Same. |
| `deploy/es-plugins-manifest.json` | Reimplemented | Same. |
| `deploy/es-plugins/sefaria-naive-lemmatizer-less-prefixes-v1.1.6.zip` | Reimplemented | Same. |
| `deploy/es-plugins/sefaria-naive-lemmatizer-v1.1.6.zip` | Reimplemented | Same. |
| `deploy/install-es-plugins.sh` | Reimplemented | Same. |
| `deploy/local-settings-additions.py` | Reimplemented | Source for the `deploy/local_settings.example.py` template (D4). |
| `deploy/patches/0001-client-getdescriptions-guard.patch` | Reimplemented | Applied as a commit in `static/js/sefaria/sefaria.js` (Phase 6). The patch file itself retires in Phase 12. |
| `deploy/patches/README.md` | Historical | Patch record. The patch is a commit now. |
| `deploy/systemd/otzar-embed-sweep.service` | Dropped | Operator-side. The systemd timers stay host-side. The fork carries the scripts. The host carries the timers. |
| `deploy/systemd/otzar-embed-sweep.timer` | Dropped | Same. |
| `deploy/systemd/otzar-ingest.service` | Dropped | Same. |
| `deploy/systemd/otzar-ingest.timer` | Dropped | Same. |
| `overrides/DropdownMenu.jsx` | Reimplemented | Native edit to `static/js/common/DropdownMenu.jsx`. |
| `overrides/Misc.jsx` | Reimplemented | Native edit to `static/js/Misc.jsx`. |
| `overrides/NavSidebar.jsx` | Reimplemented | Native edit to `static/js/NavSidebar.jsx`. |
| `overrides/parashah-ranges.json` | Reimplemented | Computed data at `static/js/parashah-ranges.json`. Produced by `data/build-ranges.mjs` / `data/generate-schedule.py`. |
| `overrides/strings.js` | Reimplemented | Values in `static/js/sefaria/i18n/interface/{en,he}.json`; `strings.js` itself is unmodified upstream (item 5, 2026-12-11). |
| `overrides/webpack.config.otzar.js` | Dropped | The webpack-alias lane is deleted in Phase 5. The stock config builds the bundles. |
| `semantic-search/0001-local-embedder.patch` | Reimplemented | Applied as commits (Phase 6). The patch file retires in Phase 12. |
| `semantic-search/README.md` | Historical | Design record. The live rules are in `RUNBOOK.md` and section 1.1. One claim in it is stale (Bearer auth, section 4). |
| `semantic-search/patches/0001-local-embedder.patch` | Reimplemented | Same patch as the top-level copy. Applied as commits (Phase 6). |
| `semantic-search/sanity_check.py` | Reimplemented | `semantic_search/sanity_check.py`, updated for 1024 dims. |
| `sites/otzar/__init__.py` | Reimplemented | `sites/otzar/__init__.py` (Phase 1). |
| `sites/otzar/categories.py` | Reimplemented | `sites/otzar/categories.py` (Phase 1). Kabbalah and Mussar only. |
| `sites/otzar/locale/en/LC_MESSAGES/django.mo` | Reimplemented | Regenerated from the `.po` file. Byte-identical to the layer file. |
| `sites/otzar/locale/en/LC_MESSAGES/django.po` | Reimplemented | `sites/otzar/locale/en/LC_MESSAGES/django.po` (Phase 1). |
| `sites/otzar/locale/he/LC_MESSAGES/django.mo` | Reimplemented | Regenerated with the localized OpenSefer topic suffix. |
| `sites/otzar/locale/he/LC_MESSAGES/django.po` | Reimplemented | `sites/otzar/locale/he/LC_MESSAGES/django.po` (Phase 1). |
| `sites/otzar/middleware.py` | Dropped | Retired 2026-12-11 (item 1): theme head block is native in `templates/base.html`, content-hash static versioning, no response rewrite. Supersedes the manual cache-bump lane. |
| `sites/otzar/pdfs.py` | Reimplemented | `sites/otzar/pdfs.py` (Phase 1). |
| `sites/otzar/site_settings.py` | Reimplemented | `sites/otzar/site_settings.py` (Phase 1). Key set matches `sites/s4d` at the fork base. |
| `sites/otzar/static/icons/library/apple-touch-icon.png` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/static/icons/library/favicon.ico` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/static/icons/library/favicon.png` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/static/icons/library/favicon.svg` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/static/icons/library/library-192.png` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/static/icons/library/library-512.png` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/static/icons/library/library-maskable.png` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/static/img/library-logo-english.svg` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/static/img/library-logo-hebrew.svg` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/static/img/logo-hebrew.png` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/static/img/logo.svg` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/static/otzar/logos/otzar-lockup.png` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/static/otzar/logos/otzar-mark.png` | Dropped | Duplicate of the served brand file at the same path under `static/`; deleted 2026-12-11 (item 8). `sites.otzar` is not an installed app, so the copy was never served. |
| `sites/otzar/templates/home/en.html` | Reimplemented | `sites/otzar/templates/home/en.html` (Phase 1). |
| `sites/otzar/templates/home/he.html` | Reimplemented | `sites/otzar/templates/home/he.html` (Phase 1). |
| `sites/otzar/templates/static/en/about.html` | Reimplemented | `sites/otzar/templates/static/en/about.html` (Phase 1). |
| `sites/otzar/templates/static/he/about.html` | Reimplemented | `sites/otzar/templates/static/he/about.html` (Phase 1). |
| `sites/otzar/templates/static/privacy-policy.html` | Reimplemented | `sites/otzar/templates/static/privacy-policy.html` (Phase 1). |
| `sites/otzar/templates/static/terms.html` | Reimplemented | `sites/otzar/templates/static/terms.html` (Phase 1). |
| `sites/otzar/templates/static/updates.html` | Reimplemented | `sites/otzar/templates/static/updates.html` (Phase 1). |
| `sites/otzar/titles.py` | Dropped | Retired 2026-12-11 (item 4): `reader/views.py` `get_page_title` reads `LIBRARY_NAME` from site settings; no wrapper, no `sourcesheets.views` re-pointing. |
| `sites/otzar/urls.py` | Reimplemented | `sites/otzar/urls.py` (Phase 1). Path references updated. |
| `sites/otzar/views.py` | Reimplemented | `sites/otzar/views.py` (Phase 1). Path reference updated. |
| `theme/fonts.md` | Reimplemented | `static/otzar/fonts.md` (Phase 3). |
| `theme/load-otzar-css.js` | Reimplemented | `static/otzar/load-otzar-css.js` (Phase 3). Byte-identical. |
| `theme/logos/source/logo-icon.png` | Reimplemented | `theme/logos/source/logo-icon.png` (Phase 4). |
| `theme/logos/source/logo.png` | Reimplemented | `theme/logos/source/logo.png` (Phase 4). |
| `theme/otzar.css` | Reimplemented | `static/otzar/otzar.css` (Phase 3). 3 path-reference lines differ. |
| `theme/pdf-link.js` | Dropped | Retired 2026-12-11 (item 3): `PdfEdition` in `static/js/NavSidebar.jsx` renders the block from `/pdfs/index.json`; the injection script is deleted. |

Nothing is silently left behind. Count: 112 layer files, 112 rows
above.

## 8. Verification record

The staging results below predate the PR #9 review fixes. The current
Compose deployment collects into a private volume on every start and
uses the Gunicorn API key scrubber. The operator template now puts
OpenSefer translations first. See RUNBOOK.md §§2 and 8 for deployment.

### 2026-12-11 layer-hack retirement item 7 (staging, live)

- Item 7 (statics): `runserver --insecure` is gone. The compose
  web command runs `collectstatic --noinput` into the
  `static-collected` volume and then gunicorn (2 workers,
  4 threads, 120s timeout; `WEB_WORKERS` tunes the count);
  WhiteNoise middleware, configured in the operator template
  directly after `HostsRequestMiddleware`, serves `/static/`
  from `STATIC_ROOT` with `DEBUG=false` (verified in the
  running container). `whitenoise==6.12.0` is pinned in
  `requirements.txt`; gunicorn was already pinned. No manifest
  hashing: template URLs carry `?v=` content hashes, bundles
  carry filename hashes, and CSS uses absolute `/static/`
  paths. Hashed bundle names serve `immutable` (ten-year
  max-age); other statics serve a one-hour max-age with ETag
  revalidation (304 verified) and gzip where the client accepts
  it (`otzar.css` 184,994 bytes, 50,397 gzipped).
- Verified on staging after rebuilding the web image and
  recreating web from the compose files alone (static 200
  about 8s after container start; a clean
  `collectstatic --clear` in a one-off container reproduced
  the identical 3,675-file / 280MB volume manifest in 10s:
  2,110 files copied, 1,565 post-processed): home, `/texts`,
  a reader page (`/Tomer_Devorah`), `/search?q=torah`, and
  `/about` all 200, warm page times 2.5-3.1s, in line with
  the runserver baseline (2.8-2.9s); all 53 static URLs
  referenced by those pages 200 (hashed `otzar.css`, the
  client bundle, design-system CSS, favicons, icons, logo);
  all 38 absolute `/static/` URLs referenced from the key
  stylesheets 200 (fonts included, served `font/ttf` /
  `font/otf` via `WHITENOISE_MIMETYPES`); Django admin login
  200 with all 7 of its static assets 200; 8 parallel mixed
  page/static requests all 200. The deleted
  `/static/otzar/pdf-link.js` now 404s (runserver answered
  500); root `/favicon.ico` still 404s, as before item 8
  recorded. Both 404s fall through to Django's error page and
  take page-render time; neither is a static-serving fault.
- Rollback is documented in `RUNBOOK.md` section 8: restore
  the runserver command, remove the WhiteNoise block from
  `sefaria/local_settings.py` (or restore the pre-change
  copy), recreate web.

### 2026-12-11 layer-hack retirement items 8 + 9 (staging, live)

- Item 8 (duplicate brand art deleted): the 13 package copies
  under `sites/otzar/static/` were byte-identical to the served
  files under `static/` and referenced nowhere (templates, CSS,
  JS, settings, manifest all point at `/static/...`;
  `sites.otzar` is not in `INSTALLED_APPS`, so its `static/`
  tree was never served). Deleted on staging.
  `data/build-logos.py` now emits all 17 brand files including
  the four social images, and no longer copies shadows into
  the package. Reference-environment regeneration: all 17
  outputs byte-identical to the shipped files. Staging
  container regeneration: mark-only files byte-identical,
  wordmark files differ by FreeType rendering only (same
  dimensions); shipped bytes kept. After deletion and a web
  restart: every brand URL 200 (header SVGs, `logo.svg`,
  `logo-hebrew.png`, the four social PNGs, favicon
  ico/png/svg, apple-touch-icon, library-192/512/maskable,
  otzar mark/lockup), `/site.webmanifest` 200 with the three
  manifest icons, and `/api/img-gen/` 200 PNG 1200x630
  (facebook/en) and 1200x600 (twitter/he). Root `/favicon.ico`
  404s as before; no route serves it in this site package and
  `base.html` links the `/static/icons/library/` files.
- Item 9 (LOGGING): `sefaria/settings.py` carries the console
  JSON `LOGGING` and `structlog.configure`; the override block
  is gone from `deploy/local_settings.example.py`, and staging
  `sefaria/local_settings.py` was regenerated from the template
  (previous copy backed up on the host; secrets stay in the
  environment). Web restarted clean; container logs show the
  same prefix-plus-JSON structured lines as before, calendar
  exceptions log as JSON with a plain traceback field in
  milliseconds (no rich locals rendering), and pages answer
  in ~2.8-2.9s (`/`, `/texts`, `/calendars`, `/about`), in line
  with the pre-change baseline. `RUNBOOK.md` never mentioned
  the LOGGING workaround, so it needed no update.

### 2026-12-11 layer-hack retirement items 1 + 4 (staging, live)

- Item 1 (middleware retired, native `templates/base.html` head):
  home, `/texts`, `/about`, `/topics`, and a book page
  (`/Tomer_Devorah`) all 200 in English and Hebrew interface;
  head order matches the middleware output (mode stamp, ground
  style, upstream stylesheets, then `otzar.css` + deferred
  `load-otzar-css.js` + `pdf-link.js` before `</head>`);
  asset URLs carry content hashes (`otzar.css?v=6a9d0060` at
  verification time) from the `sefaria_tags` static tag, no
  manual version stamp anywhere in the tree. Headless Chromium
  computed styles: system-light and explicit-light ground
  `#FAF4E3`, explicit-dark and system-dark `#201507`, `data-mode`
  stamped only for explicit choices. Response times in line
  with the pre-change capture (~2.8-3.1s vs ~2.4-2.6s on a
  loaded staging box; no middleware rewrite in the path).
  Behavior deltas, both intentional: error pages (404) now
  carry the theme (the middleware skipped non-200 responses),
  and standalone templates that do not extend `base.html`
  (`compare.html`, `edit_text.html`, gdocs exports) no longer
  receive theme injection.
- Item 4 (titles wrapper retired, `LIBRARY_NAME` suffixes):
  page titles match the pre-change capture on every checked
  page and language, with one intentional fix: Hebrew `/texts`
  was the Hebrew Sefaria tagline (the locale catalog override
  loses to upstream's catalog at the current `LOCALE_PATHS`
  order) and is now `OpenSefer`. Topic-page suffixes had no
  live topic data on staging to check against; the suffix
  table was verified case-by-case against the old wrapper
  logic (160 combinations of base/module/page-type/language,
  zero differences outside the Hebrew home fix above).

### 2026-12-10 follow-up (D1/D2/D4, this VM, static only)

- `py_compile` on every changed Python file; `node --check` on
  `static/js/sefaria/strings.js`. JSX files have no local
  parser in this VM (no node_modules), so JSX syntax is
  unverified beyond careful diff review; CI must confirm.
- Compose YAML parses. ES plugin zips/jars byte-copied from the
  layer. Template fail-closed paths and assistant-off gates
  verified by reading, not by booting Django (no Django/Mongo/
  ES in this VM).
- Not verified live: boot, home page at `/`, side-by-side
  default at desktop/mobile widths, single-language texts,
  bundle markers, knn-search with token, assistant absence in
  rendered pages. All need the live pass.

### Phase 11 record (2026-12-09, this VM)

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
- Reader, search (including semantic search), assistant absence,
  edition-PDF links, static pages, against the Phase 0 census.
- Headless-browser probes from `LIVE-VERIFICATION.md` (home,
  reader, `/texts`, `/calendars`, static pages, local and public).
  Zero page errors.
- Bundle grep for the override markers (Phase 5 markers now
  exist in the native files; bundles not built in this VM).
- The full embed pass and a Hebrew and an English
  `/api/knn-search` probe with real results.
- A dry-run `load-book.py` on a staged book.
- The `fix_entity_search.py` first live run (section 6, flag 3).
- The `otzar_ingest.py` step 4 script (section 6, flag 4).


## PNSFR-9 review fixes

The OpenSefer loader uses the text tracker to write complete editions and defer the recount across a schema change. Search documents carry the index title for scoped cleanup. The local embedding job and census share section identities and check coverage for the selected model. The SQL schema selects the embedding dimension at provisioning time. See the schema command in RUNBOOK.md §5.1.

The OpenSefer site setting disables assistant tokens, scripts and banners before looking up user preferences. The home shelves use the cached author-enriched TOC, including nested categories. The sidebar honors its module title setting, and the mobile and desktop menus share the document's display mode.

The web dependencies pin NumPy 1.26.4 for the pinned text parser’s binary compatibility with Thinc.
