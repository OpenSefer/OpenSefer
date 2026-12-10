# Pin-to-base drift audit — layer-touched files

Behavioral changes between the layer pin `a217954` (2026-11-11)
and the fork base `05822a4` (2026-12-07), for every upstream file
the layer touches. Written for
[PNSFR-9](https://wikiteq.atlassian.net/browse/PNSFR-9) so each
change gets a decision instead of being inherited silently.
Companion to `DIVERGENCE.md` (what the fork changes) — this file
is what upstream changed under the layer.

## Scope: what "the layer touches" means here

The audit set is every upstream file in one of these groups:

- Files the fork modifies directly (`DIVERGENCE.md` section 1).
- Layer override/patch targets: `static/js/NavSidebar.jsx`,
  `static/js/Misc.jsx`, `static/js/common/DropdownMenu.jsx`,
  `static/js/sefaria/strings.js`, `static/js/sefaria/sefaria.js`,
  `semantic_search/*`, `api/views.py`.
- Operator-settings seam files: `sefaria/settings.py`,
  `sefaria/local_settings_example.py`, `sefaria/hosts.py`,
  `sefaria/site/*`, `sites/sefaria`, `sites/generic`, `sites/s4d`.
- Route/default files Phase 5 edits: `sefaria/urls_library.py`,
  `sefaria/urls_shared.py`, `reader/views.py`,
  `static/js/ReaderApp.jsx` (initialSettings fallback).
- Brand paths replaced in place: `static/img/library-logo-*`,
  `static/img/logo.svg`, `static/img/logo-hebrew.png`,
  `static/icons/library/*`, plus `sefaria/image_generator.py`.
- Delivery surfaces the theme/assistant work depends on:
  `templates/base.html`, `static/js/Header.jsx`,
  `sefaria/system/context_processors.py`,
  `sefaria/helper/library_assistant.py`, `node/webpack.config.js`.

Method: `git diff a217954 05822a4 -- <audit set>` in this fork
(both commits are present as objects), read in full. 12 files in
the set changed. The rest are listed as unchanged in section 3.
Upstream files outside this set changed plenty (516 paths total
pin to base); they are not layer-touched and are out of scope.

## 1. Changes that need a decision (or already got one)

### 1.1 `api/views.py` — knn-search auth removed — RESOLVED

Upstream removed the Bearer-token check from `KnnSearch.post`
(auth-service delegation upstream). At the fork base the endpoint
was open. Decision (PNSFR-9, 2026-12-10): restore the check
against `SEMANTIC_SEARCH_API_TOKEN`, fail closed when unset,
constant-time comparison. Done; see `DIVERGENCE.md` section 1.1.
The same diff adds structlog exception logging in the v3 texts
and ref views. No behavior change; inherited as-is.

### 1.2 `reader/views.py` — canonical URL host now from DOMAIN_MODULES — ACCEPTED 2026-12-10

`canonical_url` no longer hardcodes `www.sefaria.org` /
`www.sefaria.org.il`. It derives the host from `DOMAIN_MODULES`
via `get_redirect_domain_for_language`, and keeps only the
`ven`/`vhe` query params in the canonical URL. For OpenSefer
this is an improvement: canonical URLs now name our own host
instead of Sefaria's. Decision (2026-12-10): accept inherited
behavior. Verified in the staging live pass: canonical tags on
reader pages carry the public host.
Note `TORAH_SPECIFIC` still gates the whole function.

### 1.3 `reader/views.py` — account settings page rebuilt; developer settings added — ACCEPTED 2026-12-10

`account_settings` (template page) became `settings_page`, a
React page with account and developer tabs. Developer routes
(`/settings/developer/*`, `/api/developer/*`, see
`sefaria/urls_library.py`) exist but are gated by
`DEVELOPER_SETTINGS_ENABLED = False` in `sefaria/settings.py`
(new, section 2), so they 404. The settings page response is
`xframe_options_deny`. Decision (2026-12-10): accept the new
settings page; developer settings stay off (the template does
not enable them; `/settings/developer` 404s in the live pass).
The Library Assistant toggle row is removed from the account
tab, since the assistant is gated off in this fork (D1); the
`libraryAssistantEnabled` prop stays in
`_account_settings_props` for its other consumers.

### 1.4 `templates/base.html` — design-system CSS now loads on every page — ACCEPTED 2026-12-10

Two new stylesheet links (`design-system/core.css`,
`design-system/semantic.css`, served from
`node_modules/@sefaria/design-system` via a new
`STATICFILES_DIRS` entry in `sefaria/settings.py`) plus an
optional `?design_system=` preview loader restricted to
`DESIGN_SYSTEM_PREVIEW_HOSTS` (localhost and Sefaria staging
hosts; our public host is not listed). The theme middleware
injects `otzar.css` after upstream stylesheets, so cascade
order still favors the theme, but the design-system tokens are
new inputs to every page. Decision (2026-12-10): accept.
Staging live pass: both design-system files serve 200 and
`otzar.css` loads after them, so the theme wins the cascade.
Visual token-shift check remains a browser pass.

### 1.5 `sefaria/settings.py` — new middleware and context processor — ACCEPTED 2026-12-10

`ApiCorsPreflightMiddleware` joined `MIDDLEWARE` (second
position), and a `design_system` context processor joined
`TEMPLATES`. The operator template appends the theme middleware
to upstream's list, so both are inherited automatically.
Decision (2026-12-10): accept; no OpenSefer action. Flagged
because middleware order is load-bearing for the theme
injection.

## 2. Behavioral changes inherited without a decision needed

- `reader/views.py`: `text_panels` caps panel params at
  `MAX_PANEL_PARAM = 10` (was unbounded). `complete_version_api`
  POST now requires staff (`staff_member_required` + CSRF; was
  CSRF only). `related_api` returns slim sheets to the web
  reader. `base_props` no longer embeds `last_place` (client
  loads it per book; see sefaria.js below). Chatbot props gain
  `chatbot_hide_launcher` and `design_system_preview`;
  `chatbot_version` may come from the query param. Profile APIs
  drop developer settings keys and normalize the new
  floating-button key. `user_history_api` gains a `book` filter
  and a `last_place` fast path.
- `static/js/sefaria/sefaria.js`: empty-versions guard in
  `getPrimaryAndTranslationFromVersions`; version-key parsing
  splits on the last `|`; saved/history/profile promises now
  reject on error instead of hanging; `saveUserHistory` gains a
  `sendBeacon` path; `loadLastPlaceForText` added;
  `last_place` removed from unpacked base props. The guarded
  `getDescriptions` line the layer patch targets moved from
  line 2240 (pin) to 2248 (base); context unchanged.
- `sefaria/helper/library_assistant.py`: new
  `library_assistant_floating_button_hidden` profile key;
  turning the assistant back on clears a hidden-button choice.
  Moot while the assistant is gated off (D1), inherited as-is.
- `sefaria/system/context_processors.py`: `SESSION_RECORDING_OFF`
  on `/settings/` paths; `design_system` processor (1.5).
- `templates/base.html`: SRI hashes on webfont/React/jQuery CDN
  scripts (React pinned 16.14.0); VWO/Hotjar suppressed when
  `SESSION_RECORDING_OFF`. Our template leaves GTM/Hotjar IDs
  empty, so those blocks stay off regardless.
- `sefaria/settings.py`: `CHATBOT_USER_ID_SECRET` now read from
  the environment (was a placeholder literal);
  `DEVELOPER_SETTINGS_ENABLED`/`_STAFF_ONLY` default false;
  design-system static dir and preview hosts (1.4).
- `sefaria/local_settings_example.py`: same env-read change for
  `CHATBOT_USER_ID_SECRET`. The operator template supersedes
  this file for OpenSefer; noted for completeness.
- `static/js/ReaderApp.jsx` / `static/js/ReaderPanel.jsx`:
  settings/developer tab state and routing (the client half of
  1.3), history saves flushed on `pagehide` via beacon,
  `chatbot_hide_launcher` state, search-query URL encoding
  fixes. The `initialSettings` fallback block Phase 5 edits
  (biLayout) is unchanged upstream.
- `static/js/Header.jsx`: account menu label key
  `header.account_settings` became `header.settings` (three
  places). Cosmetic; the strings divergence does not touch
  either key.

## 3. Layer-touched files with no pin-to-base change

Verified by the same diff (empty): `semantic_search/` (all,
including tests), `static/js/NavSidebar.jsx`,
`static/js/Misc.jsx`, `static/js/common/DropdownMenu.jsx`,
`static/js/sefaria/strings.js`,
`sefaria/urls_shared.py`, `sefaria/hosts.py`,
`sefaria/site/*`, `sites/sefaria`, `sites/generic`, `sites/s4d`,
`sefaria/image_generator.py`, `node/webpack.config.js`, and
every brand path (`static/img/library-logo-*`,
`static/img/logo.svg`, `static/img/logo-hebrew.png`,
`static/icons/library/*`). The site-package seam
(`SITE_PACKAGE` import in `sefaria/site/`) and the s4d
site-settings key set are therefore exactly as the layer left
them.

## 4. Mechanical / no-op

None in the audit set: every changed file above carries a
behavioral change. Formatting-only churn exists elsewhere in
the 516-path pin-to-base diff, outside the audit set.
