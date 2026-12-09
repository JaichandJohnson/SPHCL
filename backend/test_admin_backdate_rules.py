import unittest
from admin_backdate_rules import AdminBackdateError, validate_admin_backdate_override

class AdminBackdateRulesTests(unittest.TestCase):
    def test_normal_date(self):
        self.assertIsNone(validate_admin_backdate_override("2026-12-09", False, None, "2026-12-09"))
    def test_backdate_with_reason(self):
        self.assertEqual(validate_admin_backdate_override("2026-12-05", True, "  Delayed registration  ", "2026-12-09"), "Delayed registration")
    def test_invalid_dates(self):
        for date in ["2026-12-09","2026-12-10","invalid"]:
            with self.subTest(date=date), self.assertRaises(AdminBackdateError):
                validate_admin_backdate_override(date, True, "Delayed registration", "2026-12-09")
    def test_invalid_reason(self):
        for reason in ["", "late", "x" * 1001]:
            with self.subTest(reason=reason[:10]), self.assertRaises(AdminBackdateError):
                validate_admin_backdate_override("2026-12-05", True, reason, "2026-12-09")
    def test_reason_without_override(self):
        with self.assertRaises(AdminBackdateError):
            validate_admin_backdate_override("2026-12-05", False, "Delayed registration", "2026-12-09")

    def test_result_update_preserves_approved_registration(self):
        from admin_backdate_rules import preserves_authorized_backdated_registration
        original = {"date": "2026-12-07",
                    "admin_backdate_registration": {
                        "override_type": "chronological_lab_sequence",
                        "record_date": "2026-12-07",
                        "allocated_lab_numbers": ["FLA 1129/26"]},
                    "samples": [{"id": "sample1", "dataset": "fla", "sample_type": "CSF",
                                 "lab_number": "FLA 1129/26", "tests": []}]}
        updated = [{"id": "sample1", "dataset": "fla", "sample_type": "CSF",
                    "lab_number": "FLA 1129/26", "tests": [{"result1": "Negative"}]}]
        self.assertTrue(preserves_authorized_backdated_registration(original, "2026-12-07", updated))
        self.assertFalse(preserves_authorized_backdated_registration(original, "2026-12-08", updated))
        self.assertFalse(preserves_authorized_backdated_registration(original, "2026-12-07", updated + [{
            "id": "sample2", "dataset": "fla", "sample_type": "CSF", "lab_number": "FLA 1130/26"}]))
        self.assertFalse(preserves_authorized_backdated_registration(original, "2026-12-07", [{
            **updated[0], "lab_number": "FLA 1128/26"}]))
        self.assertFalse(preserves_authorized_backdated_registration(original, "2026-12-07", [{
            **updated[0], "dataset": "routine"}]))
        self.assertFalse(preserves_authorized_backdated_registration(original, "2026-12-07", [{
            **updated[0], "sample_type": "Serum"}]))
        self.assertFalse(preserves_authorized_backdated_registration({
            **original, "admin_backdate_registration": None}, "2026-12-07", updated))
        self.assertFalse(preserves_authorized_backdated_registration({
            **original, "admin_backdate_registration": {
                **original["admin_backdate_registration"],
                "allocated_lab_numbers": ["FLA 1128/26"]}}, "2026-12-07", updated))

if __name__ == "__main__":
    unittest.main()
