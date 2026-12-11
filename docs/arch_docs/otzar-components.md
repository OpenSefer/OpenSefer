# Otzar components — spec only

> Carried from the layer repo OpenSefer/sefaria `components/README.md`
> (Phase 10 of PNSFR-9). Spec / stub only: the corrections panel and the
> facsimile panel are specs with stub service contracts. No backend exists,
> and no backend is built under this task. The one path reference was
> adapted to the fork layout (`static/otzar/otzar.css`); all service
> contracts, state marks, the proof-ink rule and the rights note are
> verbatim from the layer spec.

Two components that are OpenSefer's own, living in the layer beside
upstream Sefaria rather than inside it. Both render with the classes in
`static/otzar/otzar.css` (`.otzar-sheet`, `.otzar-cols`, `.otzar-segnum`,
`.otzar-he`, `.otzar-en`, `.otzar-margin`) and both talk only to Otzar's
own services — endpoints below are the contract those services will
implement; nothing here calls upstream Sefaria APIs for writes.

Status of this document: **spec / stub**. No backend exists yet.

---

## 1. Corrections panel

### What the reader sees

On any segment, a "propose a correction" action. Proposing opens a
margin entry (`.otzar-margin`) pre-filled with:

- the segment's current English, with the reader's proposed replacement
  shown against it — replaced text struck through in proof ink
  (`.otzar-en .del`), and
- fields for the proposed text and a short explanation, with optional
  sources.

Once submitted, the proposal stays visible in the margin as a proof
mark. Its state is shown as **a mark and an italic state line, never as
a colour**:

| State        | Mark | Meaning                                             |
|--------------|------|-----------------------------------------------------|
| proposed     | ✎    | Submitted, waiting for triage.                      |
| in review    | ¶    | Triage passed it on; with the human editor.         |
| implemented  | ✓    | Accepted; the published text now carries it.        |
| rejected     | ✕    | Not accepted; the state line gives the reason.      |

Cherry (`--cherry`) is the proof ink for every mark in every state.

### Flow

1. **Reader proposes** — segment ref, current text, proposed text,
   explanation, optional sources.
2. **AI triage** — the proposal is judged against ground truth, not
   taste: (a) the Hebrew segment itself, (b) the pipeline's locked
   termbase and forbidden renderings, (c) the standing rules. The
   triage returns a verdict with its reason and posts both to the
   review queue.
3. **Human editor publishes** — R. Karmely (or Ike) makes the final
   call. No proposal changes the published text automatically.
4. **Feedback loop** — an accepted correction is exported back to the
   translation pipeline as termbase law plus a regression case, so the
   same error cannot silently return in the next book.

### Service contract (stub)

```
POST /otzar-api/corrections
  { "ref": "<segment ref>", "current": "...", "proposed": "...",
    "explanation": "...", "sources": ["..."] }
  -> 201 { "id": "...", "state": "proposed" }

GET  /otzar-api/corrections?ref=<segment ref>
  -> [ { "id", "ref", "current", "proposed", "explanation",
         "state": "proposed|in-review|implemented|rejected",
         "triage": { "verdict": "...", "reason": "..." } | null,
         "editorNote": "..." | null } ]
```

State changes (triage verdicts, editor decisions) happen server-side;
the panel is read-only over them.

---

## 2. Facsimile panel

### What the reader sees

A side panel showing the printed page behind the current segment —
the page image for the segment's ref — starting as a plain image with
click-to-enlarge. Deep zoom (IIIF / OpenSeadragon) is a later addition,
not v1.

Two kinds of facsimile material are kept apart, as in the books
themselves:

- **Plates in the text** — passages reproduced as printed (letter
  arrays, figures, tables, dedication plates). These are content: they
  render in-flow, in the segment's own slot in `.otzar-cols`, with
  their key line. They are never panel-only, or the passage vanishes.
- **The printed page** — the scan behind a segment. This is a resource
  attached to the ref, panel-only, exactly the pattern Sefaria itself
  uses for manuscripts.

### Data contract (stub)

Only Hebrew/English strings live in the text store. Images stay as
files beside the book data; the book data already carries the mapping
(segment ref -> printed page, and the plate files).

```
GET  /otzar-api/facsimile?ref=<segment ref>
  -> { "ref": "...",
       "pageImage": "<url or null>",
       "printedPage": "<folio label, e.g. 90a>",
       "plates": [ { "src": "<url>", "keyLine": "..." } ] }
```

`pageImage: null` is a normal answer (no scan for that page yet), not
an error; the panel then simply does not offer itself.

### Rights note

Publishing page scans is a per-edition rights question, separate from
any code licence, and is decided per book at its gate — the panel ships
dark for any book whose scans are not cleared.
