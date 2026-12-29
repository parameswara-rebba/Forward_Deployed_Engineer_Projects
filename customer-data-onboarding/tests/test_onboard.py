import csv
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import onboard  # noqa: E402

CONFIG = ROOT / "config" / "acme.json"
EXPORT = ROOT / "data" / "acme_export.csv"


class OnboardTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.output = Path(folder.name)

    def stored(self):
        connection = sqlite3.connect(self.output / "customers.db")
        try:
            return connection.execute("SELECT * FROM customers ORDER BY account_id").fetchall()
        finally:
            connection.close()

    def test_sample_export_is_cleaned_and_loaded(self):
        onboard.run(EXPORT, CONFIG, self.output)
        self.assertEqual(
            self.stored(),
            [
                ("A-001", "Northwind Traders", "orders@northwind.example", "2025-01-15", 125000),
                ("A-002", "Blue Yonder Cafe", "hello@blueyonder.example", "2025-02-03", 8950),
                ("A-003", "Fabrikam Ltd", "accounts@fabrikam.example", "2025-03-07", 43000),
                ("A-010", "Adventure Works", "ops@adventure.example", "2025-06-28", 204075),
            ],
        )

    def test_every_bad_row_is_reported_with_all_its_problems(self):
        onboard.run(EXPORT, CONFIG, self.output)
        with open(self.output / "rejected_rows.csv", encoding="utf-8", newline="") as handle:
            rejected = {int(r["row"]): r["problems"] for r in csv.DictReader(handle)}
        self.assertEqual(sorted(rejected), [4, 5, 6, 7, 8, 9])
        self.assertIn("duplicate", rejected[6])
        self.assertEqual(
            rejected[9],
            "email is missing; unrecognised date '31/02/2025'; negative amount '-20'",
        )
        report = (self.output / "report.md").read_text(encoding="utf-8")
        self.assertIn("Need fixing: 6", report)

    def test_loading_twice_does_not_duplicate_customers(self):
        onboard.run(EXPORT, CONFIG, self.output)
        first = self.stored()
        onboard.run(EXPORT, CONFIG, self.output)
        self.assertEqual(self.stored(), first)

    def test_excel_byte_order_mark_is_accepted(self):
        export = self.output / "excel.csv"
        export.write_text(EXPORT.read_text(encoding="utf-8"), encoding="utf-8-sig")
        clean, _ = onboard.run(export, CONFIG, self.output)
        self.assertEqual(len(clean), 4)

    def test_missing_column_stops_before_anything_is_written(self):
        export = self.output / "wrong.csv"
        export.write_text("Acct No.,Client Name\nA-1,Test\n", encoding="utf-8")
        result = self.output / "result"
        with self.assertRaisesRegex(onboard.OnboardingError, "E-mail"):
            onboard.run(export, CONFIG, result)
        self.assertFalse(result.exists())

    def test_config_must_map_every_field(self):
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        del config["columns"]["email"]
        path = self.output / "config.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        with self.assertRaisesRegex(onboard.OnboardingError, "email"):
            onboard.load_config(path)

    def test_amounts_that_are_not_real_money_are_refused(self):
        for text in ("n/a", "NaN", "Infinity", "1.005"):
            with self.subTest(text), self.assertRaises(ValueError):
                onboard.parse_cents(text)


if __name__ == "__main__":
    unittest.main()
