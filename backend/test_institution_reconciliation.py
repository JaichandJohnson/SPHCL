"""Read-only reconciliation must account for *every* patient registration exactly once."""
import unittest
from institution_reconciliation import reconcile_institution_counts


class InstitutionReconciliationTests(unittest.TestCase):
    def test_total_equals_master_assigned_plus_unregistered_ambiguous_and_unassigned(self):
        groups = [
            {"_id": "District Hospital Peroorkada", "count": 5},
            {"_id": "DMH Peroorkada", "count": 2},
            {"_id": "Block Family Health Centre Vettom", "count": 3},
            {"_id": "Unlisted Hospital", "count": 4},
            {"_id": None, "count": 6},
            {"_id": "   ", "count": 1},
        ]
        docs = [
            {"value": "District Hospital Peroorkada", "status": "approved"},
            {"value": "Block Family Health Centre, Vettom", "status": "approved"},
            {"value": "Unused Dummy Institution", "status": "approved"},
        ]
        report = reconcile_institution_counts(groups, docs, total_records=21)
        self.assertTrue(report["matched"])
        self.assertEqual(report["master_linked_records"], 10)
        self.assertEqual(report["unregistered_records"], 4)
        self.assertEqual(report["unassigned_records"], 7)
        self.assertEqual(report["ambiguous_records"], 0)
        self.assertEqual(report["unused_master_institutions"], 1)
        linked = {row["value"]: row for row in report["master"]}
        self.assertEqual(linked["District Hospital Peroorkada"]["patient_count"], 7)
        self.assertEqual(linked["Block Family Health Centre, Vettom"]["exact_count"], 0)
        self.assertEqual(linked["Block Family Health Centre, Vettom"]["variation_count"], 3)
        self.assertEqual(linked["Unused Dummy Institution"]["patient_count"], 0)

    def test_duplicate_master_entries_do_not_double_count_patient_records(self):
        docs = [{"value": "ASTER MIMS ,KANNUR"}, {"value": "ASTER MIMS KANNUR"}]
        groups = [{"_id": "ASTER MIMS ,KANNUR", "count": 1},
                  {"_id": "ASTER MIMS KANNUR", "count": 2},
                  {"_id": "ASTER  MIMS KANNUR ", "count": 4}]
        report = reconcile_institution_counts(groups, docs, total_records=7)
        self.assertEqual(report["master_linked_records"], 3)
        self.assertEqual(report["ambiguous_records"], 4)
        self.assertTrue(report["matched"])
        self.assertEqual(
            sum(row["patient_count"] for row in report["master"])
            + report["ambiguous_records"], 7
        )

    def test_case_only_variants_are_reported_as_separate_reviewable_raw_names(self):
        report = reconcile_institution_counts(
            [{"_id": "GH PATHANAMTHITTA", "count": 15},
             {"_id": "GH Pathanamthitta", "count": 14}],
            [{"value": "GH PATHANAMTHITTA", "status": "approved"}],
            total_records=29,
        )
        self.assertTrue(report["matched"])
        self.assertEqual(report["master_linked_records"], 29)
        master = report["master"][0]
        self.assertEqual(master["exact_count"], 15)
        self.assertEqual(master["variation_count"], 14)
        self.assertEqual(master["variations"], [{
            "name": "GH Pathanamthitta", "count": 14,
        }])

    def test_deleted_registration_does_not_count_but_master_may_remain(self):
        report = reconcile_institution_counts([], [{"value": "Previously Used"}], total_records=0)
        self.assertTrue(report["matched"])
        self.assertEqual(report["unused_master_institutions"], 1)

    def test_error_detected_if_total_does_not_match_groups(self):
        report = reconcile_institution_counts(
            [{"_id": "Hospital A", "count": 2}],
            [{"value": "Hospital A"}], total_records=3
        )
        self.assertFalse(report["matched"])
        self.assertEqual(report["classified_total"], 2)
        self.assertEqual(report["total_records"], 3)


if __name__ == "__main__":
    unittest.main()
