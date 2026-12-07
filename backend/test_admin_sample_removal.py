import copy
import unittest

from sample_removal_rules import SampleRemovalError, plan_registered_sample_removal


def record():
    return {"samples": [
        {"id": "csf", "lab_number": "MDS 3199/26", "sample_type": "CSF",
         "tests": [{"test": "PCR", "result1": "Positive"}]},
        {"id": "stool", "lab_number": "MDS 3222/26", "sample_type": "Stool",
         "tests": [{"test": "Bacterial PCR", "result1": "", "result2": "",
                    "result_date": "", "remarks": ""}]},
    ]}


class RemovalSafetyTests(unittest.TestCase):
    def test_remove_only_target(self):
        before = record()
        saved = copy.deepcopy(before)
        removed, remaining = plan_registered_sample_removal(before, "stool", "MDS 3222/26")
        self.assertEqual(removed["id"], "stool")
        self.assertEqual([s["id"] for s in remaining], ["csf"])
        self.assertEqual(before, saved)

    def test_preserve_number_exactness(self):
        for confirmed in ["MDS 3199/26", "", "3222/26"]:
            with self.subTest(confirmed=confirmed), self.assertRaises(SampleRemovalError):
                plan_registered_sample_removal(record(), "stool", confirmed)

    def test_cannot_remove_only_sample(self):
        data = record()
        data["samples"] = data["samples"][1:]
        with self.assertRaises(SampleRemovalError):
            plan_registered_sample_removal(data, "stool", "MDS 3222/26")

    def test_prevent_result_deletion(self):
        for key, value in [("result1", "Positive"), ("result2", "A"),
                           ("result_date", "2026-12-07"), ("result_1", "Positive"),
                           ("result_2", "B"), ("remarks", "In progress")]:
            with self.subTest(field=key):
                data = record()
                data["samples"][1]["tests"][0][key] = value
                with self.assertRaises(SampleRemovalError):
                    plan_registered_sample_removal(data, "stool", "MDS 3222/26")

    def test_block_sample_remarks(self):
        data = record()
        data["samples"][1]["remarks"] = "Collected in transport medium"
        with self.assertRaises(SampleRemovalError):
            plan_registered_sample_removal(data, "stool", "MDS 3222/26")

    def test_block_linked_ast(self):
        data = record()
        data["diphtheria_ast"] = [{"sample_id": "stool", "antibiotics": []}]
        with self.assertRaises(SampleRemovalError):
            plan_registered_sample_removal(data, "stool", "MDS 3222/26")

    def test_missing_sample(self):
        with self.assertRaises(SampleRemovalError) as context:
            plan_registered_sample_removal(record(), "other", "MDS 3222/26")
        self.assertEqual(context.exception.status_code, 404)

    def test_duplicate_sample_ids(self):
        data = record()
        data["samples"][0]["id"] = "stool"
        with self.assertRaises(SampleRemovalError):
            plan_registered_sample_removal(data, "stool", "MDS 3222/26")


if __name__ == "__main__":
    unittest.main()
