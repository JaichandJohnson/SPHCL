import unittest

from test_removal_rules import TestRemovalError, plan_registered_test_removal, review_registered_test_removal


def example(result1="", result2="", result_date=None, remarks="", panels=None, sources=None):
    return {
        "id": "record-1",
        "samples": [{
            "id": "sample-1", "lab_number": "MDS 1/27", "sample_type": "Serum",
            "assigned_panels": panels or [],
            "tests": [
                {"id": "cmv", "test": "Cytomegalovirus PCR", "result1": result1,
                 "result2": result2, "result_date": result_date,
                 "remarks": remarks, "sources": sources or []},
                {"id": "other", "test": "Other PCR", "result1": "Negative",
                 "result_date": "2027-01-02"},
            ],
        }],
    }


class TestAdminTestRemoval(unittest.TestCase):
    def remove(self, rec):
        return plan_registered_test_removal(
            rec, "sample-1", "cmv", "MDS 1/27", "Cytomegalovirus PCR"
        )

    def test_pending_removal_preserves_other_test_and_input(self):
        rec = example(result1="Pending")
        removed, samples, sample = self.remove(rec)
        self.assertEqual(removed["test"], "Cytomegalovirus PCR")
        self.assertEqual([t["id"] for t in sample["tests"]], ["other"])
        self.assertEqual(rec["samples"][0]["tests"][0]["id"], "cmv")
        self.assertEqual(samples[0]["lab_number"], "MDS 1/27")

    def test_cleared_result_can_be_removed(self):
        self.assertEqual(len(self.remove(example())[1][0]["tests"]), 1)

    def test_protect_result_date(self):
        with self.assertRaises(TestRemovalError):
            self.remove(example(result_date="2027-01-02"))

    def test_protect_actual_result(self):
        with self.assertRaises(TestRemovalError):
            self.remove(example(result1="Positive"))

    def test_protect_result_remarks(self):
        with self.assertRaises(TestRemovalError):
            self.remove(example(remarks="Previously tested"))

    def test_confirm_exact_identity(self):
        with self.assertRaises(TestRemovalError):
            plan_registered_test_removal(
                example(), "sample-1", "cmv", "MDS 2/27", "Cytomegalovirus PCR"
            )
        with self.assertRaises(TestRemovalError):
            plan_registered_test_removal(
                example(), "sample-1", "cmv", "MDS 1/27", "Other test"
            )

    def test_report_issued_protection(self):
        rec = example()
        rec["report_reference_snapshot"] = []
        with self.assertRaises(TestRemovalError):
            self.remove(rec)

    def test_panel_protection(self):
        with self.assertRaises(TestRemovalError):
            self.remove(example(sources=[{"type": "panel", "id": "p1"}]))
        with self.assertRaises(TestRemovalError):
            self.remove(example(panels=[{"panel_id": "p1"}]))

    def test_unrelated_panel_does_not_block_removal(self):
        rec = example(
            result1="Pending",
            panels=[{"panel_id": "p1", "panel_name": "Other panel", "tests": ["Other PCR"]}],
        )
        self.assertTrue(review_registered_test_removal(rec, "sample-1", "cmv")["eligible"])
        self.assertEqual(len(self.remove(rec)[1][0]["tests"]), 1)

    def test_selected_panel_component_is_blocked(self):
        rec = example(panels=[{
            "panel_id": "p1", "panel_name": "CMV panel", "tests": ["Cytomegalovirus PCR"]
        }])
        check = review_registered_test_removal(rec, "sample-1", "cmv")
        self.assertFalse(check["eligible"])
        self.assertTrue(any("CMV panel" in reason for reason in check["reasons"]))
        with self.assertRaises(TestRemovalError):
            self.remove(rec)

    def test_pending_is_not_a_result_blocker(self):
        rec = example(result1="Pending", result2="pending")
        check = review_registered_test_removal(rec, "sample-1", "cmv")
        self.assertEqual(check["stored_result_status"], "Pending")
        self.assertTrue(check["eligible"])

    def test_reports_all_other_blockers(self):
        rec = example(result1="Positive", result_date="2027-01-02", remarks="Recorded")
        check = review_registered_test_removal(rec, "sample-1", "cmv")
        self.assertFalse(check["eligible"])
        self.assertTrue(any("Primary result" in s for s in check["reasons"]))
        self.assertTrue(any("Result date" in s for s in check["reasons"]))
        self.assertTrue(any("Test remarks" in s for s in check["reasons"]))

    def test_acknowledged_report_snapshot_removal_preserves_patient(self):
        rec = example(result1="Pending")
        rec["report_reference_snapshot"] = [
            {"dataset": "routine", "test": "Cytomegalovirus PCR"}
        ]
        rec["report_reference_issued_at"] = "2027-01-02T10:00:00+00:00"
        check = review_registered_test_removal(rec, "sample-1", "cmv")
        self.assertTrue(check["eligible"])
        self.assertTrue(check["requires_report_revision_ack"])
        with self.assertRaises(TestRemovalError):
            self.remove(rec)
        removed, samples, affected = plan_registered_test_removal(
            rec, "sample-1", "cmv", "MDS 1/27", "Cytomegalovirus PCR",
            acknowledge_report_revision=True
        )
        self.assertEqual(removed["test"], "Cytomegalovirus PCR")
        self.assertEqual(affected["lab_number"], "MDS 1/27")
        self.assertEqual(len(samples[0]["tests"]), 1)
        self.assertEqual(len(rec["samples"][0]["tests"]), 2)
        self.assertEqual(len(rec["report_reference_snapshot"]), 1)

    def test_report_acknowledgement_does_not_override_actual_result(self):
        rec = example(result1="Positive")
        rec["report_reference_snapshot"] = []
        with self.assertRaises(TestRemovalError):
            plan_registered_test_removal(
                rec, "sample-1", "cmv", "MDS 1/27",
                "Cytomegalovirus PCR", acknowledge_report_revision=True
            )

    def test_only_test_protection(self):
        rec = example()
        rec["samples"][0]["tests"].pop()
        with self.assertRaises(TestRemovalError):
            self.remove(rec)


if __name__ == "__main__":
    unittest.main()
