"""SMO monthly laboratory reporting: result-completion cohort and slide-table layout.

The published conference counts are recalculated from each test's saved
result_date, never from its patient registration date.
"""
from collections import Counter, defaultdict
from institution_names import canonical_institution
from datetime import date, timedelta
import re

PCR_1 = [
    "Hepatitis B Virus quantitation", "Hepatitis C Virus quantitation",
    "Cytomegalovirus", "Scrub Typhus", "Leptospira", "Viral gastroenteritis",
    "Varicella Zoster Virus", "Chikungunya virus", "Mumps Virus",
]
PCR_2 = [
    "Epstein Barr Virus", "Herpes Simplex Virus", "Influenza",
    "Respiratory Viral panel", "Viral encephalitis Panel", "Zika Virus",
    "Dengue", "Covid", "West Nile Virus", "Japanese encephalitis Virus",
    "Enterovirus",
]
VPD_1 = [
    "HBe Ag", "Anti HBe", "CA 19.9", "Anti HBc Total",
    "HBc IgM", "H. pylori IgG", "CMV IgG", "CMV IgM", "Rubella IgG",
    "Rubella IGM", "Toxoplasma Ig G", "Toxoplasma Ig M",
]
VPD_2 = [
    "EBV VCA IgM", "Zika virus IgM ELISA", "Japanese Encephalitis IgM ELISA",
    "West Nile virus IgM ELISA", "Hantavirus IgM ELISA",
    "Mycoplasma pneumoniae IgM ELISA",
]
PCR_KEYS = PCR_1 + PCR_2
VPD_KEYS = VPD_1 + VPD_2
ALIASES = {
    "Hepatitis B Virus quantitation": ["hbv dna", "hepatitis b virus quantitative", "hbv viral load"],
    "Hepatitis C Virus quantitation": ["hcv rna", "hcv viral load"],
    "Cytomegalovirus": ["cytomegalovirus pcr", "cmv pcr", "cmv dna"],
    "Scrub Typhus": ["scrub typhus pcr"],
    "Leptospira": ["leptospira pcr", "leptospirosis pcr"],
    "Viral gastroenteritis": ["viral gastroenteritis panel"],
    "Varicella Zoster Virus": ["vzv pcr", "varicella zoster pcr"],
    "Chikungunya virus": ["chikungunya pcr", "chikungunya rt pcr"],
    "Mumps Virus": ["mumps pcr", "mumps rt pcr"],
    "Epstein Barr Virus": ["ebv pcr", "epstein barr virus pcr", "ebv dna"],
    "Herpes Simplex Virus": ["hsv pcr", "herpes simplex virus pcr", "hsv 1 2 pcr"],
    "Influenza": ["influenza pcr", "influenza a pcr", "influenza b pcr", "influenza rt pcr"],
    "Respiratory Viral panel": ["respiratory viral panel", "respiratory panel"],
    "Viral encephalitis Panel": ["viral encephalitis panel", "encephalitis panel"],
    "Zika Virus": ["zika pcr"],
    "Dengue": ["dengue pcr", "dengue rt pcr", "dengue ns1"],
    "Covid": ["covid 19 pcr", "sars cov 2", "rt pcr sars cov 2"],
    "West Nile Virus": ["west nile pcr"],
    "Japanese encephalitis Virus": ["japanese encephalitis pcr", "je virus pcr"],
    "Enterovirus": ["enterovirus pcr"],
    "HBe Ag": ["hbeag", "hbe ag"],
    "Anti HBe": ["anti hbe", "hbe antibody", "anti hbeag"],

    "CA 19.9": ["ca 19 9"],
    "Anti HBc Total": ["anti hbc total", "hbc total", "anti hbc total antibody"],
    "HBc IgM": ["hbc igm", "anti hbc igm"],
    "H. pylori IgG": ["h pylori igg", "helicobacter pylori igg"],
    "CMV IgG": ["cmv igg", "cytomegalovirus igg"],
    "CMV IgM": ["cmv igm", "cytomegalovirus igm"],
    "Rubella IgG": ["rubella igg"],
    "Rubella IGM": ["rubella igm"],
    "Toxoplasma Ig G": ["toxoplasma igg"],
    "Toxoplasma Ig M": ["toxoplasma igm"],
    "EBV VCA IgM": ["ebv vca igm", "ebv igm"],
    "Zika virus IgM ELISA": ["zika igm", "zika virus igm elisa"],
    "Japanese Encephalitis IgM ELISA": ["japanese encephalitis igm", "je igm elisa"],
    "West Nile virus IgM ELISA": ["west nile igm", "west nile virus igm"],
    "Hantavirus IgM ELISA": ["hantavirus igm"],
    "Mycoplasma pneumoniae IgM ELISA": ["mycoplasma pneumoniae igm"],
}
POSITIVE = {"positive", "detected", "reactive", "present", "isolated"}
EXCLUDE = {"", "pending", "not tested", "not done", "not performed", "cancelled", "canceled"}
DATASETS = {"pertussis", "diphtheria", "typhoid_surveillance", "mr_surveillance", "rabies", "fla"}
# All dedicated surveillance sections display case counts, not assay counts.
# A case is a distinct patient record with a reportable completed assay or panel
# dated in the selected period. Routine/VPD sections remain assay/panel counts.
PATIENT_SURVEILLANCE = DATASETS
NVHCP_QUANTITATION_TESTS = {"Hepatitis B Virus quantitation", "Hepatitis C Virus quantitation"}
# Invalid report-template label, not a synonym for HBsAg or Anti HBs titre.
INVALID_TEST_NAMES = {"ahbs"}
DISTRICT_ALIASES = {
    "thiruvananthapuram": "Trivandrum", "trivandrum": "Trivandrum",
    "pathananamthitta": "Pathanamthitta", "kozhikkode": "Kozhikode",
    "kasargod": "Kasaragod",
}
SECTIONS = [
    {"id": "pcr1", "title": "PCR Laboratory (1)", "kind": "test", "rows": PCR_1},
    {"id": "pcr2", "title": "PCR Laboratory (2)", "kind": "test", "rows": PCR_2},
    {"id": "vpd1", "title": "VPD Laboratory (1)", "kind": "test", "rows": VPD_1},
    {"id": "vpd2", "title": "VPD Laboratory (2)", "kind": "test", "rows": VPD_2},
    {"id": "pertussis", "title": "Pertussis Surveillance", "kind": "district", "dataset": "pertussis"},
    {"id": "diphtheria", "title": "Diphtheria Surveillance", "kind": "district", "dataset": "diphtheria"},
    {"id": "typhoid", "title": "Typhoid Surveillance", "kind": "hospital", "dataset": "typhoid_surveillance"},
    {"id": "mr", "title": "Measles–Rubella Surveillance", "kind": "mr", "dataset": "mr_surveillance"},
    {"id": "rabies", "title": "National Rabies Control Programme", "kind": "district", "dataset": "rabies"},
    {"id": "fla", "title": "Amoebic Meningoencephalitis (CSF)", "kind": "district", "dataset": "fla"},
]


def norm(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


ALIAS_INDEX = {}
for label in PCR_KEYS + VPD_KEYS:
    for alias in [label] + ALIASES.get(label, []):
        key = norm(alias)
        if key in ALIAS_INDEX and ALIAS_INDEX[key] != label:
            raise ValueError("Overlapping monthly report alias: " + alias)
        ALIAS_INDEX[key] = label


def month_bounds(month):
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(month or "")):
        raise ValueError("Month must be YYYY-MM")
    start = date.fromisoformat(month + "-01")
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    return start.isoformat(), end.isoformat()


def bucket(test):
    result = norm(test.get("result1") or "")
    extra = norm(test.get("result2") or "")
    if result in EXCLUDE:
        if result:
            return "excluded"
        if not extra or extra in EXCLUDE:
            return "excluded"
    if result in POSITIVE or extra in POSITIVE or result.startswith("positive ") or result.startswith("detected "):
        return "positive"
    if result == "negative" or result == "not detected" or result == "non reactive":
        return "negative"
    return "other" if result or extra else "excluded"


def completed(test, start, end):
    stamp = str(test.get("result_date") or "")[:10]
    return start <= stamp < end and bucket(test) != "excluded"


def clean_group(value, district=True):
    value = re.sub(r"\s+", " ", str(value or "").strip())
    if not value:
        return "Not specified"
    if district:
        return DISTRICT_ALIASES.get(value.casefold(), value.title())
    return canonical_institution(value)


def panel_completions(sample, start, end):
    """One event per fully completed assigned panel, including positive targets.

    The panel is attributed to the month of its last component result. A
    positive component from an earlier month is still included in its remarks.
    """
    tests = sample.get("tests") or []
    events = []
    seen_panels = set()
    for panel in sample.get("assigned_panels") or []:
        names = list(dict.fromkeys(norm(n) for n in panel.get("tests") or [] if norm(n)))
        if not names:
            continue
        panel_key = str(panel.get("panel_id") or "").strip() or (
            norm(panel.get("panel_name")), tuple(names)
        )
        if panel_key in seen_panels:
            continue
        seen_panels.add(panel_key)
        parts = []
        for name in names:
            matches = [t for t in tests if norm(t.get("test")) == name]
            if not matches:
                parts = []
                break
            parts.append(matches[0])
        if not parts or any(bucket(t) == "excluded" or not t.get("result_date") for t in parts):
            continue
        done_at = max(str(t["result_date"])[:10] for t in parts)
        if not start <= done_at < end:
            continue
        positives = [
            str(t.get("test") or "").strip()
            for t in parts if bucket(t) == "positive"
        ]
        events.append({
            "test": panel.get("panel_name") or "Panel",
            "result1": "Positive" if positives else "Negative",
            "result2": "", "result_date": done_at,
            "_is_panel": True, "_positive_components": positives,
        })
    return events

def panel_component_only(test, sample):
    """A panel component is not also a standalone test unless separately assigned."""
    name = norm(test.get("test"))
    is_component = any(
        name == norm(component)
        for panel in sample.get("assigned_panels") or []
        for component in panel.get("tests") or []
    )
    if not is_component:
        return False
    # Manual/mapping source means a genuinely separate standalone assignment.
    # Legacy records without source metadata rely on panel membership.
    return not any(
        isinstance(src, dict) and norm(src.get("type")) in {"manual", "mapping"}
        for src in test.get("sources") or []
    )


def aggregate(month, records, catalogue=None, *, date_from=None, date_to=None):
    # The legacy month remains supported; explicit dates permit annual/custom periods.
    if date_from is not None or date_to is not None:
        if not date_from or not date_to:
            raise ValueError("Both from and to dates are required")
        try:
            first, last = date.fromisoformat(date_from), date.fromisoformat(date_to)
        except (TypeError, ValueError) as error:
            raise ValueError("Dates must use YYYY-MM-DD") from error
        if first > last:
            raise ValueError("From date cannot be after To date")
        start, end = first.isoformat(), (last + timedelta(days=1)).isoformat()
    else:
        start, end = month_bounds(month)
    # Counts are keyed by laboratory dataset: similarly named assays in
    # Routine and Special Serology are never added to the wrong section.
    counts = {(ds, name): {"name": name, "completed": 0, "positive": 0, "remarks": ""}
              for ds, labels in (("routine", PCR_KEYS), ("special_serology", VPD_KEYS))
              for name in labels}
    extra_names = {"routine": set(), "special_serology": set()}
    catalogue = catalogue or {}
    for ds in ("routine", "special_serology"):
        for raw_name in catalogue.get(ds, []):
            name = str(raw_name or "").strip()
            if not name or norm(name) in INVALID_TEST_NAMES:
                continue
            mapped = ALIAS_INDEX.get(norm(name))
            allowed = PCR_KEYS if ds == "routine" else VPD_KEYS
            label = mapped if mapped in allowed else name
            counts.setdefault((ds, label), {"name": label, "completed": 0, "positive": 0, "remarks": ""})
            if label not in allowed:
                extra_names[ds].add(label)
    surveillance = {key: defaultdict(lambda: {
        "samples": set(), "patients": set(), "positive_patients": set(),
        "measles_patients": set(), "rubella_patients": set(),
        "completed_tests": 0, "positive_tests": 0, "organisms": Counter(),
    }) for key in DATASETS}
    completed_tests = 0
    seen_test_ids = set()
    for record_index, record in enumerate(records):
        patient_key = str(record.get("id") or f"record_{record_index}")
        samples = record.get("samples") or ([{"id": "legacy", "dataset": record.get("dataset"),
                                            "lab_number": record.get("lab_number"),
                                            "sample_type": record.get("sample_type"),
                                            "tests": record.get("tests") or []}] if record.get("tests") else [])
        for si, sample in enumerate(samples):
            ds = norm(sample.get("dataset") or record.get("dataset")).replace(" ", "_")
            key = (patient_key, str(sample.get("id") or si))
            finished = []
            for ti, test in enumerate(sample.get("tests") or []):
                if not completed(test, start, end):
                    continue
                test_key = (key, str(test.get("id") or ti))
                if test_key in seen_test_ids:
                    continue
                seen_test_ids.add(test_key)
                finished.append(test)
                completed_tests += 1
            if not finished:
                continue
            panel_events = panel_completions(sample, start, end)
            completed_panel_labels = {norm(t["test"]) for t in panel_events}
            standalone_events = [
                t for t in finished
                if not panel_component_only(t, sample)
                and norm(t.get("test")) not in completed_panel_labels
            ]
            report_events = standalone_events + panel_events
            if not report_events:
                continue
            district = clean_group(record.get("district"))
            hospital = clean_group(record.get("requesting_institution"), False)
            if ds in surveillance:
                group_name = hospital if ds == "typhoid_surveillance" else district
                data = surveillance[ds][group_name]
                data["samples"].add(key)
                data["completed_tests"] += len(report_events)
                data["positive_tests"] += sum(bucket(t) == "positive" for t in report_events)
                if ds in PATIENT_SURVEILLANCE:
                    data["patients"].add(patient_key)
                    if any(bucket(t) == "positive" for t in report_events):
                        data["positive_patients"].add(patient_key)
                if ds == "mr_surveillance":
                    for t in report_events:
                        if bucket(t) != "positive":
                            continue
                        names = t.get("_positive_components") if t.get("_is_panel") else [t.get("test")]
                        for name in names:
                            if "measles" in norm(name):
                                data["measles_patients"].add(patient_key)
                            if "rubella" in norm(name):
                                data["rubella_patients"].add(patient_key)
                for t in report_events:
                    if bucket(t) != "positive":
                        continue
                    if t.get("_is_panel"):
                        # Report every positive assay in a panel, once per panel.
                        data["organisms"].update(t.get("_positive_components") or [])
                        continue
                    organism = str(t.get("result2") or "").strip()
                    if not organism or norm(organism) in POSITIVE or norm(organism) in {"negative", "not detected"}:
                        organism = str(t.get("test") or "").strip() if ds == "fla" else ""
                    if organism:
                        data["organisms"][organism] += 1
            for t in report_events:
                name = str(t.get("test") or "").strip()
                if not name or norm(name) in INVALID_TEST_NAMES:
                    continue
                if ds not in {"routine", "special_serology"}:
                    # Dedicated surveillance datasets keep their original tables.
                    continue
                allowed = PCR_KEYS if ds == "routine" else VPD_KEYS
                mapped = ALIAS_INDEX.get(norm(name))
                label = mapped if mapped in allowed else name
                row = counts.setdefault((ds, label),
                    {"name": label, "completed": 0, "positive": 0, "remarks": ""})
                if label not in allowed:
                    extra_names[ds].add(label)
                row["completed"] += 1
                if label in NVHCP_QUANTITATION_TESTS and sample.get("nvhcp_program") and not t.get("_is_panel"):
                    # Count the patient once per assay, even if repeated across samples.
                    row.setdefault("_nvhcp_patients", set()).add(patient_key)
                if bucket(t) == "positive":
                    row["positive"] += 1
                    if t.get("_is_panel"):
                        row.setdefault("_panel_positive_details", Counter()).update(
                            t.get("_positive_components") or []
                        )
                    elif ds == "routine":
                        extra = str(t.get("result2") or "").strip()
                        if extra and norm(extra) not in POSITIVE:
                            row.setdefault("_details", Counter())[extra] += 1
    sections = []
    for definition in SECTIONS:
        sid = definition["id"]
        if definition["kind"] == "test":
            rows = []
            ds = "routine" if sid.startswith("pcr") else "special_serology"
            names = list(definition["rows"])
            if sid in {"pcr2", "vpd2"}:
                # New catalogue assays (including zero-completion tests) follow
                # the original conference slide list alphabetically.
                names.extend(sorted(extra_names[ds], key=str.casefold))
            for label in names:
                entry = counts[(ds, label)]
                panel_detail = entry.get("_panel_positive_details", Counter())
                remarks = "; ".join(
                    f"{name} ({qty})" for name, qty in panel_detail.most_common()
                )
                if label in NVHCP_QUANTITATION_TESTS:
                    remarks = f"NVHCP patients: {len(entry.get('_nvhcp_patients', set()))}"
                elif not panel_detail and ds == "routine":
                    detail = entry.get("_details", Counter())
                    remarks = "; ".join(
                        f"{name} ({qty})" for name, qty in detail.most_common(4)
                    )
                rows.append({"name": label, "completed": entry["completed"],
                             "positive": entry["positive"], "remarks": remarks})
            sections.append({**definition, "rows": rows, "total": sum(x["completed"] for x in rows),
                             "positives": sum(x["positive"] for x in rows)})
            continue
        ds = definition["dataset"]
        rows = []
        for group, data in sorted(surveillance[ds].items(), key=lambda item: item[0]):
            if ds in PATIENT_SURVEILLANCE:
                completed_count = len(data["patients"])
                positives = len(data["positive_patients"])
            else:
                completed_count = data["completed_tests"]
                positives = data["positive_tests"]
            measles = len(data["measles_patients"])
            rubella = len(data["rubella_patients"])
            remarks = "; ".join(f"{name} ({qty})" for name, qty in data["organisms"].most_common(3))
            rows.append({"name": group, "completed": completed_count,
                         "positive": positives, "measles": measles,
                         "rubella": rubella, "samples": len(data["samples"]), "remarks": remarks})
        sections.append({**definition, "rows": rows,
                         "total": sum(row["completed"] for row in rows),
                         "positives": sum(row["positive"] for row in rows),
                         "measles": sum(row["measles"] for row in rows),
                         "rubella": sum(row["rubella"] for row in rows)})
    return {"month": month, "start": start, "end_exclusive": end,
            "completion_basis": "Saved test result date; Not Tested, pending and undated tests excluded",
            "total_completed_tests": completed_tests,
            "sections": sections,
            "notes": [
                "PCR/VPD tables count completed standalone tests or complete panel occurrences, not duplicate panel components.",
                "Diphtheria, Pertussis, MR, FLA, Rabies and Typhoid report distinct patient cases with completed results in the period (by result date); positives are distinct positive cases.",
                "All registered records in the period (including pending cases) are shown separately in the report summary.",
                "A panel is counted only when every configured component has a performed result; its completion month is the latest component result date.",
                "Results are live data, not a locked historical snapshot. Subsequent corrections can change monthly figures.",
                "All configured Routine tests are listed under PCR and all Special Serology tests under VPD, even when not performed this month.",
                "All assigned panels (including FLA and surveillance) count as one complete panel instead of counting panel-only components separately.",
                "Remarks list positive component tests and their counts for each completed panel.",
                "Standalone Special Serology remarks are blank; HBV/HCV quantitation remarks show distinct NVHCP patients only.",
                "Review test names, panel versus component counts, and clinical remarks before submitting the conference report.",
            ]}
