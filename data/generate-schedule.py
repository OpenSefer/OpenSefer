"""Otzar learning-schedule generator — OUR schedule data for the pinned
Sefaria instance (sites.otzar). Nothing in the output is copied from
Sefaria's data dump or corpus:

- Weekly portion rows are COMPUTED from the Hebrew calendar with
  pyluach (diaspora rules). Portion assignment was cross-validated
  against a second, independent engine (@hebcal/core) for all 1,052
  Shabbatot from 2026-11-14 through 2047-01-09: zero disagreements
  (2026-11-11, see LIVE-VERIFICATION.md Addendum 3).
- The daily cycle walks OUR OWN text — Tomer Devorah, the only book
  this instance hosts — one segment per day in order, repeating
  (264 segments; chapter lengths are read live from the loaded
  version in Mongo, never hardcoded).

Why the rows look the way they do (sefaria/utils/calendars.py @ pin
a2179543, NavSidebar.jsx LearningSchedules):

- The library sidebar reads exactly two of today's calendar items:
  title "Parashat Hashavua" (satisfied by the `parshiot` collection)
  and title "Daf Yomi" (satisfied only by the `dafyomi` collection).
  HaftarotLinks renders a list and is safe empty. No other daily
  collection is read by the sidebar at all.
- Parashah matcher: the NEXT row with date >= today (truncated to
  midnight), diaspora in [audience, null] — so rows omit `diaspora`
  (matches both audiences) and one row per Shabbat covers its week.
  Festival Shabbatot get NO row (there is no regular portion);
  the matcher then points at the following week's portion, exactly
  as upstream's own data behaves.
- Daf matcher: exact string equality with today's date ("M/D/YYYY").
  A single row can never "span forever" — but pre-generating every
  day through the horizon is the same set-and-forget effect.

DAF SLOT — state after two user rulings (2026-11-11, supersedes the
original label-honesty gate below in the git history):

- The user first ruled "load the daily cycle into the Daf Yomi slot",
  then, told the real daf might be computable locally, asked for
  the REAL Daf Yomi — and when the Ref problem (below) was put to
  him, ruled: "Let's render it anyway. Chances are we'll hide that
  section with CSS."
- So this script now ALSO generates the real Daf Yomi schedule,
  computed locally (no Sefaria data): a fixed public cycle —
  tractate order + dapim counts + the 2020-01-05 cycle anchor
  (Berakhot 2; one cycle = 2,711 days). The computation was
  cross-validated against @hebcal/learning's DafYomi for ALL 7,356
  days of the horizon: zero disagreements (2026-11-11, Addendum 4).
- A plain run loads the real rows into `dafyomi` (tagged
  otzar_kind="real_daf"). BUT on this instance they are dropped
  server-side: calendars.daf_yomi() builds model.Ref(row["daf"]),
  and with no Talmud Index records here that raises
  sefaria.system.exceptions.InputError ("Could not find title in
  reference"), which the builder's @graceful_exception turns into
  []. The item never reaches the API, so /texts still crashes.
  The real rows are loaded anyway per the ruling — they are the
  correct schedule, they cost nothing, and they start working
  the day this instance hosts the Talmud.
- OTZAR_LOAD_DAILY=1 is the pre-authorized fallback that makes
  /texts render TODAY: dafyomi then carries the Tomer Devorah
  daily cycle INSTEAD (all otzar_schedule rows in dafyomi are
  replaced; the real rows remain regenerable by any plain run,
  and the Tomer rows persist in `otzar_daily_schedule`). What
  renders in the slot is a "Tomer Devorah <ch>:<seg>" link under
  the hardcoded "Daf Yomi" heading — the mislabel the user
  accepted, expecting to hide the section via theme CSS.
- The two modes are mutually exclusive per run and each fully
  owns `dafyomi` (marker-scoped rebuild), so re-running in the
  other mode cleanly swaps the slot's contents.
- DISPLAY LABELS (user rulings 2026-11-11 19:33 + 19:35 —
  supersedes the "Tomer Devorah <ch>:<seg>" label state above
  and Addendum 4's option (ii) "not chosen" status): every
  daily-cycle row also carries `displayValue` — the REAL daf
  for that date, en + he — which the builder honours over the
  Ref-derived label (calendars.py `daf_yomi()` reads the row's
  `displayValue` first). The link still comes from the row's
  `daf` Ref (the day's Tomer Devorah segment): the builder
  sets `url = rf.url()` unconditionally — there is NO
  row-level url-less form (an unresolvable Ref drops the
  whole item), and the sidebar's DafLink always renders an
  anchor. Per the 19:35 ruling the entry is therefore
  de-linked in the theme instead: static/otzar/otzar.css renders
  the daf anchor as a plain label (pointer-events: none,
  inherited colour, no underline), scoped to the Daf Yomi
  readingsSection only — the portion link in the same module
  stays a working link.

Run it (web container, after a one-time `pip install pyluach`):
    python manage.py shell < /app/otzar-data/generate-schedule.py
Knobs (env): OTZAR_SCHEDULE_END_YEAR (default 2046),
OTZAR_LOAD_DAILY=1 for the fallback mode described above
(off by default).

READING RANGES (user rulings 2026-11-11 19:45 + 19:46): the
sidebar's Learning Schedules module is no longer upstream's
component — the NavSidebar wrapper replaces it with a composed
module that shows the weekly readings as plain UNLINKED text
("Weekly Torah Portion: Toldot" / the Torah span / the Haftarah
span / the Daf Yomi label). The span strings cannot come from
the calendar builders (they derive every printed string from a
locally-resolving Ref — see the wart below), so they are
computed from @hebcal/leyning's tables (computed calendar data,
not Sefaria data) into `overrides/parashah-ranges.json`, keyed
by portion name with a sparse by-date override map for
special-haftarah weeks. Pipeline: run this script with
OTZAR_RANGES_ONLY=1 (writes parashah-dates.json — the row set's
dates + portion names — and makes NO database writes), then run
data/build-ranges.mjs (see its header). Re-run both whenever the
schedule horizon changes.

Known wart, flagged not hidden: a parshiot row's `ref` must resolve
against a local Index, and the only book we host is Tomer Devorah,
so the portion's sidebar link points at "Tomer Devorah 1" (the link
text IS the ref, so it is honestly labelled; the portion NAME shown
next to it is the true computed name). We host no Torah text for it
to point at.
"""

import datetime
import os

from django.utils import timezone

from sefaria.system.database import db

END_YEAR = int(os.environ.get("OTZAR_SCHEDULE_END_YEAR", "2046"))
LOAD_DAILY = os.environ.get("OTZAR_LOAD_DAILY", "") == "1"
LINK_REF = "Tomer Devorah 1"  # only resolvable ref on this instance

# The 54 portions in canonical order, upstream's English spellings.
# Indices are aligned to pyluach's PARSHIOS order (verified
# position-by-position, 2026-11-11) — pyluach computes WHICH portion
# (by index); the display string is ours to choose.
NAME54 = [
    "Bereshit", "Noach", "Lech Lecha", "Vayera", "Chayei Sara",
    "Toldot", "Vayetzei", "Vayishlach", "Vayeshev", "Miketz",
    "Vayigash", "Vayechi", "Shemot", "Vaera", "Bo",
    "Beshalach", "Yitro", "Mishpatim", "Terumah", "Tetzaveh",
    "Ki Tisa", "Vayakhel", "Pekudei", "Vayikra", "Tzav",
    "Shmini", "Tazria", "Metzora", "Achrei Mot", "Kedoshim",
    "Emor", "Behar", "Bechukotai", "Bamidbar", "Nasso",
    "Beha'alotcha", "Shelach", "Korach", "Chukat", "Balak",
    "Pinchas", "Matot", "Masei", "Devarim", "Vaetchanan",
    "Eikev", "Re'eh", "Shoftim", "Ki Teitzei", "Ki Tavo",
    "Nitzavim", "Vayelech", "Haazinu", "Vezot Haberakhah",
]

today = timezone.localdate()

# ---------------------------------------------------------------- parshiot
from pyluach.dates import GregorianDate
from pyluach import parshios

# First Saturday on/after today, through the last Saturday of
# END_YEAR, plus the first Saturdays of END_YEAR+1 so the matcher
# still has a row in the first week of the new year.
start = today + datetime.timedelta(days=(5 - today.weekday()) % 7)
hard_end = datetime.date(END_YEAR + 1, 1, 9)

rows, skipped_festival = [], 0
d = start
while d <= hard_end:
    heb = GregorianDate(d.year, d.month, d.day).to_heb()
    idx = parshios.getparsha(heb, israel=False) or []
    if not idx:
        skipped_festival += 1
    else:
        rows.append({
            "date": datetime.datetime(d.year, d.month, d.day),
            "parasha": "-".join(NAME54[i] for i in idx),
            "ref": LINK_REF,
            "aliyot": [LINK_REF],
            "haftara": [],
            "otzar_schedule": True,
        })
    d += datetime.timedelta(days=7)

# --------------------------------------------------- ranges-only mode
# OTZAR_RANGES_ONLY=1: write parashah-dates.json (date + portion
# name for every row computed above) and stop BEFORE any database
# write. Consumed by data/build-ranges.mjs — see the docstring's
# READING RANGES paragraph.
if os.environ.get("OTZAR_RANGES_ONLY", "") == "1":
    import json

    dates_out = os.environ.get(
        "OTZAR_DATES_OUT", "/app/otzar-data/parashah-dates.json")
    dates = [{"date": r["date"].date().isoformat(),
              "parasha": r["parasha"]} for r in rows]
    with open(dates_out, "w") as fh:
        json.dump(dates, fh, ensure_ascii=False, indent=1)
    print(f"ranges-only mode: wrote {len(dates)} row dates to "
          f"{dates_out}; no database writes made")
    raise SystemExit(0)

db.parshiot.delete_many({"otzar_schedule": True})
if rows:
    db.parshiot.insert_many(rows)
print(f"parshiot: inserted {len(rows)} rows "
      f"({rows[0]['date'].date()} '{rows[0]['parasha']}' .. "
      f"{rows[-1]['date'].date()} '{rows[-1]['parasha']}'); "
      f"festival Shabbatot skipped (no row): {skipped_festival}")

# ------------------------------------------------------- real Daf Yomi math
# Computed locally from the fixed public cycle — no Sefaria data.
# Anchor: 2020-01-05 = Berakhot 2 (start of the 14th cycle);
# one cycle = 2,711 days, so the 15th cycle begins 2027-06-08.
# Table rows: (name in upstream's English spelling, first daf,
# days in cycle). Day counts are last_daf - first_daf + 1;
# Kinnim/Tamid/Midot share the continuous foliation of their
# printed volume (dapim 23-25 / 26-33 / 34-37). Cross-validated
# against @hebcal/learning for every day of the horizon: 0
# disagreements (see LIVE-VERIFICATION.md Addendum 4).
# This block sits ABOVE the daily-cycle section because the
# daily rows label themselves with the real daf (displayValue).
DAF_TABLE = [
    ("Berakhot", 2, 63), ("Shabbat", 2, 156), ("Eruvin", 2, 104),
    ("Pesachim", 2, 120), ("Shekalim", 2, 21), ("Yoma", 2, 87),
    ("Sukkah", 2, 55), ("Beitzah", 2, 39), ("Rosh Hashanah", 2, 34),
    ("Taanit", 2, 30), ("Megillah", 2, 31), ("Moed Katan", 2, 28),
    ("Chagigah", 2, 26), ("Yevamot", 2, 121), ("Ketubot", 2, 111),
    ("Nedarim", 2, 90), ("Nazir", 2, 65), ("Sotah", 2, 48),
    ("Gittin", 2, 89), ("Kiddushin", 2, 81), ("Bava Kamma", 2, 118),
    ("Bava Metzia", 2, 118), ("Bava Batra", 2, 175),
    ("Sanhedrin", 2, 112), ("Makkot", 2, 23), ("Shevuot", 2, 48),
    ("Avodah Zarah", 2, 75), ("Horayot", 2, 13),
    ("Zevachim", 2, 119), ("Menachot", 2, 109), ("Chullin", 2, 141),
    ("Bekhorot", 2, 60), ("Arakhin", 2, 33), ("Temurah", 2, 33),
    ("Keritot", 2, 27), ("Meilah", 2, 21), ("Kinnim", 23, 3),
    ("Tamid", 26, 8), ("Midot", 34, 4), ("Niddah", 2, 72),
]
DAF_CYCLE_DAYS = sum(c for _, _, c in DAF_TABLE)
assert DAF_CYCLE_DAYS == 2711, DAF_CYCLE_DAYS
DAF_ANCHOR = datetime.date(2020, 1, 5)  # Berakhot 2

# Hebrew tractate names, keyed by the English spellings above
# (the printed Hebrew titles). The numeral comes from upstream's
# own encode_hebrew_numeral, so 15/16 render ט״ו/ט״ז and a
# single-letter numeral takes a geresh (ב׳), as in the probe row
# "בכורות נ״ד" (Addendum 4).
DAF_HE = {
    "Berakhot": "ברכות", "Shabbat": "שבת", "Eruvin": "עירובין",
    "Pesachim": "פסחים", "Shekalim": "שקלים", "Yoma": "יומא",
    "Sukkah": "סוכה", "Beitzah": "ביצה",
    "Rosh Hashanah": "ראש השנה", "Taanit": "תענית",
    "Megillah": "מגילה", "Moed Katan": "מועד קטן",
    "Chagigah": "חגיגה", "Yevamot": "יבמות", "Ketubot": "כתובות",
    "Nedarim": "נדרים", "Nazir": "נזיר", "Sotah": "סוטה",
    "Gittin": "גיטין", "Kiddushin": "קידושין",
    "Bava Kamma": "בבא קמא", "Bava Metzia": "בבא מציעא",
    "Bava Batra": "בבא בתרא", "Sanhedrin": "סנהדרין",
    "Makkot": "מכות", "Shevuot": "שבועות",
    "Avodah Zarah": "עבודה זרה", "Horayot": "הוריות",
    "Zevachim": "זבחים", "Menachot": "מנחות", "Chullin": "חולין",
    "Bekhorot": "בכורות", "Arakhin": "ערכין", "Temurah": "תמורה",
    "Keritot": "כריתות", "Meilah": "מעילה", "Kinnim": "קינים",
    "Tamid": "תמיד", "Midot": "מדות", "Niddah": "נידה",
}


def _daf_parts(d):
    off = (d - DAF_ANCHOR).days % DAF_CYCLE_DAYS
    for name, first, count in DAF_TABLE:
        if off < count:
            return name, first + off
        off -= count
    raise AssertionError("unreachable")


def daf_yomi_for_date(d):
    name, daf_no = _daf_parts(d)
    return f"{name} {daf_no}"


def daf_yomi_he_for_date(d):
    from sefaria.utils.hebrew import encode_hebrew_numeral
    name, daf_no = _daf_parts(d)
    return f"{DAF_HE[name]} {encode_hebrew_numeral(daf_no)}"


# ---------------------------------------------------------------- daily cycle
version = db.texts.find_one({"title": "Tomer Devorah", "language": "en"})
lengths = [len(ch) for ch in version["chapter"]]
segment_refs = []
for ch_no, n in enumerate(lengths, start=1):
    segment_refs += [f"Tomer Devorah {ch_no}:{s}" for s in range(1, n + 1)]
print(f"daily cycle: {len(segment_refs)} segments "
      f"(chapter lengths {lengths})")

daily_rows = []
last_day = datetime.date(END_YEAR, 12, 31)
d, i = today, 0
while d <= last_day:
    date_str = d.strftime(" %m/ %d/%Y").replace(" 0", "").replace(" ", "")
    daily_rows.append({
        "date": date_str,
        "daf": segment_refs[i % len(segment_refs)],
        # The sidebar label: the REAL daf for this date (the
        # builder honours a row-level displayValue over the
        # Ref-derived one). The link stays the Tomer segment —
        # see the docstring's DISPLAY LABELS paragraph.
        "displayValue": {
            "en": daf_yomi_for_date(d),
            "he": daf_yomi_he_for_date(d),
        },
        "otzar_schedule": True,
    })
    d += datetime.timedelta(days=1)
    i += 1

db.otzar_daily_schedule.delete_many({"otzar_schedule": True})
db.otzar_daily_schedule.insert_many(daily_rows)
print(f"daily rows generated into holding collection "
      f"'otzar_daily_schedule': {len(daily_rows)} "
      f"({daily_rows[0]['date']} -> {daily_rows[0]['daf']} .. "
      f"{daily_rows[-1]['date']} -> {daily_rows[-1]['daf']})")

# ------------------------------------------------------- real Daf Yomi rows
# (The cycle table + date functions live above the daily-cycle
# section — the daily rows need them for their displayValue
# labels. What follows is only the row generation.)

real_daf_rows = []
d = today
while d <= last_day:
    date_str = d.strftime(" %m/ %d/%Y").replace(" 0", "").replace(" ", "")
    real_daf_rows.append({
        "date": date_str,
        "daf": daf_yomi_for_date(d),
        "otzar_schedule": True,
        "otzar_kind": "real_daf",
    })
    d += datetime.timedelta(days=1)

if LOAD_DAILY:
    print("real daf: skipped in OTZAR_LOAD_DAILY mode (the fallback "
          "owns the dafyomi slot this run — see docstring).")
else:
    # A plain run owns dafyomi exclusively: wipe every row we ever
    # put there (including Tomer-cycle copies from a fallback run;
    # those persist in 'otzar_daily_schedule'), then load real rows.
    db.dafyomi.delete_many({"otzar_schedule": True})
    db.dafyomi.insert_many(real_daf_rows)
    print(f"real daf loaded into 'dafyomi': {len(real_daf_rows)} rows "
          f"({real_daf_rows[0]['date']} -> {real_daf_rows[0]['daf']} .. "
          f"{real_daf_rows[-1]['date']} -> {real_daf_rows[-1]['daf']}). "
          f"NOTE: on this instance the builder drops these items "
          f"(Ref unresolvable — no Talmud Index), so /texts still "
          f"needs the OTZAR_LOAD_DAILY=1 fallback to render.")

if LOAD_DAILY:
    print("WARNING: OTZAR_LOAD_DAILY=1 — FALLBACK mode: replacing "
          "dafyomi's contents with the Tomer Devorah daily cycle. "
          "Each row's displayValue labels it with the REAL daf "
          "for its date (user rulings 2026-11-11 19:33/19:35 — "
          "see docstring); the link still lands on the Tomer "
          "segment and the theme de-links the entry. Real-daf "
          "rows are displaced but regenerable by any plain run.")
    db.dafyomi.delete_many({"otzar_schedule": True})
    db.dafyomi.insert_many([dict(r) for r in daily_rows])
    print(f"dafyomi: inserted {len(daily_rows)} Tomer-cycle rows")
else:
    print("dafyomi: carries the real Daf Yomi rows (dropped "
          "server-side here — Ref mechanism, see docstring). "
          "Re-run with OTZAR_LOAD_DAILY=1 for the fallback that "
          "makes /texts render.")
