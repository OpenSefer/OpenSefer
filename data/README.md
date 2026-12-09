# Data tools

Scripts that create or load Otzar's own data in the pinned Sefaria
instance. All of them use upstream's own model calls / database
handles from inside the web container; none of them touches upstream
files, and none of the data comes from Sefaria's data dump or corpus.

| Tool | What it does |
|---|---|
| `load-book.py` | Loads (or reloads) one finished pipeline book into the instance: Index + Hebrew version + our English version + per-title search indexing + API verification + semantic-search embedding of the title (step 10). |
| `embed_library_local.py` | The semantic-search embed job (Addendum 64): chunks the library by section, embeds with the local embedder service (BAAI/bge-m3), and upserts into the pgvector tables through upstream's own models. Change-detected + resumable + pruning; see "Semantic search embeds" below. |
| `data/automation/markup_to_html.py` | The staging-boundary converter: turns the pipeline's asterisk emphasis markup (`**bold**`, `***bold-italic***`, English `*italic*`) into HTML in a staged book directory before loading. See "Staging step" below — a standing step on every stage from pipeline sources. |
| `fix_entity_search.py` | The entity-search repair/maintenance run: pools the author topics into the Django `library` TopicPool and rebuilds the topic/book/category entity indexes. See "Entity search indexes" below — a standing step after loads that add books or authors. |
| `generate-schedule.py` | Computes our learning-schedule rows (weekly portions via pyluach; the daily cycle over our own text; the real Daf Yomi cycle computed locally). |
| `build-logos.py` | Builds the logo derivatives from the masters in `../theme/logos/source/`. |

## Loading a book

A book is loadable when the pipeline has finished it: its
`book.json` (schema-3, segment-aligned Hebrew) plus the English text
files, and a small metadata file next to it. The metadata carries
what the site record needs that the book.json does not: the author
(en + he), the book's place in our category tree, the Hebrew
edition's version title and **licence (required — the load refuses
to run without it)**, and the English version title. A complete
worked example ships here: `tomer-devorah.metadata.json`. The full
format is documented in the `load-book.py` docstring.

Run it inside the web container (files under `/app/otzar-data/`,
the read-only mount of `~/sefaria-otzar/data/` on the VPS):

```sh
DJANGO_SETTINGS_MODULE=sefaria.settings PYTHONPATH=/app \
  python /app/otzar-data/load-book.py \
    --book /app/otzar-data/<book>/book.json \
    --metadata /app/otzar-data/<book>/<book>.metadata.json \
    --dry-run          # validate + print the plan, write nothing
```

Drop `--dry-run` to load. Re-running on the same title is a clean
replace — the title's old version documents and search entries are
removed and rewritten from the files — so the corrections path is:
fix the pipeline output, re-run the tool.

Invocation note (learned Addendum 64): the loader's verification
step probes the site over HTTP and only `http://127.0.0.1:8000`
passes from inside the stack (the public name is behind Cloudflare
Access; the compose service name `web` is rejected by Django's
ALLOWED_HOSTS with a 400). Run the loader in a container that
shares the web container's network namespace — its own container
and processes, only the network shared:

```sh
docker run --rm --network container:sefaria-otzar-web-1 \
  --env-file ~/sefaria-otzar/.otzar-chat.env \
  --env-file ~/sefaria-otzar/.otzar-semantic.env \
  -e DJANGO_SETTINGS_MODULE=sefaria.settings -e PYTHONPATH=/app \
  -v ~/sefaria-otzar/Sefaria-Project:/app \
  -v ~/sefaria-otzar/data:/app/otzar-data:ro -w /app \
  sefaria-otzar-web:latest \
  python /app/otzar-data/load-book.py --book ... --metadata ...
```

Verified 2026-11-12: a Sefer HaCheshek reload this way ends in
`LOAD COMPLETE` (verification + embed step included).

## Semantic search embeds (standing step — automatic in load-book)

Every load ends with step 10: the title is embedded into the
pgvector semantic-search store by `embed_library_local.py`
(Addendum 64; design in `../semantic-search/README.md`). The job is
change-detected (per-section text hashes, upstream's
`section_text_hash` mechanism) and prunes stale units, so a reload
re-embeds exactly what changed and removes what no longer exists.
`load-book.py --no-embed` skips the step, loudly — the title is then
invisible to semantic search (and to the Library Assistant's
`semantic_search` tool) until the job is run for it:

```sh
DJANGO_SETTINGS_MODULE=sefaria.settings PYTHONPATH=/app \
  python /app/otzar-data/embed_library_local.py \
    --index-title "<Title>"     # one book; no flag = whole library
```

The job needs the compose `embedder` and `pgvector` services up and
the patched schema applied (see `../semantic-search/README.md`,
Operations). It runs in the web image's environment like the loader;
embeddings come from the local embedder service — no external API,
no per-import cost.

How the site's structure is derived from the book.json: one unit
loads as a flat book of chapters (depth 2); several units load as
Part/Chapter/Segment (depth 3) — with one structural exception: if
**every** unit holds exactly one chapter, the unit level is a
degenerate wrapper (the shape produced when a flat chapter text
was ingested one unit per chapter) and is collapsed, so the units
load as the book's chapters at depth 2. The derivation is purely
structural — no book is special-cased. The tool ends by verifying
the result through the site's own API (version list, segment counts
in both languages, category membership) and printing a summary.

## Staging step: convert the asterisk markup (standing, before every load)

Pipeline book text carries its emphasis as asterisk markup —
`**...**` bold, `***...***` bold-italic, paired `*...*` italics in
the English. That markup is the print builds' own typesetting
input (Adir's and the B'Tuv volumes' HTML builds convert it to
`<b>`/`<i>`; the Noam Elimelech build parses it into
`\textbf`/`\textit`), so the pipeline sources are never rewritten.
But the site renders segment text as HTML and would show the raw
asterisks — so the conversion happens here, on the staged copy,
every time a book is staged from pipeline sources:

```sh
python3 ~/sefaria-otzar/data/automation/markup_to_html.py ~/sefaria-otzar/data/<book>/   # dry-run census first
python3 ~/sefaria-otzar/data/automation/markup_to_html.py --apply ~/sefaria-otzar/data/<book>/
```

It converts `book.json` segment text and the `T*.txt` English
bodies in place (backups as `.bak-m2h`) with a span-stack pass
that carries the reference passes' apparatus protections:
`{{...}}` insertions, Adir's `⟨*…⟩` markers and Gilgulei's `(*)`
markers are masked before pairing, whitespace-bounded singles
(the leading `* ` paragraph markers, bracket-label and heading
stars) never pair, a post-citation star mirrored in the Hebrew
sibling is apparatus, and the Otzros boundary form
(`**... *Title***`) emits properly nested
`<b>... <i>Title</i></b>`. A string whose markers cannot be
accounted for exactly (crossed nesting, a stack of spans left
open, a run of 4+) is left byte-identical and flagged in the
output for an editorial decision. Pirkei Hazmanah
is refused by default: its text mixes the `**lead**` lead-in
convention with subsection-label apparatus, and it converts only
under `--include-hazmanah` after a ruling. The staged files
fixed under Addendum 52 (bold) and by the italics pass that
followed it (Addendum 57) were produced by equivalent one-off
passes; this tool is those passes made permanent — verified to
reproduce the Addendum 52 staged files byte-for-byte at
Addendum 53, and the full Addendum 52+57 staged files
byte-for-byte from their pre-fix backups at Addendum 61.

## The structure gate

A Part level is a claim: that the book's top level groups its
chapters into named, meaningful divisions. A unit level can fail
that claim while still defeating the collapse rule above — when
most units hold a single chapter but a few hold several, the level
groups almost nothing; and when no unit carries a title of its
own, the level names nothing either. Loaded at depth 3, such a
book presents as a long list of numbered "Parts" — presentational
noise a reader experiences as a defect.

So the loader gates it. For every book the plan first prints a
shape census (units, the chapters-per-unit distribution, the
single-chapter share, how many units carry titles). A multi-unit
book that is not a pure wrapper is **refused** — validation
failure, nothing written — when both of these hold:

- at least two-thirds of its units hold exactly one chapter, and
- no unit carries a title of its own.

The remedy is an explicit decision by whoever runs the load,
passed as `--structure`:

- `--structure flat` — flatten unit and chapter into one running
  chapter level (depth 2). Every chapter keeps its source order
  and its segments; nothing is dropped, the wrapper level simply
  stops being presented as structure. May also be used on a book
  the gate did not trip, to force the flattening.
- `--structure parts` — keep the unit level as a Part level
  (depth 3), deliberately, knowing the census.

(The degenerate pure-wrapper case above still collapses
automatically; `--structure parts` cannot resurrect a level that
groups nothing.)

After every load, the tool re-reads the saved Index record and
asserts the structure on the site is the structure the run
decided — failing loudly if not, and in particular if a "Part"
level exists that the run did not choose (derived from real
groupings, or passed explicitly). The check reads the database
record directly, independent of the API verification.

## Entity search indexes (standing step after loads)

`load-book.py` maintains the **text** index only. The Books,
Authors and Topics result types on the search page
(`/api/entity-search`) and the header's author completions run on
three separate **entity** indexes — `topic`, `book`, `category` —
which a load does **not** rebuild. Upstream's model-save hooks keep
individual book docs current, but they cannot create an index or
alias that does not exist yet, and they never touch pool
membership. Two facts about how upstream builds these indexes
decide what a fresh instance must do by hand:

- The topic indexer (`index_topics`) indexes only the topics in
  the Django **library TopicPool** (`django_topics` app, sqlite) —
  and refuses to run while that pool is empty. Our 11 author
  topics exist as Mongo `AuthorTopic` records, mirrored to
  `DjangoTopic` rows automatically, but with no pool membership
  they are invisible to both the indexer and the header
  autocomplete (which pool-filters its topic completions).
- The category indexer derives its document set from the books
  themselves and refuses a category holding fewer than 2 books
  (`INDEX_CONTAINER_MIN`) — on a young instance it builds nothing
  at all; it becomes buildable as the library grows.

So, after any load that adds a book or a new author, run the
maintenance pass in `fix_entity_search.py` inside the web
container:

```sh
DJANGO_SETTINGS_MODULE=sefaria.settings PYTHONPATH=/app \
REINDEX_ALLOW_SHARED_INDEX=true \
  python /app/otzar-data/fix_entity_search.py
```

It pools every current author slug into the `library` TopicPool
(the same operation as the Django admin's add-to-pool action — our
own real author records only; no subject topics are created or
pooled) and runs upstream's
`index_entities(types=("topic", "book", "category"))`. Verify the
counts it leaves behind (topic = number of pooled authors; book =
number of Index records; category = number of categories holding
≥2 books) and spot-check `/api/entity-search?type=author&q=<an
author>` and `?type=book&q=<a title>`. Run it while no load-book
is active. First run and full diagnosis: LIVE-VERIFICATION.md,
Addendum 49.

## Keeping the Updates page current (standing rule, 2026-11-11)

The site has a public Updates page (`/updates`,
`sites/otzar/templates/static/updates.html`). **Every load-book run
that adds a sefer appends a dated entry to that page in the same
change** — title, author, category, segment count, newest first.
The same duty applies when a feature ships: whoever lands a
user-visible feature adds its entry in the same change. Entries
state only what is live and verified; no coming-soon claims.
