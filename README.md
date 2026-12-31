# shift-roster-guard

**Night shift khatam hue 3 ghante hue, aur bande ko subah phir bula liya? Roster publish karne se pehle ye tool chala lo.**

`shift-roster-guard` checks a shift roster CSV before you publish it and
reports the mistakes that hurt people and break coverage: overlapping
shifts, too little rest between shifts, working days with no weekly off,
very long shifts, heavy weeks, duplicate rows, and dates with too few
people rostered. Fully offline, zero dependencies, Python 3.10+. It only
reads your CSV — it never edits it, and nothing leaves your machine.

## Install

```bash
pip install git+https://github.com/rahulrawat0/shift-roster-guard
```

Or run it without installing:

```bash
git clone https://github.com/rahulrawat0/shift-roster-guard
cd shift-roster-guard
PYTHONPATH=src python -m shift_roster_guard examples/good-roster.csv
```

## Your roster format

One row per shift. Overnight shifts just work — if the end time is earlier
than the start time, the shift ends the next morning.

```csv
employee,date,start,end
Asha,2027-01-04,09:00,17:00
Ravi,2027-01-04,22:00,06:00
```

Header aliases `name`/`agent`, `start_time`, `end_time` are accepted, dates
may be `YYYY-MM-DD`, `DD-MM-YYYY` or `DD/MM/YYYY`, and times may be 24-hour
(`17:00`) or 12-hour (`5:00 PM`).

## Use

```bash
shift-roster-guard roster.csv                  # default rules
shift-roster-guard --min-per-day 4 roster.csv  # also check coverage
shift-roster-guard --min-rest-hours 12 roster.csv
shift-roster-guard --json roster.csv           # machine-readable, for scripts
shift-roster-guard --strict roster.csv         # warnings also fail
srg roster.csv                                 # short alias
```

On the bundled good roster:

```text
$ shift-roster-guard examples/good-roster.csv
2 employee(s), 10 shift(s), 80 scheduled hour(s): 0 error(s), 0 warning(s).
Roster OK — no problems found.
```

On the bundled bad roster (Asha gets no weekly off, Ravi gets 3 hours of
rest after a night shift, Meena is double-booked):

```text
$ shift-roster-guard examples/bad-roster.csv
WARNING [WEEKLY_HOURS] Asha -: 56.0h scheduled in ISO week 2027-W01, over the 48h limit.
ERROR   [DUPLICATE] Meena 2027-01-04: Duplicate shift 09:00-17:00 on 2027-01-04.
ERROR   [OVERLAP] Meena 2027-01-04: Shift starting 2027-01-04 16:00 overlaps the previous shift ending 2027-01-04 17:00.
ERROR   [SHORT_REST] Ravi 2027-01-05: Only 3.0h rest before the shift on 2027-01-05 (minimum 11h). Previous shift ended 2027-01-05 06:00.
WARNING [LONG_SHIFT] Meena 2027-01-06: Shift is 14.0h, over the 12h limit.
ERROR   [CONSECUTIVE_DAYS] Asha 2027-01-10: 7 working days in a row since 2027-01-04 (limit 6) — no weekly off.

3 employee(s), 12 shift(s), 98 scheduled hour(s): 4 error(s), 2 warning(s).
```

## Rules (all configurable, `0` disables a rule)

| Flag | Default | Level | Meaning |
|---|---|---|---|
| `--min-rest-hours` | `11` | error | Minimum rest between two shifts of the same person |
| `--max-consecutive-days` | `6` | error | Working days in a row before a weekly off is due |
| `--max-shift-hours` | `12` | warning | Single-shift length worth a second look |
| `--max-weekly-hours` | `48` | warning | Scheduled hours per ISO week |
| `--min-per-day` | off | warning | Minimum employees rostered on each date in the file |

Always checked: overlapping shifts, duplicate rows, zero-length shifts,
unparseable dates/times, and missing columns.

## Exit codes

| Code | Meaning |
|---|---|
| `0` | No errors (warnings allowed, unless `--strict`) |
| `1` | Errors found, or warnings with `--strict` |
| `2` | File could not be read |

## Hinglish mein samjho

Roster Excel/CSV mein banta hai, galti wahin chhupti hai — kisi ko 7 din
lagatar duty, kisi ko night ke baad subah ki shift, kisi ki do shift ek hi
time par. Ye tool publish karne se pehle poori file scan karke har problem
naam aur date ke saath bata deta hai. Rules apni policy ke hisaab se badal
sakte ho, koi rule band karna ho to `0` de do. Tool sirf padhta hai, file
badalta nahi, aur internet bilkul use nahi karta.

## Honest limits

- This is a checker, not legal advice. Rest, weekly-off and hours rules
  differ by country, state and industry — set the flags to your policy and
  your local law, and treat the defaults as sensible starting points only.
- It checks the shifts in the file. Leave, holidays, skills, breaks inside
  a shift, and time zones are not modelled; split shifts are checked as
  separate rows (rest between them counts, so a short split break may flag).
- Weekly hours use ISO weeks (Monday–Sunday) based on the shift start date.

## Tests

```bash
python -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
