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
if __name__ == "__main__":
    unittest.main()
