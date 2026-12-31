"""Core roster validation logic for shift-roster-guard.

Pure standard library. No network, no file writes: this module only
reads a CSV roster and reports scheduling problems.
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

HEADER_ALIASES = {
    "employee": "employee", "name": "employee", "agent": "employee",
    "staff": "employee", "worker": "employee",
    "date": "date", "day": "date", "shift_date": "date",
    "start": "start", "start_time": "start", "from": "start",
    "end": "end", "end_time": "end", "to": "end",
}
REQUIRED = ("employee", "date", "start", "end")


@dataclass
class Shift:
    employee: str
    day: date
    start: datetime
    end: datetime
    row: int

    @property
    def hours(self) -> float:
        return (self.end - self.start).total_seconds() / 3600


@dataclass
class Issue:
    severity: str  # "error" | "warning"
    code: str
    message: str
    employee: str = ""
    day: str = ""
    row: int = 0

    def to_dict(self) -> dict:
        return {
            "severity": self.severity, "code": self.code,
            "employee": self.employee, "date": self.day,
            "row": self.row, "message": self.message,
        }


@dataclass
class Report:
    shifts: list = field(default_factory=list)
    issues: list = field(default_factory=list)

    @property
    def errors(self) -> list:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def employees(self) -> list:
        return sorted({s.employee for s in self.shifts})

    @property
    def total_hours(self) -> float:
        return round(sum(s.hours for s in self.shifts), 2)

    def to_dict(self) -> dict:
        return {
            "employees": len(self.employees),
            "shifts": len(self.shifts),
            "total_hours": self.total_hours,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "issues": [i.to_dict() for i in self.issues],
        }


def _parse_time(value: str) -> time:
    value = value.strip()
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p"):
        try:
            return datetime.strptime(value.upper(), fmt).time()
        except ValueError:
            continue
    raise ValueError(f"unrecognised time {value!r} (use HH:MM, 24-hour)")


def _parse_date(value: str) -> date:
    value = value.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date {value!r} (use YYYY-MM-DD)")


def parse_roster(text: str) -> Report:
    """Parse CSV text into shifts, collecting row-level parse errors."""
    report = Report()
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        report.issues.append(Issue("error", "EMPTY_FILE", "CSV has no header row."))
        return report
    mapping = {}
    for raw in reader.fieldnames:
        key = HEADER_ALIASES.get((raw or "").strip().lower())
        if key and key not in mapping.values():
            mapping[raw] = key
    missing = [c for c in REQUIRED if c not in mapping.values()]
    if missing:
        report.issues.append(Issue(
            "error", "MISSING_COLUMNS",
            f"Missing required column(s): {', '.join(missing)}. "
            "Expected header: employee,date,start,end"))
        return report

    seen = set()
    for lineno, raw_row in enumerate(reader, start=2):
        row = {mapping[k]: (v or "").strip() for k, v in raw_row.items() if k in mapping}
        if not any(row.values()):
            continue  # blank line
        employee = row["employee"]
        if not employee:
            report.issues.append(Issue("error", "NO_EMPLOYEE",
                                       "Row has no employee name.", row=lineno))
            continue
        try:
            day = _parse_date(row["date"])
            start_t = _parse_time(row["start"])
            end_t = _parse_time(row["end"])
        except ValueError as exc:
            report.issues.append(Issue("error", "BAD_VALUE", str(exc),
                                       employee=employee, row=lineno))
            continue
        if start_t == end_t:
            report.issues.append(Issue(
                "error", "ZERO_LENGTH",
                f"Shift starts and ends at {row['start']} — zero length, "
                "or a full 24 hours? Fix the times.",
                employee=employee, day=day.isoformat(), row=lineno))
            continue
        start = datetime.combine(day, start_t)
        end = datetime.combine(day, end_t)
        if end < start:  # overnight shift, e.g. 22:00 -> 06:00
            end += timedelta(days=1)
        key = (employee, day, start_t, end_t)
        if key in seen:
            report.issues.append(Issue(
                "error", "DUPLICATE",
                f"Duplicate shift {row['start']}-{row['end']} on {day}.",
                employee=employee, day=day.isoformat(), row=lineno))
            continue
        seen.add(key)
        report.shifts.append(Shift(employee, day, start, end, lineno))
    return report


def validate(report: Report, *, min_rest_hours: float = 11.0,
             max_consecutive_days: int = 6, max_shift_hours: float = 12.0,
             max_weekly_hours: float = 48.0, min_per_day: int = 0) -> Report:
    """Run scheduling checks over parsed shifts. A limit of 0 disables it."""
    by_employee = defaultdict(list)
    for shift in report.shifts:
        by_employee[shift.employee].append(shift)
        if max_shift_hours and shift.hours > max_shift_hours:
            report.issues.append(Issue(
                "warning", "LONG_SHIFT",
                f"Shift is {shift.hours:.1f}h, over the {max_shift_hours:g}h limit.",
                employee=shift.employee, day=shift.day.isoformat(), row=shift.row))

    for employee, shifts in by_employee.items():
        shifts.sort(key=lambda s: s.start)
        for prev, nxt in zip(shifts, shifts[1:]):
            if nxt.start < prev.end:
                report.issues.append(Issue(
                    "error", "OVERLAP",
                    f"Shift starting {nxt.start:%Y-%m-%d %H:%M} overlaps the "
                    f"previous shift ending {prev.end:%Y-%m-%d %H:%M}.",
                    employee=employee, day=nxt.day.isoformat(), row=nxt.row))
            elif min_rest_hours:
                rest = (nxt.start - prev.end).total_seconds() / 3600
                if rest < min_rest_hours:
                    report.issues.append(Issue(
                        "error", "SHORT_REST",
                        f"Only {rest:.1f}h rest before the shift on {nxt.day} "
                        f"(minimum {min_rest_hours:g}h). Previous shift ended "
                        f"{prev.end:%Y-%m-%d %H:%M}.",
                        employee=employee, day=nxt.day.isoformat(), row=nxt.row))

        if max_consecutive_days:
            days = sorted({s.day for s in shifts})
            streak_start = days[0]
            streak = 1
            for prev_day, day in zip(days, days[1:]):
                if day == prev_day + timedelta(days=1):
                    streak += 1
                    if streak > max_consecutive_days:
                        report.issues.append(Issue(
                            "error", "CONSECUTIVE_DAYS",
                            f"{streak} working days in a row since {streak_start} "
                            f"(limit {max_consecutive_days}) — no weekly off.",
                            employee=employee, day=day.isoformat()))
                else:
                    streak_start, streak = day, 1

        if max_weekly_hours:
            weekly = defaultdict(float)
            for shift in shifts:
                iso = shift.day.isocalendar()
                weekly[(iso[0], iso[1])] += shift.hours
            for (year, week), hours in sorted(weekly.items()):
                if hours > max_weekly_hours:
                    report.issues.append(Issue(
                        "warning", "WEEKLY_HOURS",
                        f"{hours:.1f}h scheduled in ISO week {year}-W{week:02d}, "
                        f"over the {max_weekly_hours:g}h limit.",
                        employee=employee))

    if min_per_day:
        per_day = defaultdict(set)
        for shift in report.shifts:
            per_day[shift.day].add(shift.employee)
        for day in sorted(per_day):
            if len(per_day[day]) < min_per_day:
                report.issues.append(Issue(
                    "warning", "LOW_COVERAGE",
                    f"Only {len(per_day[day])} employee(s) rostered on {day}, "
                    f"below the required {min_per_day}.",
                    day=day.isoformat()))

    report.issues.sort(key=lambda i: (i.day, i.employee, i.code, i.row))
    return report


def check_text(text: str, **limits) -> Report:
    return validate(parse_roster(text), **limits)
