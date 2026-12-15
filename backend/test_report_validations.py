"""Regression tests for TAT filtering and laboratory workload counting."""
import unittest

from report_validations import (
    performed_assay_in_period, suspicious_tat_days, tat_point_in_date_range,
)


class ReportValidationTests(unittest.TestCase):
    def test_years_old_registration_with_recent_result_is_in_completion_period(self):
        # This shape reproduces the extreme-TAT investigation scenario.
        patient = {"date": "2006-12-05", "result_date": "2026-12-06", "tat_days": 7306}
        self.assertTrue(tat_point_in_date_range(patient, "2026-12-01", "2026-12-15", "completion"))
        self.assertFalse(tat_point_in_date_range(patient, "2026-12-01", "2026-12-15", "registration"))
        self.assertTrue(suspicious_tat_days(patient["tat_days"]))

    def test_tat_filters_are_inclusive_and_exclude_missing_result_dates(self):
        point = {"date": "2026-08-02", "result_date": "2026-09-30"}
        self.assertTrue(tat_point_in_date_range(point, "2026-09-30", "2026-09-30"))
        self.assertFalse(tat_point_in_date_range(point, "2026-09-01", "2026-09-29"))
        self.assertFalse(tat_point_in_date_range({"date": "2026-08-02"}, "2026-09-01", None))
        self.assertTrue(tat_point_in_date_range({"date": "2026-08-02"}, None, None))
        with self.assertRaises(ValueError):
            tat_point_in_date_range(point, "2026-09-01", None, "unknown")

    def test_performed_assay_not_assigned_or_pending_or_not_tested(self):
        base = {"test": "FLA PCR", "result_date": "2026-11-30"}
        self.assertTrue(performed_assay_in_period(base, "2026-11-01", "2026-12-01", "positive"))
        self.assertFalse(performed_assay_in_period(base, "2026-11-01", "2026-12-01", "not_done"))
        self.assertFalse(performed_assay_in_period(base, "2026-11-01", "2026-12-01", "pending"))
        self.assertFalse(performed_assay_in_period(base, "2026-12-01", "2027-01-01", "positive"))
        self.assertFalse(performed_assay_in_period({"test": "FLA PCR"}, "2026-11-01", "2026-12-01", "positive"))

    def test_suspicious_tat_is_only_flagged_never_removed(self):
        self.assertFalse(suspicious_tat_days(5))
        self.assertFalse(suspicious_tat_days(365))
        self.assertTrue(suspicious_tat_days(366))
        self.assertTrue(suspicious_tat_days(-1))


if __name__ == "__main__":
    unittest.main()
