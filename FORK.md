# OpenSefer — fork notes

This repository is a fork of [Sefaria/Sefaria-Project](https://github.com/Sefaria/Sefaria-Project).

- **License:** GPL-3.0, the same license as upstream (`LICENSE.md` is
  upstream's license text).
- **Relationship:** OpenSefer is an independent project. It is not affiliated
  with or endorsed by Sefaria, and Sefaria does not maintain this fork.

## How OpenSefer differs from upstream

OpenSefer extends the reader, site package, ingest tools and semantic search. The shared-code changes and deployment differences are recorded in [DIVERGENCE.md](DIVERGENCE.md). Other project surfaces include

- `README.mkd` and this file are OpenSefer's own documentation, and
  `AGENTS.md` identifies the fork in its framing.
- The OpenSefer logo set — tree-of-life over an open book, bronze
  `#A17629`, `OPENSEFER` wordmark in Noto Serif Display SemiBold — as the
  assets under `docs/assets/`.
- `.github/CODEOWNERS` names this project's owner, and there is no
  `.github/FUNDING.yml`.
- The GitHub repository description and homepage are OpenSefer's.

## Working with upstream

- Prefer upstream's own seams (above all the site-package mechanism) over
  editing shared upstream code. Where shared code must change, keep the
  change minimal.
- **Record every divergence.** Any change that departs from upstream
  `master` is listed in the pull request that makes it. An unrecorded
  divergence is a bug.
- Upstream updates are merged deliberately, divergence list in hand — never
  by blind merge.
- Code identifiers inherited from upstream are **not** renamed: the
  `sefaria` Python package, the `Sefaria` JavaScript singleton, `SEFARIA_*`
  settings and environment variables, `x-sefaria-*` headers, the
  `sefaria-web` npm package, and the `sefaria` Helm chart. They are names in
  code, not branding, and renaming them would break the deployment and
  every upstream merge.

## Documentation in this repository

- `README.mkd` and this file are OpenSefer's own documentation.
- `AGENTS.md` describes the fork; its technical content is upstream's
  documentation of the codebase.
- The OpenSefer logo set lives in `docs/assets/`
  (`opensefer-lockup.png`, `opensefer-mark.png`).
- The Otzar components spec (corrections and facsimile panels, spec only,
  no backend) lives in `docs/arch_docs/otzar-components.md`.
- `.github/CODEOWNERS` names this project's owner. There is no
  `.github/FUNDING.yml`: the upstream file named Sefaria's donation
  channels.
- The GitHub repository description and homepage are OpenSefer's.

### Upstream technical documentation

In these documents "Sefaria" is a code identifier or an accurate upstream
reference, and the documents describe the codebase this fork runs:

- `docs/agent_docs/**`, `docs/linting.md`, `docs/decisions/**`,
  `docs/arch_docs/search_improvements_arch.md`, `docs/arch_docs/modtools/**`
  — technical documentation of the codebase. `sefaria/` paths, the
  `Sefaria` singleton, and model/helper names are the code's own names.
- `docs/agent_docs/.stamp` is upstream's audit record of those documents.
- `e2e-tests/**` (READMEs, `CLAUDE.md`, `QA_WORKFLOW.md`, feature-spec
  docs) — documentation of the test suite that ships with the code,
  including the feature-spec lock process that `.github/CODEOWNERS` serves.
- Per-directory READMEs: `auth-service/`, `django_topics/`,
  `remote_config/`, `scripts/linker_disambiguator/`, `helm-chart/sefaria/`.
  These describe their own subsystem, headers (`x-sefaria-*`) and chart
  paths included.
- `.claude/skills/mongo-test-fixtures/` and
  `.claude/skills/write-feature-spec/` — agent skills tied to this
  codebase's test fixtures and specs.
- `.github/pull_request_template.md` — the pull request process text; it
  names no Sefaria service.
- `LICENSE.md` — GPL-3.0, verbatim.

### Documents that describe Sefaria-the-organization

These documents describe Sefaria's own processes, services, and
infrastructure. They are not OpenSefer documentation:

- `.github/workflows/README.md` — Sefaria's CI/CD: their GCR registries,
  Cloud Build, Slack `#engineering-signal` channel and user map.
- `build/ci/README-prod-release-notes.md` and
  `.claude/skills/sefaria-release-notes/` — Sefaria's production release
  notes pipeline (Slack formats, a PAT scoped to `Sefaria/Sefaria-Project`,
  their chart and story workflow).
- `docs/runbooks/performance-triage.md` — on-call runbook for sefaria.org
  production (their Datadog, their thresholds).
- `docs/runbooks/semantic-search-cutover.md` — cutover checker whose
  default endpoint is `https://www.sefaria.org/api/knn-search`.
- `docs/arch_docs/topic_prompts_admin_mcp.md` — spec for a staff tool
  wired to `chat.sefaria.org` and Sefaria staff accounts.
- `docs/openAPI.json` — generated API documentation whose `info` block
  describes the Sefaria API (sefaria.org server,
  `developers@sefaria.org`, and an AGPLv3 license note that does not match
  this repository's GPL-3.0). The workflow
  `.github/workflows/readme-openapi-docs-sync.yml` publishes it to
  Sefaria's ReadMe developer portal.

### Vendored third-party documentation

- `static/ckeditor/**` (CHANGES.md, LICENSE.md, sample docs),
  `static/js/lib/jquery-ui/**` docs, `static/fonts/Taamey-Frank/README.txt`.
  These belong to their own projects.
