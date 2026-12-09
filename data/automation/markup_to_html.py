#!/usr/bin/env python3
"""markup-to-html — the staging-boundary converter for pipeline books.

WHY THIS EXISTS. In the pipeline's book sources, inline emphasis is
carried as asterisk markup: `**...**` bold, `***...***` bold-italic,
and (in English) paired `*...*` italics. That markup is NOT dead
text: the print builds consume it as their typesetting input —

  * Adir BaMarom's print build (build-sources/adir-bamarom/work/
    scripts/typeset.py, he_html/en_html) converts `**...**` to
    <b>...</b> in both languages and paired English singles to
    <i>...</i>;
  * the B'Tuv Yerushalayim print build (build-sources/
    btuv-yerushalayim-anthology/build/build.py, inl_en/inl_he)
    does the same and derives the Hebrew bold runs from the marked
    text;
  * the Noam Elimelech build (tools/inline.py parse_emph +
    tools/gen.py) parses the same runs into \\textbf/\\textit for
    XeLaTeX;
  * and the per-book QA gates enforce it (he/en bold-presence parity,
    "unbalanced **" checks).

So the pipeline sources must NEVER be rewritten — stripping the
markers there would silently unbold the printed editions. But the
Sefaria instance renders segment text as HTML and shows the raw
markers literally (the owner's report behind Addendum 52), so the
conversion belongs HERE, at the staging boundary: run this tool on
a staged book directory after copying the pipeline output into
~/sefaria-otzar/data/<slug>/ and BEFORE load-book.py. Addenda 52/53's
staged files were produced by equivalent one-off passes; this tool
is those passes, made permanent and repeatable. Addendum 61 then
brought it up to the full reference standard of the Addendum 52+57
passes (apparatus protections + the nesting repair below); the
Addenda 52+57 staged files are its regression corpus.

HOW IT PARSES. One forward pass per segment string over asterisk
runs, with a span stack (`**` = bold, `***` = bold-italic, single
`*` = italic, English only; Hebrew singles are never delimiters):
  * Runs are consumed as closers of the innermost open spans first,
    star for star — so the Otzros Abulafia boundary form
    `**... *Title***`, whose closing run carries the italic closer
    (1 star) and the bold closer (2), emits the properly nested
    <b>... <i>Title</i></b> instead of crossed tags.
  * A `***` closing a plain `**` heading (`**Heading *** ...`,
    Hashlamah's heading form in both languages) closes the bold
    with two stars and leaves the heading's own third star as
    printed — only when the span is a lone heading word at the very
    start of the segment; any other `**`/`***` size mismatch is
    flagged, not guessed.
  * A `**`/`***` run followed by whitespace (or the segment end)
    cannot be an opener — it is a marker (Hakdamos's gloss and
    additions-section marks, an orphan left by a bold run split
    across segments): it passes through literally, and the rest of
    the segment still converts. If a string holds marker runs and
    no convertible span at all, it is flagged as an editorial call.
  * A lone opener left unclosed at the segment end (one half of a
    span split across segments) is put back as printed; the rest
    of the segment still converts.
  * Anything the stack cannot account for exactly — a run of 4+,
    crossed `*`/`**` nesting (an italic closer falling outside its
    bold span with no shared closing run), a multi-span stack left
    open — leaves the string byte-identical and FLAGGED in the
    report. Those are editorial calls, not converter business.

APPARATUS PROTECTIONS (English italics layer; masked before the
pass, restored after, so their stars never pair):
  * `{{...}}` Hebrew insertions, as the B'Tuv build protects them;
  * Adir BaMarom's `⟨*…⟩` editorial footnote markers;
  * Gilgulei Neshamos's `(*)` genealogy markers;
  * whitespace-bounded singles — the segment-leading `* `
    paragraph markers (Hashlamah 488, Otzros 61), the spaced
    bracket-label stars (`[Means] * ...`), Hashlamah's spaced
    heading star: a star with whitespace (or the segment edge) on
    both sides is a mark, never a delimiter;
  * the «[label] *» frame's star;
  * a post-citation star (`(..., fol. 75a)*`) when the segment's
    Hebrew sibling carries the mirrored `)*` after its own
    citation — mirrored in both languages, it is apparatus.

PIRKEI HAZMANAH IS EXCLUDED by default (its text mixes the `**lead**`
lead-in convention with subsection-label apparatus like «ב**. that a
pairing parser can misread). It converts only with
--include-hazmanah, after a ruling that its labels are handled.

USAGE
  python3 markup-to-html.py <staged-book-dir | book.json | T*.txt> [...]
      Dry run (default): census + flagged strings, writes nothing.
  python3 markup-to-html.py --apply <path> [...]
      Convert in place; each changed file is first backed up to
      <file>.bak-m2h (an existing .bak-m2h is never overwritten).

book.json is rewritten with the staging serialisation
(json.dumps(..., ensure_ascii=False, indent=1) — verified byte-
identical round-trip), and only the `he`/`en` values of segment
objects are touched. In T*.txt files only the text body of each
`### <id>` block is converted; headers and layout pass through.
"""
import argparse, json, re, sys
from pathlib import Path

RUN = re.compile(r'\*+')
OUT_BLOCK = re.compile(r'^###\s*(\S+)\s*\n(.*?)(?=^###\s|\Z)', re.S | re.M)

PH = '\x01'  # placeholder bracket for protected apparatus; never in source text
PH_TOKEN = re.compile(r'\x01\d+\x02')
HE_SPAN = re.compile(r'\{\{.*?\}\}', re.S)
ANGLE_MARK = re.compile(r'⟨\*[^⟩]*⟩')          # Adir ⟨*⟩ / ⟨*12⟩ markers
PAREN_MARK = re.compile(r'\(\*\)')             # Gilgulei (*) markers
LABEL_STAR = re.compile(r'(?<=\] )\*(?=»)')    # «[label] *» frame
CITE_STAR = re.compile(r'(?<=\))\*(?=[,.;:!?\)»\s]|$)')
CITE_STAR_HE = re.compile(r'\)\*(?=[,.;:!?\)»\s]|$)')
HEADING = re.compile(r'\S+ ?')                 # one token + optional space


class Flag(Exception):
    """The string's markers do not parse cleanly; leave it alone."""


def _protect_en(s, sibling_he):
    """Mask English apparatus so its stars never pair. Returns
    (masked_string, spans); each masked span is replaced by a unique
    indexed placeholder token, restored by _restore."""
    spans = []

    def stash(m):
        spans.append(m.group(0))
        return f'\x01{len(spans) - 1}\x02'

    def stash_star(m):
        spans.append('*')
        return f'\x01{len(spans) - 1}\x02'

    s = HE_SPAN.sub(stash, s)
    s = ANGLE_MARK.sub(stash, s)
    s = PAREN_MARK.sub(stash, s)
    s = LABEL_STAR.sub(stash_star, s)
    if sibling_he and CITE_STAR_HE.search(sibling_he):
        s = CITE_STAR.sub(stash_star, s)
    # whitespace-bounded singles: paragraph / label / heading marks
    out, last = [], 0
    for m in RUN.finditer(s):
        if len(m.group()) != 1:
            continue
        prev = s[m.start() - 1] if m.start() else None
        nxt = s[m.end()] if m.end() < len(s) else None
        if (prev is None or prev.isspace()) and (nxt is None or nxt.isspace()):
            out.append(s[last:m.start()])
            out.append(stash_star(m))
            last = m.end()
    if last:
        out.append(s[last:])
        s = ''.join(out)
    return s, spans


def _restore(s, spans):
    def back(m):
        return spans[int(m.group(0)[1:-1])]

    return PH_TOKEN.sub(back, s)


def convert_runs(s, lang):
    """The span-stack pass. Returns (new_s, n_bold, n_bolditalic,
    n_italic). Raises Flag on anything that does not parse exactly."""
    out = []
    stack = []  # [kind, out_idx, open_end, pair_id, pair_i_closed]
    n_b = n_bi = n_it = 0
    marker_runs = 0
    pair_seq = 0
    pos = 0
    for m in RUN.finditer(s):
        start, end, n = m.start(), m.end(), len(m.group())
        out.append(s[pos:start])
        pos = end
        if n >= 4:
            raise Flag(f'asterisk run of {n}')
        prev = s[start - 1] if start else None
        nxt = s[end] if end < len(s) else None
        if n == 1:
            if lang != 'en':
                out.append('*')
            elif stack and stack[-1][0] == 'i':
                entry = stack.pop()
                out.append('</i>')
                n_it += 1
                if entry[3]:
                    for e in stack:
                        if e[0] == 'B3' and e[3] == entry[3]:
                            e[4] = True
            else:
                stack.append(['i', len(out), end, 0, False])
                out.append('<i>')
            continue
        if not stack:
            if nxt is None or nxt.isspace():
                # marker-shaped run: not an opener, passes through
                marker_runs += 1
                out.append('*' * n)
                continue
            if n == 2:
                stack.append(['b', len(out), end, 0, False])
                out.append('<b>')
            else:
                pair_seq += 1
                stack.append(['B3', len(out), end, pair_seq, False])
                out.append('<b>')
                stack.append(['i', len(out), end, pair_seq, False])
                out.append('<i>')
            continue
        # consume the run as closers of the innermost spans, star for star
        remaining, closed = n, []
        while remaining > 0 and stack:
            top = stack[-1]
            cost = 1 if top[0] == 'i' else 2
            if remaining < cost:
                break
            stack.pop()
            out.append('</i>' if top[0] == 'i' else '</b>')
            remaining -= cost
            closed.append(top)
        if not closed:
            raise Flag('mismatched ** / *** pair')
        b3 = next((t for t in closed if t[0] == 'B3'), None)
        for t in closed:
            if t[0] == 'b':
                n_b += 1
            elif t[0] == 'i':
                if not (b3 and t[3] == b3[3]):
                    n_it += 1
        if b3:
            if b3[4] or any(t[0] == 'i' and t[3] == b3[3] for t in closed):
                n_bi += 1
            else:
                n_b += 1
        if remaining == 0:
            continue
        if stack:
            raise Flag('crossed * / ** nesting (italic close outside its bold span)')
        if (remaining == 1 and len(closed) == 1 and closed[0][0] == 'b'
                and not PH_TOKEN.sub('', s[:closed[0][2] - 2])
                and HEADING.fullmatch(s[closed[0][2]:start])):
            # `**Heading *** ...`: the third star is the heading's own
            out.append('*')
            continue
        raise Flag('mismatched ** / *** pair')
    out.append(s[pos:])
    if stack:
        if len(stack) == 1 and stack[0][0] in ('b', 'i'):
            entry = stack[0]
            out[entry[1]] = '**' if entry[0] == 'b' else '*'
            if (entry[0] == 'b' and n_b + n_bi + n_it == 0
                    and entry[2] - 2 > 0 and s[entry[2] - 3].isalnum()):
                raise Flag('** footnote marker (follows a word), not a span')
        else:
            raise Flag('unbalanced ** (opener without closer)')
    if marker_runs and n_b + n_bi + n_it == 0:
        raise Flag('asterisk marker run(s), no convertible span — left as printed')
    return ''.join(out), n_b, n_bi, n_it


def convert_text(s, lang, seg_id, report, sibling=None):
    if '*' not in s:
        return s
    if PH in s:
        report['flagged'].append((seg_id, lang, 'placeholder collision', s[:80]))
        return s
    spans, work = [], s
    if lang == 'en':
        work, spans = _protect_en(s, sibling)
    try:
        s2, n_b, n_bi, n_it = convert_runs(work, lang)
    except Flag as f:
        report['flagged'].append((seg_id, lang, str(f), s[:80]))
        return s
    if spans:
        s2 = _restore(s2, spans)
    report['bold'] += n_b
    report['bolditalic'] += n_bi
    report['italic'] += n_it
    if s2 != s:
        report['strings'] += 1
    return s2


def process_book_json(path, report):
    book = json.loads(path.read_text(encoding='utf-8'))
    title = book.get('title_en', '') if isinstance(book, dict) else ''

    def walk(o):
        if isinstance(o, dict):
            seg_id = o.get('id', '?')
            he0 = o.get('he') if isinstance(o.get('he'), str) else None
            en0 = o.get('en') if isinstance(o.get('en'), str) else None
            if he0 is not None:
                o['he'] = convert_text(he0, 'he', seg_id, report)
            if en0 is not None:
                o['en'] = convert_text(en0, 'en', seg_id, report, sibling=he0)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(book)
    return book, title


def _sibling_he(txt_path):
    """id -> Hebrew text, from the book.json staged beside a T*.txt
    file (same .bak-* generation as the txt when there is one), so
    the English italics layer can mirror-check citation stars."""
    name = txt_path.name
    suffix = name[name.index('.bak-'):] if '.bak-' in name else ''
    for base in (txt_path.parent.parent, txt_path.parent):
        for cand in (base / ('book.json' + suffix), base / 'book.json'):
            if not cand.is_file():
                continue
            try:
                book = json.loads(cand.read_text(encoding='utf-8'))
            except Exception:
                return {}
            out = {}

            def walk(o):
                if isinstance(o, dict):
                    if isinstance(o.get('id'), str) and isinstance(o.get('he'), str):
                        out[o['id']] = o['he']
                    for v in o.values():
                        walk(v)
                elif isinstance(o, list):
                    for v in o:
                        walk(v)

            walk(book)
            return out
    return {}


def process_txt(path, report):
    text = path.read_text(encoding='utf-8')
    he_map = _sibling_he(path)

    def repl(m):
        body = convert_text(m.group(2), 'en', m.group(1), report,
                            sibling=he_map.get(m.group(1)))
        return m.group(0)[: m.start(2) - m.start(0)] + body + m.group(0)[m.end(2) - m.start(0):]

    return OUT_BLOCK.sub(repl, text)


def main():
    ap = argparse.ArgumentParser(description='Convert pipeline asterisk markup to HTML in staged book files.')
    ap.add_argument('paths', nargs='+', help='staged book dir(s), book.json file(s), or T*.txt file(s)')
    ap.add_argument('--apply', action='store_true', help='write changes (default is a dry-run census)')
    ap.add_argument('--include-hazmanah', action='store_true',
                    help='allow Pirkei Hazmanah (excluded by default — see docstring)')
    args = ap.parse_args()

    files = []  # (path, kind)
    for raw in args.paths:
        p = Path(raw)
        if p.is_dir():
            if (p / 'book.json').exists():
                files.append((p / 'book.json', 'json'))
            files += [(t, 'txt') for t in sorted(p.rglob('T*.txt'))]
        elif p.suffix == '.json':
            files.append((p, 'json'))
        elif p.suffix == '.txt':
            files.append((p, 'txt'))
        else:
            print(f'skip (not a book dir / json / txt): {p}')
    if not files:
        print('nothing to process'); return 2

    grand = {'bold': 0, 'bolditalic': 0, 'italic': 0, 'strings': 0, 'flagged': []}
    for path, kind in files:
        report = {'bold': 0, 'bolditalic': 0, 'italic': 0, 'strings': 0, 'flagged': []}
        if kind == 'json':
            new_obj, title = process_book_json(path, report)
            if 'hazmanah' in (title + str(path)).lower() and not args.include_hazmanah:
                print(f'SKIP (Pirkei Hazmanah is excluded by default): {path}')
                continue
            new_text = json.dumps(new_obj, ensure_ascii=False, indent=1)
        else:
            new_text = process_txt(path, report)
            title = ''
        changed = new_text != path.read_text(encoding='utf-8')
        print(f'{path}: {report["strings"]} strings changed — '
              f'{report["bold"]} bold, {report["bolditalic"]} bold-italic, {report["italic"]} italic spans; '
              f'{len(report["flagged"])} flagged')
        for seg_id, lang, why, sample in report['flagged']:
            print(f'  FLAG {seg_id} [{lang}] {why}: {sample!r}')
        for k in ('bold', 'bolditalic', 'italic', 'strings'):
            grand[k] += report[k]
        grand['flagged'] += report['flagged']
        if args.apply and changed:
            bak = path.with_suffix(path.suffix + '.bak-m2h')
            if not bak.exists():
                bak.write_bytes(path.read_bytes())
            path.write_text(new_text, encoding='utf-8')
            print(f'  applied (backup: {bak.name})')
    print(f'TOTAL: {grand["strings"]} strings — {grand["bold"]} bold, '
          f'{grand["bolditalic"]} bold-italic, {grand["italic"]} italic; '
          f'{len(grand["flagged"])} flagged strings left untouched')
    return 0


if __name__ == '__main__':
    sys.exit(main())
