import unittest
from smo_report import aggregate


class SMODateRangeTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            {"id": "p1", "date": "2026-11-25", "samples": [{"id": "s1", "dataset": "routine", "tests": [
                {"id": "t1", "test": "Leptospira PCR", "result1": "Positive", "result_date": "2026-11-30"},
            ]}]},
            {"id": "p2", "date": "2026-11-29", "samples": [{"id": "s2", "dataset": "routine", "tests": [
                {"id": "t2", "test": "Leptospira PCR", "result1": "Negative", "result_date": "2026-12-01"},
            ]}]},
        ]

    def test_date_range_includes_end_date_and_cross_month_results(self):
        report = aggregate("2026-11", self.records, date_from="2026-11-01", date_to="2026-12-01")
        self.assertEqual(report["total_completed_tests"], 2)
        self.assertEqual(report["start"], "2026-11-01")
        self.assertEqual(report["end_exclusive"], "2026-12-02")

    def test_month_only_compatibility_unchanged(self):
        report = aggregate("2026-11", self.records)
        self.assertEqual(report["total_completed_tests"], 1)

    def test_invalid_range_rejected(self):
        with self.assertRaises(ValueError):
            aggregate("2026-11", self.records, date_from="2026-12-01", date_to="2026-11-01")
        with self.assertRaises(ValueError):
            aggregate("2026-11", self.records, date_from="2026-11-01")


if __name__ == "__main__":
    unittest.main()
