"""The public video and its three checked-in transcripts are a compatibility contract."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import TestCase

from poolscout.__main__ import main
from poolscout.domain import number, time_value


class SubmissionContract(TestCase):
    def test_demo_transcripts(self):
        docs = Path(__file__).resolve().parents[1] / "docs"
        mint = "FAQ4fH2Si6SsY9vDkVdB7njLm68h3n653deQ7fg7g3TJ"
        for name, command in (("scout", ["scout"]), ("report", ["report", mint]), ("brief", ["brief"])):
            with self.subTest(command=name), redirect_stdout(StringIO()) as output:
                self.assertEqual(main([*command, "--demo"]), 0)
                self.assertEqual(output.getvalue(), (docs / f"demo-{name}.md").read_text(encoding="utf-8"))

    def test_unrepresentable_utc_date_is_unavailable(self):
        for bad in ("0001-01-01T00:00:00+12:00", "9999-12-31T23:59:00-01:00"):
            with self.subTest(date=bad):
                self.assertIsNone(time_value(bad))
        self.assertEqual(time_value("2026-12-03T00:05:00+08:00").day, 2)

    def test_extreme_amounts_do_not_break_formatting(self):
        for value in (10**5000, "1e999999999999999", float("nan")):
            self.assertIsNone(number(value))
