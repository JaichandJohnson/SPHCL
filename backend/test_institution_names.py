"""Regression tests for canonical institution names (no database needed)."""
import unittest

from institution_names import (
    canonical_institution, institution_key, matching_canonical_institutions,
    possible_duplicate_institutions,
)


class InstitutionNamesTests(unittest.TestCase):
    def test_peroorkada_variants(self):
        for name in (
            "DMH Peroorkada", "dmh peroorkkada",
            "District Hospital Peroorkkada", "District Hospital Peroorkada",
            " DMH   PEROORKADA ",
        ):
            with self.subTest(name=name):
                self.assertEqual(
                    canonical_institution(name), "District Hospital Peroorkada"
                )

    def test_sat_variations(self):
        for name in ("SAT", "sat hospital", "S.A.T. Hospital", "Sree Avittom Thirunal Hospital"):
            with self.subTest(name=name):
                self.assertEqual(canonical_institution(name), "SAT Hospital")

    def test_thycaud_variations(self):
        for name in (
            "W&C Thycaud", "W&C thycaud ", "Women & Children Hospital, Thycaud",
            "Women & Children's Hospital, Thycaud",
            "Women and Children Hospital, Thycaud",
        ):
            with self.subTest(name=name):
                self.assertEqual(
                    canonical_institution(name), "Women and Children Hospital, Thycaud"
                )

    def test_different_hospitals_never_merge(self):
        self.assertNotEqual(
            canonical_institution("SAT Hospital"),
            canonical_institution("W&C Thycaud"),
        )

    def test_unknown_institutions_are_not_fuzzy_matched(self):
        self.assertEqual(canonical_institution("TH Fort"), "TH Fort")
        self.assertEqual(canonical_institution("SATELLITE HOSPITAL"), "SATELLITE HOSPITAL")
        self.assertEqual(canonical_institution("W&C, somewhere else"), "W&C, somewhere else")

    def test_search_legacy_names_matches_canonical(self):
        self.assertIn("District Hospital Peroorkada", matching_canonical_institutions("DMH"))
        self.assertIn("Women and Children Hospital, Thycaud", matching_canonical_institutions("W&C"))
        self.assertIn("SAT Hospital", matching_canonical_institutions("s.a.t"))
        self.assertNotIn(
            "Women and Children Hospital, Thycaud",
            matching_canonical_institutions("SAT"),
        )

    def test_possible_duplicate_suggestions_do_not_confuse_distinct_locations(self):
        options = [
            "ASTER MIMS ,KANNUR", "ASTER MIMS KANNUR",
            "District Hospital Kannur", "District Hospital Peroorkada",
            "CHC Kanyakulangara", "CHC Kallara",
        ]
        self.assertEqual(
            [r["value"] for r in possible_duplicate_institutions(
                "ASTER MIMS ,KANNUR", options)],
            ["ASTER MIMS KANNUR"],
        )
        self.assertNotIn(
            "District Hospital Peroorkada",
            [r["value"] for r in possible_duplicate_institutions(
                "District Hospital Kannur", options)],
        )
        self.assertNotIn(
            "CHC Kallara",
            [r["value"] for r in possible_duplicate_institutions(
                "CHC Kanyakulangara", options)],
        )

    def test_known_aliases_suggest_their_exact_canonical_hospital(self):
        options = ["District Hospital Peroorkada", "SAT Hospital",
                   "Women and Children Hospital, Thycaud"]
        self.assertEqual(
            [r["value"] for r in possible_duplicate_institutions("DMH Peroorkada", options)],
            ["District Hospital Peroorkada"],
        )

    def test_whitespace_and_punctuation_compare_normalized(self):
        self.assertEqual(institution_key(" W & C,  Thycaud "), "w c thycaud")


if __name__ == "__main__":
    unittest.main()
