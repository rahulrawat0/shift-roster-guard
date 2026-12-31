import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from shift_roster_guard.cli import main
from shift_roster_guard.core import check_text, parse_roster

HEADER = "employee,date,start,end\n"


def codes(report):
    return [i.code for i in report.issues]


class RosterChecks(unittest.TestCase):
    def test_good_roster_is_clean(self):
        report = check_text(HEADER + "Asha,2027-01-04,09:00,17:00\nAsha,2027-01-05,09:00,17:00\n")
        self.assertEqual(report.issues, [])
        self.assertEqual(report.total_hours, 16)
        self.assertEqual(report.employees, ["Asha"])

    def test_overnight_shift_counts_hours_and_rest(self):
        report = check_text(HEADER + "Ravi,2027-01-04,22:00,06:00\nRavi,2027-01-05,22:00,06:00\n")
        self.assertEqual(report.issues, [])
        self.assertEqual(report.total_hours, 16)

    def test_short_rest_after_night_shift(self):
        report = check_text(HEADER + "Ravi,2027-01-04,22:00,06:00\nRavi,2027-01-05,09:00,17:00\n")
        self.assertEqual(codes(report), ["SHORT_REST"])
        self.assertIn("3.0h rest", report.issues[0].message)

    def test_overlap_not_double_reported_as_rest(self):
        report = check_text(HEADER + "Meena,2027-01-04,09:00,17:00\nMeena,2027-01-04,16:00,20:00\n")
        self.assertEqual(codes(report), ["OVERLAP"])

    def test_duplicate_row_flagged_and_counted_once(self):
        report = check_text(HEADER + "Asha,2027-01-04,09:00,17:00\nAsha,2027-01-04,09:00,17:00\n")
        self.assertEqual(codes(report), ["DUPLICATE"])
        self.assertEqual(len(report.shifts), 1)

    def test_seven_consecutive_days_flagged(self):
        rows = "".join(f"Asha,2027-01-{day:02d},09:00,17:00\n" for day in range(4, 11))
        self.assertIn("CONSECUTIVE_DAYS", codes(check_text(HEADER + rows)))

    def test_six_consecutive_days_ok(self):
        rows = "".join(f"Asha,2027-01-{day:02d},09:00,15:00\n" for day in range(4, 10))
        self.assertNotIn("CONSECUTIVE_DAYS", codes(check_text(HEADER + rows)))

    def test_long_shift_and_weekly_hours_are_warnings(self):
        report = check_text(HEADER + "Meena,2027-01-04,06:00,20:00\n")
        self.assertEqual(codes(report), ["LONG_SHIFT"])
        self.assertTrue(report.warnings)
        self.assertFalse(report.errors)
        rows = "".join(f"Asha,2027-01-{day:02d},09:00,18:00\n" for day in range(4, 10))
        self.assertIn("WEEKLY_HOURS", codes(check_text(HEADER + rows)))

    def test_limits_can_be_disabled_or_tuned(self):
        text = HEADER + "Ravi,2027-01-04,22:00,06:00\nRavi,2027-01-05,09:00,17:00\n"
        self.assertEqual(check_text(text, min_rest_hours=0).issues, [])
        self.assertEqual(check_text(text, min_rest_hours=2).issues, [])

    def test_coverage_minimum(self):
        report = check_text(HEADER + "Asha,2027-01-04,09:00,17:00\n", min_per_day=2)
        self.assertEqual(codes(report), ["LOW_COVERAGE"])

    def test_bad_values_and_missing_columns(self):
        self.assertEqual(codes(check_text(HEADER + "Asha,04-13-2027,09:00,17:00\n")), ["BAD_VALUE"])
        self.assertEqual(codes(check_text(HEADER + "Asha,2027-01-04,nine,17:00\n")), ["BAD_VALUE"])
        self.assertEqual(codes(check_text("employee,date,start\nAsha,2027-01-04,09:00\n")),
                         ["MISSING_COLUMNS"])
        self.assertEqual(codes(check_text("")), ["EMPTY_FILE"])

    def test_zero_length_shift_rejected(self):
        self.assertEqual(codes(check_text(HEADER + "Asha,2027-01-04,09:00,09:00\n")),
                         ["ZERO_LENGTH"])

    def test_header_aliases_and_date_formats(self):
        report = check_text("name,date,start_time,end_time\nAsha,04/01/2027,09:00,17:00\n")
        self.assertEqual(report.issues, [])
        self.assertEqual(report.total_hours, 8)
        report = check_text(HEADER + "Asha,2027-01-04,9:00 AM,5:00 PM\n")
        self.assertEqual(report.issues, [])

    def test_blank_lines_ignored(self):
        report = check_text(HEADER + "\nAsha,2027-01-04,09:00,17:00\n\n")
        self.assertEqual(report.issues, [])
        self.assertEqual(len(report.shifts), 1)


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_exit_codes_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            good = tmp / "good.csv"
            good.write_text(HEADER + "Asha,2027-01-04,09:00,17:00\n", encoding="utf-8")
            code, out, _ = self.run_cli(str(good))
            self.assertEqual(code, 0)
            self.assertIn("Roster OK", out)

            bad = tmp / "bad.csv"
            bad.write_text(HEADER + "Asha,2027-01-04,09:00,17:00\nAsha,2027-01-04,16:00,20:00\n",
                           encoding="utf-8")
            code, out, _ = self.run_cli(str(bad), "--json")
            self.assertEqual(code, 1)
            data = json.loads(out)
            self.assertEqual(data["errors"], 1)
            self.assertEqual(data["issues"][0]["code"], "OVERLAP")

            warn = tmp / "warn.csv"
            warn.write_text(HEADER + "Asha,2027-01-04,06:00,20:00\n", encoding="utf-8")
            self.assertEqual(self.run_cli(str(warn))[0], 0)
            self.assertEqual(self.run_cli(str(warn), "--strict")[0], 1)
            self.assertEqual(self.run_cli(str(tmp / "nope.csv"))[0], 2)


if __name__ == "__main__":
    unittest.main()
