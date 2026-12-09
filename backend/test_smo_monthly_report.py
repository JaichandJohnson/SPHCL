"""Pure SMO monthly aggregation tests; no production database access."""
import unittest
from smo_report import aggregate, month_bounds


class SMOReportTests(unittest.TestCase):
    def test_month_bounds(self):
        self.assertEqual(month_bounds("2026-08"), ("2026-08-01", "2026-09-01"))
        self.assertEqual(month_bounds("2026-12"), ("2026-12-01", "2027-01-01"))
        with self.assertRaises(ValueError):
            month_bounds("2026-13")

    def test_completed_test_date_controls_counts_not_registration_date(self):
        records=[{
            "id":"r1","date":"2026-07-30","district":"Trivandrum",
            "samples":[{"id":"s1","dataset":"routine","tests":[
                {"id":"t1","test":"Leptospira PCR","result1":"Positive","result_date":"2026-08-02"},
                {"id":"t2","test":"Scrub Typhus PCR","result1":"Negative","result_date":"2026-08-15"},
                {"id":"t3","test":"CMV PCR","result1":"Not Tested","result_date":"2026-08-15"},
                {"id":"t4","test":"Mumps PCR","result1":"Positive","result_date":"2026-09-01"},
                {"id":"t5","test":"EBV PCR","result1":"Positive","result_date":""},
            ]}]
        }]
        report=aggregate("2026-08",records)
        self.assertEqual(report["total_completed_tests"],2)
        pcr=report["sections"][0]["rows"]
        by_name={r["name"]:r for r in pcr}
        self.assertEqual(by_name["Leptospira"]["completed"],1)
        self.assertEqual(by_name["Leptospira"]["positive"],1)
        self.assertEqual(by_name["Scrub Typhus"]["completed"],1)
        self.assertEqual(by_name["Cytomegalovirus"]["completed"],0)
        self.assertEqual(by_name["Mumps Virus"]["completed"],0)

    def test_surveillance_uses_completed_tests_and_positive_subtype(self):
        records=[{"id":"mr1","date":"2026-07-20","district":"Thiruvananthapuram",
                  "samples":[{"id":"a","dataset":"mr_surveillance","tests":[
                     {"id":"x","test":"Measles IgM","result1":"Positive","result_date":"2026-08-05"},
                     {"id":"y","test":"Rubella IgM","result1":"Negative","result_date":"2026-08-06"},
                  ]}]},
                 {"id":"fla1","date":"2026-08-05","district":"Kollam",
                  "samples":[{"id":"b","dataset":"fla","tests":[
                     {"id":"a1","test":"Acanthamoeba spp. PCR","result1":"Positive","result2":"Acanthamoeba spp.","result_date":"2026-08-07"},
                     {"id":"a2","test":"Balamuthia PCR","result1":"Negative","result_date":"2026-08-07"},
                  ]}]}]
        result=aggregate("2026-08",records)
        mr=next(x for x in result["sections"] if x["id"]=="mr")["rows"][0]
        self.assertEqual((mr["completed"],mr["measles"],mr["rubella"],mr["samples"]),(2,1,0,1))
        fla=next(x for x in result["sections"] if x["id"]=="fla")["rows"][0]
        self.assertEqual((fla["completed"],fla["positive"],fla["samples"]),(2,1,1))
        self.assertIn("Acanthamoeba",fla["remarks"])

    def test_panel_completes_only_when_all_components_have_results(self):
        sample={"id":"s1","dataset":"routine",
            "assigned_panels":[{"panel_id":"p1","panel_name":"Viral encephalitis Panel","tests":["EBV PCR","HSV PCR"]}],
            "tests":[
                {"id":"a","test":"EBV PCR","result1":"Positive","result_date":"2026-08-02"},
                {"id":"b","test":"HSV PCR","result1":"Negative","result_date":"2026-08-03"},
            ]}
        report=aggregate("2026-08",[{"id":"r1","date":"2026-07-30","samples":[sample]}])
        pcr=next(s for s in report["sections"] if s["id"]=="pcr2")
        row=next(r for r in pcr["rows"] if r["name"]=="Viral encephalitis Panel")
        self.assertEqual((row["completed"],row["positive"]),(1,1))
        sample["tests"][1]["result1"]=""
        report2=aggregate("2026-08",[{"id":"r1","date":"2026-07-30","samples":[sample]}])
        pcr2=next(s for s in report2["sections"] if s["id"]=="pcr2")
        self.assertEqual(next(r for r in pcr2["rows"] if r["name"]=="Viral encephalitis Panel")["completed"],0)

    def test_unmapped_tests_reported(self):
        data=aggregate("2026-08",[{"id":"r1","date":"2026-08-01","samples":[
            {"id":"s1","dataset":"routine","tests":[
                {"test":"Novel Assay PCR","result1":"Negative","result_date":"2026-08-08"}
            ]}]}])
        self.assertEqual(data["unmapped_completed_tests"][0]["test"],"Novel Assay PCR")

    def test_all_november_unmapped_assays_appear_in_correct_sections(self):
        routine = [
            "Herpes Simplex Virus 1 PCR", "Herpes Simplex Virus 2 PCR",
            "Adenovirus PCR", "Human Herpes Virus 6 PCR", "Human Herpes Virus 7 PCR",
            "Parechovirus PCR", "Parvovirus B19 PCR", "Varicella Zoster Virus PCR",
            "Bacterial Gastroenteritis Panel", "Campylobacter coli/jejuni/lari PCR",
            "Salmonella spp. PCR", "Shigella spp. PCR",
            "Verotoxigenic Escherichia coli (VTEC) PCR",
            "Clostridium difficile PCR", "Yersinia enterocolitica PCR",
            "Mumps Virus PCR", "Dengue Virus PCR",
            "Influenza A Virus (H1N1) PCR", "Influenza A Virus (H3N2) PCR",
            "Influenza A Virus PCR", "Influenza B Virus PCR", "Influenza Panel",
        ]
        serology = ["Anti HBs titre", "Anti HBc Total Antibody", "Anti HBeAg"]
        records = [
            {"id": "routine", "samples": [{"id": "a", "dataset": "routine",
              "tests": [{"id": str(index), "test": name, "result1": "Negative",
                         "result_date": "2026-11-13"} for index, name in enumerate(routine)]}]},
            {"id": "serology", "samples": [{"id": "b", "dataset": "special_serology",
              "tests": [{"id": str(index), "test": name, "result1": "Negative",
                         "result_date": "2026-11-13"} for index, name in enumerate(serology)]}]},
        ]
        report = aggregate("2026-11", records,
            {"routine": routine + ["Unperformed PCR", "Unperformed PCR 2"],
             "special_serology": serology + ["Unperformed Serology"]})
        pcr = [r for section in report["sections"] if section["id"].startswith("pcr")
               for r in section["rows"]]
        vpd = [r for section in report["sections"] if section["id"].startswith("vpd")
               for r in section["rows"]]
        expected_labels = {
            "Mumps Virus PCR": "Mumps Virus",
            "Varicella Zoster Virus PCR": "Varicella Zoster Virus",
        }
        self.assertTrue(all(
            any(r["name"] == expected_labels.get(name, name) for r in pcr)
            for name in routine
        ))
        self.assertTrue(any(r["name"] == "Anti HBs titre" for r in vpd))
        self.assertEqual(next(r for r in vpd if r["name"] == "Anti HBc Total")["completed"], 1)
        self.assertEqual(next(r for r in vpd if r["name"] == "Anti HBe")["completed"], 1)
        self.assertFalse(report["unmapped_completed_tests"])
        self.assertIn({"dataset": "routine", "test": "Unperformed PCR"},
                      report["zero_activity_tests"])
        self.assertIn({"dataset": "special_serology", "test": "Unperformed Serology"},
                      report["zero_activity_tests"])

    def test_same_assay_label_stays_in_its_own_dataset(self):
        records = [{"id": "r", "samples": [
            {"id": "a", "dataset": "routine", "tests": [
                {"test": "Some Assay", "result1": "Positive", "result_date": "2026-11-03"}]},
            {"id": "b", "dataset": "special_serology", "tests": [
                {"test": "Some Assay", "result1": "Negative", "result_date": "2026-11-04"}]},
        ]}]
        result = aggregate("2026-11", records)
        pcr = [r for s in result["sections"] if s["id"].startswith("pcr") for r in s["rows"]]
        vpd = [r for s in result["sections"] if s["id"].startswith("vpd") for r in s["rows"]]
        self.assertEqual(next(r for r in pcr if r["name"] == "Some Assay")["positive"], 1)
        self.assertEqual(next(r for r in vpd if r["name"] == "Some Assay")["positive"], 0)

    def test_duplicate_test_identifier_not_counted_twice(self):
        sample={"id":"s1","dataset":"routine","tests":[
            {"id":"x","test":"Leptospira PCR","result1":"Positive","result_date":"2026-08-03"},
            {"id":"x","test":"Leptospira PCR","result1":"Positive","result_date":"2026-08-03"},
        ]}
        data=aggregate("2026-08",[{"id":"r1","samples":[sample]}])
        self.assertEqual(data["total_completed_tests"],1)


if __name__=="__main__":
    unittest.main()
