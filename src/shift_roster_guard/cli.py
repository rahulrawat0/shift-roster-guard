"""Command-line interface for shift-roster-guard."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import check_text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shift-roster-guard",
        description="Validate a shift roster CSV: overlaps, short rest, "
                    "consecutive days, long shifts, weekly hours, coverage.")
    parser.add_argument("file", help="roster CSV with header employee,date,start,end")
    parser.add_argument("--min-rest-hours", type=float, default=11.0,
                        help="minimum rest between shifts (default 11, 0 disables)")
    parser.add_argument("--max-consecutive-days", type=int, default=6,
                        help="max working days in a row (default 6, 0 disables)")
    parser.add_argument("--max-shift-hours", type=float, default=12.0,
                        help="warn on shifts longer than this (default 12, 0 disables)")
    parser.add_argument("--max-weekly-hours", type=float, default=48.0,
                        help="warn over this many hours per ISO week (default 48, 0 disables)")
    parser.add_argument("--min-per-day", type=int, default=0,
                        help="warn when fewer than N employees are rostered on a date")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--strict", action="store_true",
                        help="treat warnings as failures (exit 1)")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    path = Path(args.file)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        print(f"error: cannot read {path}: {exc.strerror or exc}", file=sys.stderr)
        return 2

    report = check_text(
        text,
        min_rest_hours=args.min_rest_hours,
        max_consecutive_days=args.max_consecutive_days,
        max_shift_hours=args.max_shift_hours,
        max_weekly_hours=args.max_weekly_hours,
        min_per_day=args.min_per_day,
    )

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        for issue in report.issues:
            where = issue.employee or "-"
            when = issue.day or "-"
            print(f"{issue.severity.upper():7} [{issue.code}] {where} {when}: {issue.message}")
        if report.issues:
            print()
        print(f"{len(report.employees)} employee(s), {len(report.shifts)} shift(s), "
              f"{report.total_hours:g} scheduled hour(s): "
              f"{len(report.errors)} error(s), {len(report.warnings)} warning(s).")
        if not report.issues:
            print("Roster OK — no problems found.")

    if report.errors or (args.strict and report.warnings):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
