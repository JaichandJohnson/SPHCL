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


    def test_result_edit_with_unchanged_fla_registration_is_permitted(self):
        from admin_backdate_rules import preserves_registration_identity
        existing = {
            "id": "record1127", "date": "2026-12-06", "dataset": "fla",
            "samples": [{"id": "s1127", "dataset": "fla",
                         "lab_number": "FLA 1127/26", "sample_type": "CSF",
                         "tests": [{"id": "t1", "test": "FLA PCR", "result1": None}]}],
        }
        after_result = [{"id": "s1127", "dataset": "fla",
                         "lab_number": "FLA 1127/26", "sample_type": "CSF",
                         "tests": [{"id": "t1", "test": "FLA PCR",
                                    "result1": "Negative", "result_date": "2026-12-10"}]}]
        self.assertTrue(preserves_registration_identity(
            existing, "2026-12-06", after_result, proposed_dataset="fla"
        ))
        # This applies even without an administrator override on FLA 1127/26.
        self.assertNotIn("admin_backdate_registration", existing)

    def test_changing_registration_still_requires_sequence_validation(self):
        from admin_backdate_rules import preserves_registration_identity
        existing = {
            "date": "2026-12-06", "dataset": "fla",
            "samples": [{"id": "s1127", "dataset": "fla",
                         "lab_number": "FLA 1127/26", "sample_type": "CSF"}],
        }
        original = existing["samples"]
        self.assertFalse(preserves_registration_identity(
            existing, "2026-12-07", original, proposed_dataset="fla"
        ))
        self.assertFalse(preserves_registration_identity(
            existing, "2026-12-06", original, proposed_dataset="routine"
        ))
        self.assertFalse(preserves_registration_identity(
            existing, "2026-12-06", [{**original[0], "lab_number": "FLA 1129/26"}],
            proposed_dataset="fla"
        ))
        self.assertFalse(preserves_registration_identity(
            existing, "2026-12-06", [{**original[0], "sample_type": "Serum"}],
            proposed_dataset="fla"
        ))
        self.assertFalse(preserves_registration_identity(
            existing, "2026-12-06", original + [{
                "id": "s-new", "dataset": "fla",
                "lab_number": "FLA 1130/26", "sample_type": "CSF"
            }], proposed_dataset="fla"
        ))
        self.assertFalse(preserves_registration_identity(
            existing, "2026-12-06", [{**original[0], "id": "different"}],
            proposed_dataset="fla"
        ))

if __name__ == "__main__":
    unittest.main()
