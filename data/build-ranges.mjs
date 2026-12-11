#!/usr/bin/env node
// Otzar parashah-ranges builder — companion to data/generate-schedule.py.
//
// Computes the weekly reading ranges shown by the sidebar's
// composed Learning Schedules module (overrides/NavSidebar.jsx,
// owner rulings 2026-11-11 19:45 + 19:46: the readings show as
// plain UNLINKED text, e.g. "Weekly Torah Portion: Toldot" /
// "Genesis 25:19-28:9" / "Haftarah: Malachi 1:1-2:7").
//
// Why a static table: the spans cannot be produced from the
// calendar rows' data — upstream's calendar builders derive every
// string they print from a locally-resolving model.Ref(), and no
// Genesis/Malachi Index exists in this instance (nor may one be
// fabricated — OVERRIDES.md §8). So the spans are computed here,
// once, from the same class of computed calendar sources already
// in use for the schedule itself: the reading tables in
// @hebcal/leyning (with @hebcal/core for dates and Hebrew
// numerals). Computed tables, NOT Sefaria data — the standing
// data rule (no Sefaria corpus/calendar data in the instance).
//
// Input:  parashah-dates.json — [{date: "YYYY-MM-DD", parasha}]
//         written by generate-schedule.py run with
//         OTZAR_RANGES_ONLY=1 (the exact row set loaded in the
//         parshiot collection; no database writes in that mode).
// Output: overrides/parashah-ranges.json —
//   byName: portion name -> {parshaHe, torah, torahHe,
//           haftarah, haftarahHe} (the portion's regular week;
//           the Torah span is constant per portion; the haftarah
//           is the modal — regular — one)
//   byDate: sparse map, Shabbat date -> {p, h: [haftarah,
//           haftarahHe]} ONLY for dates whose haftarah differs
//           from the portion's regular one (special weeks:
//           Shekalim, Zakhor, Parah, HaChodesh, HaGadol,
//           Rosh Chodesh / Chanukah substitutions, ...). The
//           wrapper applies it only when the entry's portion
//           matches the displayed one.
//
// Hebrew forms: book names from the table below; chapter/verse
// numerals via @hebcal/core's gematriya (same rendering class as
// upstream's encode_hebrew_numeral — asserted below); the
// portion's Hebrew name is leyning's, with vowel points stripped
// (interface Hebrew elsewhere in the layer is unpointed).
//
// Usage (needs a node with the packages installed — the ranges
// work directory on the VPS uses the playwright image):
//   npm install @hebcal/leyning @hebcal/core
//   node build-ranges.mjs <parashah-dates.json> <parashah-ranges.json>
//
// Validations are hard failures (throw), by design: this week's
// row (2026-11-14, in the current horizon) must come out exactly
// Toldot / Genesis 25:19-28:9 / Malachi 1:1-2:7 — the owner's
// stated format — and every book leyning names must have a
// Hebrew name below.

import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import { HDate, gematriya } from '@hebcal/core';
import { getLeyningOnDate } from '@hebcal/leyning';

const [datesPath, outPath] = process.argv.slice(2);
if (!datesPath || !outPath) {
  console.error('usage: node build-ranges.mjs <parashah-dates.json> <parashah-ranges.json>');
  process.exit(2);
}

// Hebrew book names (unpointed), keyed by leyning's `k` values.
const BOOK_HE = {
  Genesis: 'בראשית', Exodus: 'שמות', Leviticus: 'ויקרא',
  Numbers: 'במדבר', Deuteronomy: 'דברים',
  Joshua: 'יהושע', Judges: 'שופטים',
  'I Samuel': 'שמואל א׳', 'II Samuel': 'שמואל ב׳',
  'I Kings': 'מלכים א׳', 'II Kings': 'מלכים ב׳',
  Isaiah: 'ישעיהו', Jeremiah: 'ירמיהו', Ezekiel: 'יחזקאל',
  Hosea: 'הושע', Joel: 'יואל', Amos: 'עמוס', Obadiah: 'עובדיה',
  Jonah: 'יונה', Micah: 'מיכה', Nahum: 'נחום', Habakkuk: 'חבקוק',
  Zephaniah: 'צפניה', Haggai: 'חגי', Zechariah: 'זכריה',
  Malachi: 'מלאכי', Psalms: 'תהלים',
  'Song of Songs': 'שיר השירים', Ecclesiastes: 'קהלת',
  Esther: 'אסתר', Daniel: 'דניאל', Ezra: 'עזרא', Nehemiah: 'נחמיה',
};

// gematriya sanity — the exact rendering class the daf labels
// already carry (נ״ד for 54 etc.).
for (const [n, want] of [[2, 'ב׳'], [9, 'ט׳'], [15, 'ט״ו'], [16, 'ט״ז'], [54, 'נ״ד']]) {
  const got = gematriya(n);
  if (got !== want) throw new Error(`gematriya(${n}) = ${got}, expected ${want}`);
}

// Strip vowel points/cantillation (U+0591–U+05C7) except the
// maqaf (U+05BE), the joiner in doubled-portion names.
const stripNikkud = (s) => s.replace(/[\u0591-\u05BD\u05BF-\u05C7]/g, '');
const heNum = (cv) => cv.split(':').map((p) => gematriya(parseInt(p, 10))).join(':');
const heRef = (k, b, e) => {
  const book = BOOK_HE[k];
  if (!book) throw new Error(`no Hebrew book name mapped for leyning book "${k}"`);
  return `${book} ${heNum(b)}-${heNum(e)}`;
};
// A haftarah may come in several parts (ley.haft is then an
// array, and ley.haftara reads e.g. "Isaiah 27:6-28:13,
// 29:22-23"): mirror that shape — a repeated book is named once.
const heHaft = (haft) => {
  const parts = Array.isArray(haft) ? haft : [haft];
  return parts
    .map((p, i) => (i > 0 && p.k === parts[i - 1].k
      ? `${heNum(p.b)}-${heNum(p.e)}`
      : heRef(p.k, p.b, p.e)))
    .join(', ');
};

const pkgVersion = (name) => {
  let dir = path.dirname(fileURLToPath(import.meta.resolve(name)));
  while (dir !== path.dirname(dir)) {
    const manifest = path.join(dir, 'package.json');
    if (fs.existsSync(manifest)) {
      const pkg = JSON.parse(fs.readFileSync(manifest, 'utf8'));
      if (pkg.name === name) return pkg.version;
    }
    dir = path.dirname(dir);
  }
  throw new Error('Package metadata missing for ' + name);
};

// Leyning compresses a same-chapter span ("Obadiah 1:1-21");
// the displayed form is always the full one ("Obadiah
// 1:1-1:21"), matching the owner's exemplar ("Malachi
// 1:1-2:7"). Applies to a whole string or to the trailing
// part of a multi-part string ("..., 29:22-23" -> "...,
// 29:22-29:23"); earlier parts keep leyning's form.
const normSpan = (s) => {
  const m = s.match(/^(.+?) (\d+):(\d+)-(\d+)$/);
  return m ? `${m[1]} ${m[2]}:${m[3]}-${m[2]}:${m[4]}` : s;
};

const dates = JSON.parse(fs.readFileSync(datesPath, 'utf8'));
const anomalies = [];
const perDate = new Map();

for (const { date, parasha } of dates) {
  const [y, m, d] = date.split('-').map(Number);
  const ley = getLeyningOnDate(new HDate(new Date(y, m - 1, d)), false);
  if (!ley || !ley.summary || !ley.fullkriyah || !ley.fullkriyah['1']) {
    throw new Error(`no leyning for row date ${date} (${parasha})`);
  }
  const fk = ley.fullkriyah;
  // The portion's own span: the run of aliyot starting at the
  // first that stay in the first aliyah's book. On special-scroll
  // weeks (Rosh Chodesh, the four parshiyot) later aliyot come
  // from another scroll and the portion's reading ends earlier —
  // and leyning's summary appends those extra readings after a
  // ";" (e.g. Miketz on Rosh Chodesh Chanukah: "Genesis
  // 41:1-44:17; Numbers 28:9-15; ..."). The displayed span is
  // the portion's own, per the owner's format; cross-checked
  // against the summary's head segment for every date.
  const first = fk['1'];
  let last = first;
  for (const n of ['2', '3', '4', '5', '6', '7']) {
    const a = fk[n];
    if (!a || a.k !== first.k) break;
    last = a;
  }
  const fromParts = `${first.k} ${first.b}-${last.e}`;
  // The summary's first reading is the portion itself; special
  // readings follow after ";" — or after "," when they are in
  // the same book (Shekalim's Exodus 30:11-16 after Vayakhel:
  // "Exodus 35:1-38:20, 30:11-16"). Leyning compresses a
  // same-chapter span ("Deuteronomy 32:1-52"); normSpan (above)
  // expands before comparing — our displayed form is always
  // the full one.
  const summaryHead = normSpan(ley.summary.split(/[;,]/)[0].trim());
  if (summaryHead !== fromParts) {
    throw new Error(`${date} ${parasha}: summary head "${summaryHead}" != contiguous span "${fromParts}"`);
  }
  if (/[;,]/.test(ley.summary)) {
    anomalies.push(`${date} ${parasha}: summary "${ley.summary}" (portion span: "${fromParts}")`);
  }
  perDate.set(date, {
    parsha: parasha,
    parshaHe: stripNikkud(ley.name.he),
    torah: fromParts,
    torahHe: heRef(first.k, first.b, last.e),
    haftarah: ley.haftara ? normSpan(ley.haftara) : null,
    haftarahHe: ley.haft ? heHaft(ley.haft) : null,
  });
}

// The owner's week, asserted verbatim when inside the horizon.
const thisWeek = perDate.get('2026-11-14');
if (thisWeek) {
  const ok = thisWeek.parsha === 'Toldot'
    && thisWeek.torah === 'Genesis 25:19-28:9'
    && thisWeek.haftarah === 'Malachi 1:1-2:7';
  if (!ok) throw new Error(`owner's week mismatch: ${JSON.stringify(thisWeek)}`);
}

// byName: Torah span + Hebrew name must be constant per portion;
// the regular haftarah is the modal one.
const groups = new Map();
for (const entry of perDate.values()) {
  if (!groups.has(entry.parsha)) groups.set(entry.parsha, []);
  groups.get(entry.parsha).push(entry);
}
const byName = {};
for (const [name, entries] of groups) {
  const first = entries[0];
  for (const e of entries) {
    if (e.torah !== first.torah || e.parshaHe !== first.parshaHe) {
      throw new Error(`portion ${name}: non-constant torah/hebrew name across the horizon`);
    }
  }
  const counts = new Map();
  for (const e of entries) counts.set(e.haftarah, (counts.get(e.haftarah) || 0) + 1);
  const modal = [...counts.entries()].sort((a, b) => b[1] - a[1])[0][0];
  const modalEntry = entries.find((e) => e.haftarah === modal);
  byName[name] = {
    parshaHe: first.parshaHe,
    torah: first.torah,
    torahHe: first.torahHe,
    haftarah: modal,
    haftarahHe: modalEntry.haftarahHe,
  };
}

// byDate: only the special-haftarah weeks.
const byDate = {};
const specialWeeks = [];
for (const [date, entry] of perDate) {
  if (entry.haftarah !== byName[entry.parsha].haftarah) {
    byDate[date] = { p: entry.parsha, h: [entry.haftarah, entry.haftarahHe] };
    specialWeeks.push(`${date} ${entry.parsha}: ${byName[entry.parsha].haftarah} -> ${entry.haftarah}`);
  }
}

const out = {
  _about: 'Weekly reading ranges for the sidebar schedules module. '
    + 'Computed from @hebcal/leyning reading tables — see data/build-ranges.mjs. '
    + 'byName = regular week per portion; byDate = special-haftarah weeks only.',
  _sources: `@hebcal/leyning@${pkgVersion('@hebcal/leyning')}, @hebcal/core@${pkgVersion('@hebcal/core')}; dates+names from data/generate-schedule.py (pyluach)`,
  byName,
  byDate,
};
fs.writeFileSync(outPath, JSON.stringify(out));
console.log(`wrote ${outPath}: ${perDate.size} dates, ${Object.keys(byName).length} portions, ${specialWeeks.length} special-haftarah weeks`);
console.log('doubled portions:', Object.keys(byName).filter((n) => n.includes('-')).join(', ') || '(none)');
console.log('special weeks (first 12):');
for (const s of specialWeeks.slice(0, 12)) console.log('  ' + s);
if (anomalies.length) {
  console.log(`weeks where leyning's summary adds a special maftir (${anomalies.length}):`);
  for (const a of anomalies.slice(0, 12)) console.log('  ' + a);
} else {
  console.log('summary == aliyot 1-7 span for every date');
}
