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

    def test_surveillance_patient_counts_and_other_test_counts(self):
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
        self.assertEqual((mr["completed"],mr["positive"],mr["measles"],mr["rubella"],mr["samples"]),(1,1,1,0,1))
        fla=next(x for x in result["sections"] if x["id"]=="fla")["rows"][0]
        self.assertEqual((fla["completed"],fla["positive"],fla["samples"]),(1,1,1))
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
        self.assertEqual(next(r for r in pcr["rows"] if r["name"]=="Epstein Barr Virus")["completed"],0)
        self.assertEqual(next(r for r in pcr["rows"] if r["name"]=="Herpes Simplex Virus")["completed"],0)
        self.assertEqual(row["remarks"],"EBV PCR (1)")
        sample["tests"][1]["result1"]=""
        report2=aggregate("2026-08",[{"id":"r1","date":"2026-07-30","samples":[sample]}])
        pcr2=next(s for s in report2["sections"] if s["id"]=="pcr2")
        self.assertEqual(next(r for r in pcr2["rows"] if r["name"]=="Viral encephalitis Panel")["completed"],0)

    def test_unmapped_tests_reported(self):
        data=aggregate("2026-08",[{"id":"r1","date":"2026-08-01","samples":[
            {"id":"s1","dataset":"routine","tests":[
                {"test":"Novel Assay PCR","result1":"Negative","result_date":"2026-08-08"}
            ]}]}])
        self.assertEqual(next(r for section in data["sections"] if section["id"]=="pcr2"
                              for r in section["rows"] if r["name"]=="Novel Assay PCR")["completed"],1)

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
        self.assertTrue(any(r["name"] == "Unperformed PCR" and r["completed"] == 0 for r in pcr))
        self.assertTrue(any(r["name"] == "Unperformed Serology" and r["completed"] == 0 for r in vpd))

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


    def test_nvhcp_counts_distinct_patients_in_quantitation_remarks(self):
        records=[
            {"id":"p1","samples":[
                {"id":"a","dataset":"routine","nvhcp_program":True,"tests":[
                    {"test":"HBV DNA","result1":"Positive","result_date":"2026-11-04"},
                    {"test":"HCV RNA","result1":"Negative","result_date":"2026-11-04"}]},
                {"id":"b","dataset":"routine","nvhcp_program":True,"tests":[
                    {"test":"HBV DNA","result1":"Negative","result_date":"2026-11-05"}]}]},
            {"id":"p2","samples":[{"id":"c","dataset":"routine","nvhcp_program":False,"tests":[
                {"test":"HBV DNA","result1":"Negative","result_date":"2026-11-06"}]}]},
            {"id":"p3","samples":[{"id":"d","dataset":"routine","nvhcp_program":True,"tests":[
                {"test":"HCV RNA","result1":"Not Tested","result_date":"2026-11-06"}]}]},
        ]
        pcr={r["name"]:r for r in aggregate("2026-11",records)["sections"][0]["rows"]}
        self.assertEqual(pcr["Hepatitis B Virus quantitation"]["completed"],3)
        self.assertEqual(pcr["Hepatitis B Virus quantitation"]["remarks"],"NVHCP patients: 1")
        self.assertEqual(pcr["Hepatitis C Virus quantitation"]["completed"],1)
        self.assertEqual(pcr["Hepatitis C Virus quantitation"]["remarks"],"NVHCP patients: 1")

    def test_panel_component_with_standalone_source_remains_counted(self):
        sample={"id":"s","dataset":"routine",
                "assigned_panels":[{"panel_id":"p","panel_name":"Viral encephalitis Panel",
                                    "tests":["EBV PCR","HSV PCR"]}],
                "tests":[
                    {"test":"EBV PCR","result1":"Positive","result_date":"2026-11-04",
                     "sources":[{"type":"manual"},{"type":"panel","id":"p"}]},
                    {"test":"HSV PCR","result1":"Negative","result_date":"2026-11-04",
                     "sources":[{"type":"panel","id":"p"}]}]}
        pcr={r["name"]:r for section in aggregate("2026-11",[{"id":"r","samples":[sample]}])["sections"]
             if section["id"].startswith("pcr") for r in section["rows"]}
        self.assertEqual(pcr["Viral encephalitis Panel"]["completed"],1)
        self.assertEqual(pcr["Epstein Barr Virus"]["completed"],1)
        self.assertEqual(pcr["Herpes Simplex Virus"]["completed"],0)
        self.assertEqual(pcr["Viral encephalitis Panel"]["remarks"],"EBV PCR (1)")

    def test_surveillance_uses_patients_not_test_totals(self):
        records=[
            {"id":"p1","district":"Kollam","samples":[
                {"id":"s1","dataset":"rabies","tests":[
                    {"test":"Rabies DFA","result1":"Positive","result_date":"2026-11-02"},
                    {"test":"Rabies PCR","result1":"Positive","result_date":"2026-11-03"}]},
                {"id":"s2","dataset":"rabies","tests":[
                    {"test":"Rabies Antibody","result1":"Negative","result_date":"2026-11-04"}]}]},
            {"id":"p2","district":"Kollam","samples":[{"id":"s3","dataset":"rabies","tests":[
                {"test":"Rabies PCR","result1":"Negative","result_date":"2026-11-04"}]}]},
            {"id":"p3","district":"Kollam","samples":[{"id":"s4","dataset":"pertussis","tests":[
                {"test":"Pertussis PCR","result1":"Positive","result_date":"2026-11-04"},
                {"test":"Pertussis culture","result1":"Positive","result_date":"2026-11-04"}]}]},
            {"id":"p4","district":"Kollam","samples":[{"id":"s5","dataset":"mr_surveillance","tests":[
                {"test":"Measles IgM","result1":"Positive","result_date":"2026-11-05"},
                {"test":"Measles RT-PCR","result1":"Positive","result_date":"2026-11-05"},
                {"test":"Rubella IgM","result1":"Positive","result_date":"2026-11-05"}]}]},
            {"id":"p5","district":"Kollam","samples":[{"id":"s6","dataset":"mr_surveillance","tests":[
                {"test":"Rubella IgM","result1":"Negative","result_date":"2026-11-06"}]}]},
        ]
        by_id={section["id"]:section for section in aggregate("2026-11",records)["sections"]}
        rabies=by_id["rabies"]["rows"][0]
        self.assertEqual((rabies["completed"],rabies["positive"],rabies["samples"]),(2,1,3))
        pertussis=by_id["pertussis"]["rows"][0]
        self.assertEqual((pertussis["completed"],pertussis["positive"]),(1,1))
        mr=by_id["mr"]["rows"][0]
        self.assertEqual((mr["completed"],mr["positive"],mr["measles"],mr["rubella"]),(2,1,1,1))
        self.assertEqual(by_id["mr"]["positives"],1)

    def test_ahbs_invalid_label_excluded_without_hiding_valid_tests(self):
        records=[{"id":"r","samples":[{"id":"s","dataset":"special_serology","tests":[
            {"test":"AHBs","result1":"Positive","result_date":"2026-11-04"},
            {"test":"Anti HBs titre","result1":"Positive","result_date":"2026-11-04"},
            {"test":"HBsAg","result1":"Negative","result_date":"2026-11-04"}]}]}]
        report=aggregate("2026-11",records,{"special_serology":["AHBs","Anti HBs titre","HBsAg"]})
        vpd=[row for section in report["sections"] if section["id"].startswith("vpd")
             for row in section["rows"]]
        self.assertNotIn("AHBs",{row["name"] for row in vpd})
        self.assertEqual(next(row for row in vpd if row["name"]=="Anti HBs titre")["completed"],1)
        self.assertEqual(next(row for row in vpd if row["name"]=="HBsAg")["completed"],1)


    def test_every_assigned_panel_counts_once_and_shows_positives(self):
        cases = [
            ("routine", "Respiratory Viral panel", ["Influenza A PCR", "RSV PCR"], "Influenza A PCR"),
            ("routine", "Bacterial Gastroenteritis Panel", ["Salmonella PCR", "Campylobacter PCR"], "Salmonella PCR"),
            ("special_serology", "Arbovirus IgM Panel", ["Zika IgM", "Dengue IgM"], "Zika IgM"),
            ("fla", "FLA PCR Panel", ["Acanthamoeba PCR", "Naegleria PCR", "Balamuthia PCR"], "Acanthamoeba PCR"),
            ("typhoid_surveillance", "Typhoid PCR Panel", ["Typhi PCR", "Paratyphi PCR"], "Typhi PCR"),
        ]
        records = []
        for index, (dataset, panel, components, positive_name) in enumerate(cases):
            records.append({"id":f"p{index}","district":"Kollam",
                "samples":[{"id":f"s{index}","dataset":dataset,
                    "assigned_panels":[{"panel_id":f"panel{index}","panel_name":panel,"tests":components}],
                    "tests":[{"id":f"{index}_{n}","test":name,
                              "result1":"Positive" if name==positive_name else "Negative",
                              "result_date":"2026-11-03",
                              "sources":[{"type":"panel","id":f"panel{index}"}]}
                             for n,name in enumerate(components)]}]})
        result=aggregate("2026-11",records)
        by_id={s["id"]:s for s in result["sections"]}
        pcr={row["name"]:row for s in result["sections"] if s["id"].startswith("pcr")
             for row in s["rows"]}
        vpd={row["name"]:row for s in result["sections"] if s["id"].startswith("vpd")
             for row in s["rows"]}
        for panel, positive_name in [
            ("Respiratory Viral panel", "Influenza A PCR"),
            ("Bacterial Gastroenteritis Panel", "Salmonella PCR"),
        ]:
            self.assertEqual(pcr[panel]["completed"],1)
            self.assertEqual(pcr[panel]["positive"],1)
            self.assertEqual(pcr[panel]["remarks"],f"{positive_name} (1)")
        self.assertEqual(pcr["Influenza"]["completed"],0)
        self.assertEqual(vpd["Arbovirus IgM Panel"]["completed"],1)
        self.assertEqual(vpd["Arbovirus IgM Panel"]["remarks"],"Zika IgM (1)")
        self.assertEqual(vpd["Zika virus IgM ELISA"]["completed"],0)
        self.assertEqual(by_id["fla"]["total"],1)
        self.assertEqual(by_id["fla"]["positives"],1)
        self.assertEqual(by_id["fla"]["rows"][0]["remarks"],"Acanthamoeba PCR (1)")
        self.assertEqual(by_id["typhoid"]["total"],1)
        self.assertEqual(by_id["typhoid"]["positives"],1)
        self.assertEqual(by_id["typhoid"]["rows"][0]["remarks"],"Typhi PCR (1)")

    def test_panel_remarks_combine_multiple_positive_components_without_truncation(self):
        records=[]
        for i in range(4):
            records.append({"id":f"r{i}", "samples":[{"id":"s","dataset":"routine",
                "assigned_panels":[{"panel_id":"p","panel_name":"Viral encephalitis Panel",
                                    "tests":["HSV PCR","EBV PCR","Enterovirus PCR"]}],
                "tests":[
                    {"id":"a","test":"HSV PCR","result1":"Positive","result_date":"2026-11-03"},
                    {"id":"b","test":"EBV PCR","result1":"Positive" if i<2 else "Negative",
                     "result_date":"2026-11-03"},
                    {"id":"c","test":"Enterovirus PCR","result1":"Negative","result_date":"2026-11-03"},
                ]}]})
        report=aggregate("2026-11",records)
        rows={r["name"]:r for s in report["sections"] if s["id"]=="pcr2" for r in s["rows"]}
        panel=rows["Viral encephalitis Panel"]
        self.assertEqual((panel["completed"],panel["positive"]),(4,4))
        self.assertEqual(panel["remarks"],"HSV PCR (4); EBV PCR (2)")
        self.assertEqual(rows["Herpes Simplex Virus"]["completed"],0)

    def test_partial_panel_not_counted_as_full_panel_or_components(self):
        record={"id":"p","samples":[{"id":"s","dataset":"fla",
           "assigned_panels":[{"panel_id":"f","panel_name":"FLA PCR Panel",
                               "tests":["Acanthamoeba PCR","Naegleria PCR"]}],
           "tests":[{"test":"Acanthamoeba PCR","result1":"Positive","result_date":"2026-11-01"},
                    {"test":"Naegleria PCR","result1":"","result_date":None}]}]}
        report=aggregate("2026-11",[record])
        section=next(s for s in report["sections"] if s["id"]=="fla")
        self.assertEqual(section["total"],0)

    def test_serology_standalone_remarks_remain_blank(self):
        rec={"id":"s","samples":[{"id":"sample","dataset":"special_serology",
            "tests":[{"test":"Anti HBs titre","result1":"Positive","result2":"225",
                      "result_date":"2026-11-02"}]}]}
        report=aggregate("2026-11",[rec])
        vpd={r["name"]:r for sec in report["sections"] if sec["id"].startswith("vpd")
             for r in sec["rows"]}
        self.assertEqual(vpd["Anti HBs titre"]["remarks"],"")


    def test_typhoid_hospital_name_variants_merge_in_smo_report(self):
        records = [
            {"id": "ty1", "requesting_institution": "DMH Peroorkada",
             "samples": [{"id": "s1", "dataset": "typhoid_surveillance",
                          "tests": [{"test": "Blood Culture", "result1": "Negative",
                                     "result_date": "2026-11-04"}]}]},
            {"id": "ty2", "requesting_institution": "District Hospital Peroorkada",
             "samples": [{"id": "s2", "dataset": "typhoid_surveillance",
                          "tests": [{"test": "Blood Culture", "result1": "Positive",
                                     "result_date": "2026-11-06"}]}]},
            {"id": "ty3", "requesting_institution": "DMH Peroorkkada ",
             "samples": [{"id": "s3", "dataset": "typhoid_surveillance",
                          "tests": [{"test": "Blood Culture", "result1": "Negative",
                                     "result_date": "2026-11-07"}]}]},
            {"id": "ty4", "requesting_institution": "District Hospital Peroorkkada",
             "samples": [{"id": "s4", "dataset": "typhoid_surveillance",
                          "tests": [{"test": "Blood Culture", "result1": "Negative",
                                     "result_date": "2026-11-08"}]}]},
            {"id": "ty5", "requesting_institution": "SAT Hospital",
             "samples": [{"id": "s5", "dataset": "typhoid_surveillance",
                          "tests": [{"test": "Blood Culture", "result1": "Negative",
                                     "result_date": "2026-11-08"}]}]},
        ]
        report = aggregate("2026-11", records)
        typhoid = next(section for section in report["sections"] if section["id"] == "typhoid")
        by_hospital = {row["name"]: row for row in typhoid["rows"]}
        self.assertEqual(set(by_hospital), {"District Hospital Peroorkada", "SAT Hospital"})
        self.assertEqual(by_hospital["District Hospital Peroorkada"]["completed"], 4)
        self.assertEqual(by_hospital["District Hospital Peroorkada"]["positive"], 1)
        self.assertEqual(by_hospital["SAT Hospital"]["completed"], 1)
        self.assertEqual(typhoid["total"], 5)



    def test_typhoid_sat_and_thycaud_aliases_are_separate_and_combined(self):
        sources = [
            ("SAT", "Positive"),
            ("SAT Hospital", "Negative"),
            ("S.A.T. Hospital", "Negative"),
            ("W&C Thycaud", "Negative"),
            ("Women & Children Hospital, Thycaud", "Positive"),
        ]
        records = [
            {"id": str(index), "requesting_institution": hospital,
             "samples": [{"id": f"s{index}", "dataset": "typhoid_surveillance",
                          "tests": [{"test": "Blood Culture", "result1": outcome,
                                     "result_date": "2026-11-10"}]}]}
            for index, (hospital, outcome) in enumerate(sources)
        ]
        report = aggregate("2026-11", records)
        section = next(s for s in report["sections"] if s["id"] == "typhoid")
        by_name = {row["name"]: row for row in section["rows"]}
        self.assertEqual(set(by_name), {
            "SAT Hospital", "Women and Children Hospital, Thycaud",
        })
        self.assertEqual((by_name["SAT Hospital"]["completed"],
                          by_name["SAT Hospital"]["positive"]), (3, 1))
        self.assertEqual((by_name["Women and Children Hospital, Thycaud"]["completed"],
                          by_name["Women and Children Hospital, Thycaud"]["positive"]), (2, 1))
        self.assertEqual(section["total"], 5)

    def test_custom_statistics_period_uses_inclusive_end_date(self):
        records = [
            {"id": "r1", "date": "2026-01-01", "samples": [{
                "id": "s1", "dataset": "routine", "tests": [{
                    "test": "Leptospira PCR", "result1": "Positive", "result_date": "2026-01-01"
                }]
            }]},
            {"id": "r2", "date": "2026-04-02", "samples": [{
                "id": "s2", "dataset": "routine", "tests": [{
                    "test": "Leptospira PCR", "result1": "Negative", "result_date": "2026-12-31"
                }]
            }]},
            {"id": "r3", "date": "2026-05-01", "samples": [{
                "id": "s3", "dataset": "routine", "tests": [{
                    "test": "Leptospira PCR", "result1": "Positive", "result_date": "2027-01-01"
                }]
            }]},
        ]
        output = aggregate(None, records, date_from="2026-01-01", date_to="2026-12-31")
        self.assertEqual(output["total_completed_tests"], 2)
        self.assertEqual(output["start"], "2026-01-01")
        self.assertEqual(output["end_exclusive"], "2027-01-01")
        label = next(r for sec in output["sections"] if sec["id"] == "pcr1"
                     for r in sec["rows"] if r["name"] == "Leptospira")
        self.assertEqual((label["completed"], label["positive"]), (2, 1))

    def test_custom_statistics_period_rejects_reversed_dates(self):
        with self.assertRaises(ValueError):
            aggregate(None, [], date_from="2026-12-31", date_to="2026-01-01")


    def test_custom_date_range_includes_both_endpoints(self):
        records = [
            {"id": "a", "date": "2026-01-01", "samples": [{"id": "sa", "dataset": "routine",
             "tests": [{"test": "Leptospira PCR", "result1": "Positive", "result_date": "2026-01-01"}]}]},
            {"id": "b", "date": "2026-07-01", "samples": [{"id": "sb", "dataset": "routine",
             "tests": [{"test": "Leptospira PCR", "result1": "Negative", "result_date": "2026-07-01"}]}]},
            {"id": "c", "date": "2026-12-31", "samples": [{"id": "sc", "dataset": "routine",
             "tests": [{"test": "Leptospira PCR", "result1": "Negative", "result_date": "2026-12-31"}]}]},
            {"id": "d", "date": "2027-01-01", "samples": [{"id": "sd", "dataset": "routine",
             "tests": [{"test": "Leptospira PCR", "result1": "Negative", "result_date": "2027-01-01"}]}]},
        ]
        report = aggregate("2026-01", records, date_from="2026-01-01", date_to="2026-12-31")
        self.assertEqual(report["total_completed_tests"], 3)
        pcr = next(s for s in report["sections"] if s["id"] == "pcr1")
        lepto = next(row for row in pcr["rows"] if row["name"] == "Leptospira")
        self.assertEqual((lepto["completed"], lepto["positive"]), (3, 1))

    def test_custom_date_range_rejects_reverse_dates(self):
        with self.assertRaises(ValueError):
            aggregate("2026-01", [], date_from="2026-12-31", date_to="2026-01-01")


    def test_all_six_surveillance_datasets_count_cases_once(self):
        datasets = ["diphtheria", "pertussis", "mr_surveillance",
                    "fla", "rabies", "typhoid_surveillance"]
        records = []
        for index, dataset in enumerate(datasets):
            records.append({
                "id": f"case_{index}", "date": "2026-12-03",
                "district": "Kollam", "requesting_institution": "Test Hospital",
                "samples": [{"id": f"sample_{index}", "dataset": dataset,
                             "tests": [
                                 {"id": f"a_{index}", "test": "PCR 1",
                                  "result1": "Positive", "result_date": "2026-12-06"},
                                 {"id": f"b_{index}", "test": "PCR 2",
                                  "result1": "Negative", "result_date": "2026-12-07"},
                             ]}],
            })
        report = aggregate("2026-12", records)
        sections = {s["dataset"]: s for s in report["sections"]
                    if s.get("dataset") in datasets}
        for dataset in datasets:
            self.assertEqual(sections[dataset]["total"], 1, dataset)
            self.assertEqual(sections[dataset]["positives"], 1, dataset)
        self.assertEqual(report["total_completed_tests"], 12)

if __name__=="__main__":
    unittest.main()
