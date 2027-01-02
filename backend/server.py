from fastapi import FastAPI, APIRouter, HTTPException, Depends, Request, Response, UploadFile, File
from fastapi.responses import StreamingResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ReturnDocument
import os
import copy
import io
import logging
import uuid
import re
import httpx
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
import pandas as pd
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from admin_backdate_rules import AdminBackdateError, validate_admin_backdate_override, preserves_authorized_backdated_registration, preserves_registration_identity
from institution_names import (canonical_institution, institution_key, CANONICAL_NAMES,
    matching_canonical_institutions, is_known_institution, possible_duplicate_institutions)
from institution_reconciliation import reconcile_institution_counts
from backup_service import register_backup, perform_backup
from sample_removal_rules import SampleRemovalError, plan_registered_sample_removal
from test_removal_rules import TestRemovalError, plan_registered_test_removal, review_registered_test_removal
from smo_report import aggregate as aggregate_smo, month_bounds as smo_month_bounds
from smo_report_export import build_pptx as build_smo_pptx, build_xlsx as build_smo_xlsx
from report_validations import performed_assay_in_period, tat_point_in_date_range, suspicious_tat_days

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

mongo_url = os.environ["MONGO_URL"]
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ["DB_NAME"]]

app = FastAPI()
api_router = APIRouter(prefix="/api")

# ---------- Constants ----------
KERALA_DISTRICTS = [
    "Trivandrum", "Thiruvananthapuram", "Kollam", "Pathanamthitta", "Alappuzha",
    "Kottayam", "Idukki", "Ernakulam", "Thrissur", "Palakkad",
    "Malappuram", "Kozhikode", "Wayanad", "Kannur", "Kasaragod",
]

DEFAULT_SAMPLE_TYPES = [
    "Nasopharyngeal Swab", "Oropharyngeal Swab", "Serum", "Plasma",
    "Whole Blood", "CSF", "Urine", "Sputum",
]

DEFAULT_DATASETS = [
    {"key": "routine", "name": "Routine", "prefix": "MDS", "next_number": 1, "active": True},
    {"key": "mr_surveillance", "name": "MR Surveillance", "prefix": "MR", "next_number": 1, "active": True},
    {"key": "diphtheria", "name": "Diphtheria", "prefix": "WD", "next_number": 1, "active": True},
    {"key": "pertussis", "name": "Pertussis", "prefix": "WP", "next_number": 1, "active": True},
    {"key": "rabies", "name": "Rabies", "prefix": "R", "next_number": 1, "active": True},
    {"key": "fla", "name": "FLA", "prefix": "FLA", "next_number": 1, "active": True},
    {"key": "special_serology", "name": "Special Serology", "prefix": "VPD", "next_number": 1, "active": True},
    {"key": "typhoid_surveillance", "name": "Typhoid Surveillance", "prefix": "TSP", "next_number": 1, "active": True},
]

DEFAULT_TESTS_BY_DATASET = {
    "routine": ["RT-PCR SARS-CoV-2", "Dengue NS1", "H1N1 RT-PCR", "HIV Viral Load", "HCV RNA", "HBV DNA", "Tuberculosis PCR"],
    "mr_surveillance": ["Measles IgM", "Rubella IgM", "Measles RT-PCR", "Rubella RT-PCR"],
    "diphtheria": ["Diphtheria Culture", "Diphtheria PCR"],
    "pertussis": ["Pertussis PCR", "Pertussis Culture"],
    "rabies": ["Rabies DFA", "Rabies PCR", "Rabies Antibody"],
    "fla": ["FLA Microscopy", "FLA PCR", "Acanthamoeba PCR", "Naegleria PCR"],
    "special_serology": ["VPD Serology", "Varicella IgM", "Mumps IgM", "JE IgM"],
    "typhoid_surveillance": ["Salmonella Typhi Culture", "Typhoid PCR", "Widal Test"],
}

VALID_RESULT_VALUES = {"", "Positive", "Negative", "Indeterminate", "Equivocal", "Other", "Pending", "Not Tested", "Not Done"}

# ---------- Models ----------
class ResultItem(BaseModel):
    """Backward-compatible old result item."""
    name: str
    value: Optional[str] = None


class TestSourceItem(BaseModel):
    type: str  # manual | mapping | panel
    id: Optional[str] = None
    name: Optional[str] = None


class AssignedPanelItem(BaseModel):
    panel_id: str
    panel_name: str
    tests: List[str] = Field(default_factory=list)


class TestResultItem(BaseModel):
    id: str = Field(default_factory=lambda: f"test_{uuid.uuid4().hex[:12]}")
    test: str
    result1: Optional[str] = None
    result2: Optional[str] = None
    result_date: Optional[str] = None
    remarks: Optional[str] = None
    sources: List[TestSourceItem] = Field(default_factory=list)


class SampleItem(BaseModel):
    id: str = Field(default_factory=lambda: f"sample_{uuid.uuid4().hex[:12]}")
    dataset: Optional[str] = None
    lab_number: Optional[str] = None
    epid_number: Optional[str] = None
    sample_type: str
    tests: List[TestResultItem] = Field(default_factory=list)
    assigned_panels: List[AssignedPanelItem] = Field(default_factory=list)
    nvhcp_program: bool = False
    sample_quality: Optional[str] = None
    transport_condition: Optional[str] = None
    remarks: Optional[str] = None


class SampleTestMapping(BaseModel):
    sample_type: str
    tests: List[str] = Field(default_factory=list)
    auto_assign: bool = False
    panels: List[str] = Field(default_factory=list)
    auto_assign_panels: bool = False


class DatasetMaster(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str
    name: str
    prefix: str
    next_number: int = 1
    active: bool = True
    tests: List[str] = Field(default_factory=list)
    sample_types: List[str] = Field(default_factory=list)
    sample_mappings: List[SampleTestMapping] = Field(default_factory=list)


class PanelMaster(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: Optional[str] = None
    name: str
    dataset: str
    tests: List[str] = Field(default_factory=list)
    active: bool = True



class TatThresholdPayload(BaseModel):
    dataset: str
    test: str
    threshold_days: float
    item_type: str = "test"


class TatThresholdBulkItem(BaseModel):
    test: str
    threshold_days: Optional[float] = None
    item_type: str = "test"


class TatThresholdBulkPayload(BaseModel):
    dataset: str
    items: List[TatThresholdBulkItem] = Field(default_factory=list)

class LabRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    patient_id: str = ""
    dataset: str = "routine"
    lab_number: str = ""
    date: str
    name: str
    age: Optional[int] = Field(default=None, ge=0, le=150)
    age_years: Optional[int] = Field(default=None, ge=0, le=150)
    age_months: Optional[int] = Field(default=None, ge=0, le=11)
    age_days: Optional[int] = Field(default=None, ge=0, le=30)
    sex: Optional[str] = None
    district: str = "Trivandrum"
    requesting_institution: Optional[str] = None
    epid_number: Optional[str] = None
    mr_patient_number: Optional[int] = None
    mr_sequence_year: Optional[int] = None
    rabies_patient_number: Optional[int] = None
    rabies_sequence_year: Optional[int] = None
    pertussis_patient_number: Optional[int] = None
    pertussis_sequence_year: Optional[int] = None
    samples: List[SampleItem] = Field(default_factory=list)
    remarks: Optional[str] = None
    created_by: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    # Legacy fields retained while older frontend pages are being migrated.
    sample_type: str = ""
    tests: List[TestResultItem] = Field(default_factory=list)
    test: Optional[str] = None
    results: List[ResultItem] = Field(default_factory=list)
    result_date: Optional[str] = None


class LabRecordCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    dataset: str = "routine"
    lab_number: Optional[str] = None
    date: str
    name: str
    age: Optional[int] = Field(default=None, ge=0, le=150)
    age_years: Optional[int] = Field(default=None, ge=0, le=150)
    age_months: Optional[int] = Field(default=None, ge=0, le=11)
    age_days: Optional[int] = Field(default=None, ge=0, le=30)
    sex: Optional[str] = None
    district: str = "Trivandrum"
    requesting_institution: Optional[str] = None
    epid_number: Optional[str] = None
    mr_patient_number: Optional[int] = None
    mr_sequence_year: Optional[int] = None
    rabies_patient_number: Optional[int] = None
    rabies_sequence_year: Optional[int] = None
    pertussis_patient_number: Optional[int] = None
    pertussis_sequence_year: Optional[int] = None
    samples: List[SampleItem] = Field(default_factory=list)
    auto_assign_tests: bool = False
    admin_backdate_override: bool = False
    admin_backdate_reason: Optional[str] = None
    remarks: Optional[str] = None

    # Backward-compatible old fields.
    sample_type: Optional[str] = None
    tests: List[TestResultItem] = Field(default_factory=list)
    test: Optional[str] = None
    results: List[ResultItem] = Field(default_factory=list)
    result_date: Optional[str] = None


class LabRecordUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    expected_updated_at: Optional[str] = None  # optimistic edit-version check
    dataset: Optional[str] = None
    lab_number: Optional[str] = None
    date: Optional[str] = None
    name: Optional[str] = None
    age: Optional[int] = Field(default=None, ge=0, le=150)
    age_years: Optional[int] = Field(default=None, ge=0, le=150)
    age_months: Optional[int] = Field(default=None, ge=0, le=11)
    age_days: Optional[int] = Field(default=None, ge=0, le=30)
    sex: Optional[str] = None
    district: Optional[str] = None
    requesting_institution: Optional[str] = None
    epid_number: Optional[str] = None
    samples: Optional[List[SampleItem]] = None
    auto_assign_tests: Optional[bool] = None
    remarks: Optional[str] = None

    # Backward-compatible old fields.
    sample_type: Optional[str] = None
    tests: Optional[List[TestResultItem]] = None
    test: Optional[str] = None
    results: Optional[List[ResultItem]] = None
    result_date: Optional[str] = None


class AdminResultCorrectionItem(BaseModel):
    sample_id: str
    test_id: Optional[str] = None
    test: str
    result1: Optional[str] = None
    result2: Optional[str] = None
    result_date: Optional[str] = None
    remarks: Optional[str] = None


class AdminResultCorrectionPayload(BaseModel):
    corrections: List[AdminResultCorrectionItem] = Field(default_factory=list)


class BulkResultPayload(BaseModel):
    ids: List[str]
    test: str
    result1: Optional[str] = None
    result2: Optional[str] = None
    result_date: Optional[str] = None
    remarks: Optional[str] = None
    sample_id: Optional[str] = None


class OptionItem(BaseModel):
    type: str  # 'test' | 'district' | 'sample_type'
    value: str
    dataset: Optional[str] = None


class MasterUnlockPayload(BaseModel):
    password: str


class RenameOptionPayload(BaseModel):
    type: str
    old_value: str
    new_value: str


# ---------- Helpers ----------
def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_key(value: str) -> str:
    return str(value or "").strip().lower().replace(" ", "_").replace("-", "_")


def normalize_date(value: Any) -> str:
    if value is None or pd.isna(value):
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    if not text:
        return ""
    # Pandas often gives timestamps as strings.
    try:
        parsed = pd.to_datetime(text, errors="raise")
        return parsed.strftime("%Y-%m-%d")
    except Exception:
        return text[:10]


def _strict_lab_date(value: Any, label: str = "Date") -> str:
    """Validate a calendar date without permissive pandas date interpretation."""
    text = str(value or "").strip()
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d")
        if parsed.strftime("%Y-%m-%d") != text:
            raise ValueError()
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{label} must be a valid YYYY-MM-DD date")
    return text


def _validate_result_dates(registration_date: str, samples: list, legacy_date=None) -> None:
    registration_date = _strict_lab_date(registration_date, "Registration date")
    dates = [("Record result date", legacy_date)]
    for sample in samples or []:
        for test in sample.get("tests") or []:
            dates.append((f"Result date for {test.get('test') or 'test'}", test.get("result_date")))
    for label, value in dates:
        if value is None or str(value).strip() == "":
            continue
        date = _strict_lab_date(value, label)
        if date < registration_date:
            raise HTTPException(status_code=400, detail=f"{label} ({date}) cannot precede registration date ({registration_date})")


def _number_year(lab_number: str):
    """Parse the trailing annual sequence; sample-type prefixes share a dataset sequence."""
    match = re.search(r"(\d+)\s*/\s*(\d{2}|\d{4})\s*$", str(lab_number or ""))
    if not match:
        return None
    year = int(match.group(2))
    return int(match.group(1)), (year + 2000 if year < 100 else year)


async def _check_lab_date_order(date: str, samples: list, exclude_id: str = None) -> None:
    """Check existing annual sequences in each dataset, including edit predecessors/successors.

    This is a preflight check, not a database transaction/locking mechanism.
    """
    date = _strict_lab_date(date, "Registration date")
    by_dataset = {}
    for sample in samples:
        dataset = normalize_key(sample.get("dataset") or "routine")
        parsed = _number_year(sample.get("lab_number"))
        by_dataset.setdefault(dataset, []).append(parsed)
    for dataset, entries in by_dataset.items():
        # A newly allocated number always follows all previously allocated numbers.
        years = {item[1] for item in entries if item}
        if not years:
            years = {lab_year()}
        cursor = db.records.find(
            {"$or": [{"samples.dataset": dataset}, {"dataset": dataset}]},
            {"_id": 0, "id": 1, "date": 1, "samples": 1, "dataset": 1, "lab_number": 1},
        )
        async for record in cursor:
            if exclude_id and str(record.get("id")) == str(exclude_id):
                continue
            previous_date = str(record.get("date") or "")
            try:
                _strict_lab_date(previous_date)
            except HTTPException:
                continue  # Historical invalid dates require separate data cleanup.
            old_samples = record.get("samples") or [{"dataset": record.get("dataset"), "lab_number": record.get("lab_number")}]
            for old in old_samples:
                if normalize_key(old.get("dataset") or record.get("dataset") or "routine") != dataset:
                    continue
                previous = _number_year(old.get("lab_number"))
                if not previous or previous[1] not in years:
                    continue
                for current in entries:
                    if current is None:
                        # New sample: compare against all existing numbers in the current year.
                        if previous[1] == lab_year() and previous_date > date:
                            raise HTTPException(status_code=409, detail=f"Registration date {date} is earlier than existing {dataset} lab number {old.get('lab_number')} dated {previous_date}")
                    elif current[1] == previous[1]:
                        if (previous[0] < current[0] and previous_date > date) or (previous[0] > current[0] and previous_date < date):
                            raise HTTPException(status_code=409, detail=f"Registration date conflicts with {dataset} lab number {old.get('lab_number')} dated {previous_date}")


def _test_dict(item: Any) -> Dict[str, Any]:
    data = item if isinstance(item, dict) else item.model_dump()
    return {
        "id": str(data.get("id") or f"test_{uuid.uuid4().hex[:12]}"),
        "test": str(data.get("test") or "").strip(),
        "result1": data.get("result1"),
        "result2": data.get("result2"),
        "result_date": data.get("result_date"),
        "remarks": data.get("remarks"),
        "sources": [
            source if isinstance(source, dict) else source.model_dump()
            for source in (data.get("sources") or [])
        ],
    }


def _validate_not_tested_reasons(samples, previous_samples=None):
    """Reject newly recorded Not Tested outcomes without a test-level explanation.

    Pre-existing legacy Not Tested results without an explanation are tolerated
    only while that particular result remains unchanged.
    """
    old_by_id = {
        str(sample.get("id")): sample
        for sample in (previous_samples or [])
        if sample.get("id")
    }
    for sample in samples:
        previous = old_by_id.get(str(sample.get("id") or ""), {})
        prior_tests = {
            str(test.get("id")): test
            for test in (previous.get("tests") or [])
            if test.get("id")
        }
        for test in (sample.get("tests") or []):
            result = str(test.get("result1") or "").strip().casefold()
            secondary = str(test.get("result2") or "").strip().casefold()
            if "not tested" not in {result, secondary}:
                continue
            if str(test.get("remarks") or "").strip():
                continue
            old = prior_tests.get(str(test.get("id") or ""), {})
            if (
                old
                and str(old.get("result1") or "").strip().casefold() == result
                and str(old.get("result2") or "").strip().casefold() == secondary
                and not str(old.get("remarks") or "").strip()
            ):
                continue
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Reason is required when Not Tested is selected for "
                    f"{test.get('test') or 'a test'} "
                    f"({sample.get('lab_number') or sample.get('sample_type') or 'sample'})"
                ),
            )


def _validate_tests(tests: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    cleaned = []
    for raw in tests:
        item = _test_dict(raw)
        name = item["test"]
        if not name:
            raise HTTPException(status_code=400, detail="Test name is required")
        key = name.lower()
        if key in seen:
            raise HTTPException(status_code=400, detail=f"Duplicate test in the same sample: {name}")
        seen.add(key)
        # Pending tests must not inherit dates from completed tests.
        if not str(item.get("result1") or "").strip() and not str(item.get("result2") or "").strip():
            item["result_date"] = None
        cleaned.append(item)
    return cleaned


def _tests_from_payload(payload: LabRecordCreate | LabRecordUpdate) -> List[Dict[str, Any]]:
    data = payload.model_dump(exclude_unset=True)
    tests = data.get("tests")
    if tests:
        return [_test_dict(t) for t in tests]
    legacy_test = data.get("test")
    legacy_results = data.get("results") or []
    result_date = data.get("result_date")
    if legacy_test:
        first = legacy_results[0] if legacy_results else {}
        if not isinstance(first, dict):
            first = first.model_dump()
        return [_test_dict({
            "test": legacy_test,
            "result1": first.get("name"),
            "result2": first.get("value"),
            "result_date": result_date,
        })]
    return []


def _dataset_sample_mapping(dataset_doc: Optional[dict], sample_type: str) -> Optional[dict]:
    if not dataset_doc:
        return None
    wanted = str(sample_type or "").strip().lower()
    for mapping in dataset_doc.get("sample_mappings") or []:
        if str(mapping.get("sample_type") or "").strip().lower() == wanted:
            return mapping
    return None


async def _samples_from_payload(
    payload: LabRecordCreate | LabRecordUpdate,
    dataset_doc: Optional[dict] = None,
) -> List[Dict[str, Any]]:
    data = payload.model_dump(exclude_unset=True)
    raw_samples = data.get("samples") or []
    samples = []

    fallback_dataset_key = normalize_key(
        (dataset_doc or {}).get("key")
        or data.get("dataset")
        or "routine"
    )

    for raw in raw_samples:
        sample = raw if isinstance(raw, dict) else raw.model_dump()

        sample_dataset_key = normalize_key(
            sample.get("dataset")
            or fallback_dataset_key
        )
        sample_dataset_doc = await get_dataset(sample_dataset_key)

        sample_type = str(sample.get("sample_type") or "").strip()
        if not sample_type:
            raise HTTPException(
                status_code=400,
                detail="Sample type is required",
            )

        mapping = _dataset_sample_mapping(
            sample_dataset_doc,
            sample_type,
        )
        configured_mappings = (
            sample_dataset_doc.get("sample_mappings") or []
        )

        if configured_mappings and not mapping:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Sample type '{sample_type}' is not configured "
                    f"for dataset '{sample_dataset_doc.get('name', sample_dataset_key)}'"
                ),
            )

        tests = [
            _test_dict(test)
            for test in (sample.get("tests") or [])
        ]

        if not tests and mapping and mapping.get("auto_assign"):
            tests = [
                _test_dict({"test": name})
                for name in (mapping.get("tests") or [])
            ]

        if not tests:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"At least one test is required for sample: "
                    f"{sample_type}"
                ),
            )

        tests = _validate_tests(tests)

        # Explicitly mapped panels are also a valid source of permitted tests.
        # Verify panel membership and contents against the database; do not
        # trust client-supplied panel names or component lists.
        selected_panel_docs = []
        if sample.get("assigned_panels"):
            permitted_ids = set((mapping or {}).get("panels") or [])
            for assignment in sample["assigned_panels"]:
                panel_id = str(assignment.get("panel_id") or "").strip()
                if not panel_id or panel_id not in permitted_ids:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Panel is not permitted for sample: {sample_type}",
                    )
                panel = await db.panels.find_one(
                    {
                        "id": panel_id,
                        "dataset": sample_dataset_doc["key"],
                        "active": {"$ne": False},
                    },
                    {"_id": 0},
                )
                if not panel or not panel.get("tests"):
                    raise HTTPException(
                        status_code=400,
                        detail=f"Assigned panel is unavailable for sample: {sample_type}",
                    )
                selected_panel_docs.append(panel)

        if mapping:
            allowed = {
                str(name).strip().lower()
                for name in (mapping.get("tests") or [])
                if str(name).strip()
            }
            for panel in selected_panel_docs:
                allowed.update(
                    str(name).strip().lower()
                    for name in panel["tests"]
                    if str(name).strip()
                )

            submitted = {
                str(item["test"]).strip().lower()
                for item in tests
            }
            for panel in selected_panel_docs:
                missing = [
                    name for name in panel["tests"]
                    if str(name).strip().lower() not in submitted
                ]
                if missing:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Assigned panel '{panel['name']}' is incomplete: "
                            + ", ".join(missing)
                        ),
                    )

            invalid = [
                item["test"]
                for item in tests
                if item["test"].lower() not in allowed
            ]
            if invalid:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Tests not allowed for {sample_type}: "
                        + ", ".join(invalid)
                    ),
                )

        samples.append(
            {
                "id": str(
                    sample.get("id")
                    or f"sample_{uuid.uuid4().hex[:12]}"
                ),
                "dataset": sample_dataset_doc["key"],
                "lab_number": (
                    str(sample.get("lab_number") or "").strip()
                    or None
                ),
                "epid_number": (
                    str(sample.get("epid_number") or "").strip()
                    or None
                ),
                "sample_type": sample_type,
                "tests": tests,
                "assigned_panels": [
                    panel if isinstance(panel, dict) else panel.model_dump()
                    for panel in (sample.get("assigned_panels") or [])
                ],
                "nvhcp_program": bool(sample.get("nvhcp_program", False)),
                "sample_quality": (
                    str(sample.get("sample_quality") or "").strip()
                    or None
                ),
                "transport_condition": (
                    str(sample.get("transport_condition") or "").strip()
                    or None
                ),
                "remarks": sample.get("remarks"),
            }
        )

    if samples:
        return samples

    # Backward-compatible single-sample payload.
    sample_type = str(data.get("sample_type") or "").strip()
    tests = _tests_from_payload(payload)

    if sample_type:
        fallback_dataset_doc = await get_dataset(fallback_dataset_key)
        mapping = _dataset_sample_mapping(
            fallback_dataset_doc,
            sample_type,
        )

        if not tests and mapping and mapping.get("auto_assign"):
            tests = [
                _test_dict({"test": name})
                for name in (mapping.get("tests") or [])
            ]

        if tests:
            tests = _validate_tests(tests)

            if mapping:
                allowed = {
                    str(name).strip().lower()
                    for name in (mapping.get("tests") or [])
                    if str(name).strip()
                }
                invalid = [
                    item["test"]
                    for item in tests
                    if item["test"].lower() not in allowed
                ]
                if invalid:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Tests not allowed for {sample_type}: "
                            + ", ".join(invalid)
                        ),
                    )

            return [
                {
                    "id": f"sample_{uuid.uuid4().hex[:12]}",
                    "dataset": fallback_dataset_doc["key"],
                    "lab_number": (
                        str(data.get("lab_number") or "").strip()
                        or None
                    ),
                    "sample_type": sample_type,
                    "tests": tests,
                    "assigned_panels": [],
                    "remarks": None,
                }
            ]

    return []


def _all_tests(record: dict) -> List[Dict[str, Any]]:
    samples = record.get("samples") or []
    if samples:
        return [test for sample in samples for test in (sample.get("tests") or [])]
    return record.get("tests") or []


def _legacy_from_samples(samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    first_sample = samples[0] if samples else {}
    tests = first_sample.get("tests") or []
    legacy = _legacy_from_tests(tests)
    return {
        "sample_type": first_sample.get("sample_type", ""),
        "tests": tests,
        **legacy,
    }


def _legacy_from_tests(tests: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not tests:
        return {"test": "", "results": [], "result_date": None}
    first = tests[0]
    return {
        "test": first.get("test", ""),
        "results": [{"name": first.get("result1") or "", "value": first.get("result2") or ""}],
        "result_date": first.get("result_date"),
    }


def _serialize_record(doc: dict) -> dict:
    if not doc:
        return doc
    doc.pop("_id", None)
    for key in ("created_at", "updated_at"):
        value = doc.get(key)
        if isinstance(value, datetime):
            doc[key] = value.isoformat()

    if not doc.get("tests"):
        legacy_test = doc.get("test")
        legacy_results = doc.get("results") or []
        if legacy_test:
            doc["tests"] = [_test_dict({
                "test": legacy_test,
                "result1": legacy_results[0].get("name") if legacy_results else None,
                "result2": legacy_results[0].get("value") if legacy_results else None,
                "result_date": doc.get("result_date"),
            })]

    if not doc.get("samples") and (doc.get("sample_type") or doc.get("tests")):
        doc["samples"] = [{
            "id": f"sample_{uuid.uuid4().hex[:12]}",
            "dataset": doc.get("dataset") or "routine",
            "lab_number": doc.get("lab_number") or "",
            "epid_number": doc.get("epid_number"),
            "sample_type": doc.get("sample_type") or "",
            "tests": [_test_dict(t) for t in (doc.get("tests") or [])],
            "assigned_panels": [],
            "remarks": None,
        }]
    else:
        for sample in doc.get("samples") or []:
            sample.setdefault("id", f"sample_{uuid.uuid4().hex[:12]}")
            sample.setdefault(
                "dataset",
                doc.get("dataset") or "routine",
            )
            sample.setdefault("lab_number", "")
            sample.setdefault("epid_number", None)
            sample.setdefault("assigned_panels", [])
            sample["tests"] = [
                _test_dict(test)
                for test in (sample.get("tests") or [])
            ]

    if doc.get("samples"):
        doc.update(_legacy_from_samples(doc["samples"]))
    return doc


async def generate_patient_id() -> str:
    year = lab_year()
    key = f"patient_{year}"
    counter = await db.counters.find_one_and_update(
        {"key": key},
        {"$inc": {"value": 1}, "$setOnInsert": {"key": key}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
        projection={"_id": 0},
    )
    return f"PT-{year}-{int(counter.get('value', 1)):06d}"


CONDITION_REQUIRED_DATASETS = {
    "mr_surveillance",
    "diphtheria",
    "pertussis",
}


def validate_sample_conditions(samples: List[Dict[str, Any]]) -> None:
    for sample in samples:
        dataset = normalize_key(sample.get("dataset") or "")
        if dataset not in CONDITION_REQUIRED_DATASETS:
            continue
        if not str(sample.get("sample_quality") or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Sample Quality is required for this dataset",
            )
        if not str(sample.get("transport_condition") or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Transport Condition is required for this dataset",
            )


async def get_dataset(dataset_key_or_name: str) -> dict:
    key = normalize_key(dataset_key_or_name)
    doc = await db.datasets.find_one({"$or": [{"key": key}, {"name": dataset_key_or_name}]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=400, detail=f"Invalid dataset: {dataset_key_or_name}")
    if doc.get("active") is False:
        raise HTTPException(status_code=400, detail=f"Dataset is inactive: {doc.get('name')}")
    return doc


def lab_year() -> int:
    # Laboratory operates in Kerala; the calendar boundary is IST, not UTC.
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Kolkata")).year


async def _highest_issued_dataset_sequence(dataset_key: str, year: int) -> int:
    """Read-only scan of already assigned lab numbers for one dataset and year.

    Use existing patient/sample identifiers as the safety floor before a rollover.
    Historical records are never modified, and suffixes are parsed by _number_year.
    """
    maximum = 0
    cursor = db.records.find(
        {"$or": [{"samples.dataset": dataset_key}, {"dataset": dataset_key}]},
        {"_id": 0, "dataset": 1, "lab_number": 1, "samples": 1},
    )
    async for record in cursor:
        samples = record.get("samples") or [
            {"dataset": record.get("dataset"), "lab_number": record.get("lab_number")}
        ]
        for sample in samples:
            if not isinstance(sample, dict):
                continue
            sample_dataset = normalize_key(
                sample.get("dataset") or record.get("dataset") or "routine"
            )
            if sample_dataset != dataset_key:
                continue
            parsed = _number_year(sample.get("lab_number"))
            if parsed and parsed[1] == year:
                maximum = max(maximum, parsed[0])
    return maximum


async def _effective_dataset_sequence(ds: dict, year: int) -> int:
    """Preview the next safe number without changing any database counters."""
    if (
        ds.get("sequence_year") == year
        and ds.get("sequence_verified_year") == year
    ):
        return max(1, int(ds.get("next_number") or 1))
    return (await _highest_issued_dataset_sequence(ds["key"], year)) + 1


async def allocate_dataset_sequence(dataset_key: str) -> tuple[int, int, str]:
    """Allocate one annual number atomically, including first-use recovery.

    Existing deployments may have stamped sequence_year to the current year
    without resetting next_number. The verified marker ensures that the first
    allocation with this fix reconciles against numbers actually issued for the
    current year, even if sequence_year already equals the current year.
    """
    year = lab_year()
    for _ in range(20):
        ds = await get_dataset(dataset_key)
        if (
            ds.get("sequence_year") != year
            or ds.get("sequence_verified_year") != year
        ):
            next_number = await _effective_dataset_sequence(ds, year)
            # CAS guards the counter against another simultaneous registration.
            changed = await db.datasets.update_one(
                {
                    "key": ds["key"],
                    "sequence_year": ds.get("sequence_year"),
                    "sequence_verified_year": ds.get("sequence_verified_year"),
                    "next_number": ds.get("next_number", 1),
                },
                {"$set": {
                    "sequence_year": year,
                    "sequence_verified_year": year,
                    "next_number": next_number,
                }},
            )
            if changed.modified_count:
                continue
            continue
        updated = await db.datasets.find_one_and_update(
            {"key": ds["key"], "sequence_year": year, "sequence_verified_year": year},
            {"$inc": {"next_number": 1}},
            return_document=ReturnDocument.AFTER,
            projection={"_id": 0},
        )
        if updated:
            return int(updated["next_number"]) - 1, year, str(updated.get("prefix") or ds["prefix"]).strip()
    raise HTTPException(status_code=503, detail="Unable to allocate lab number; retry")


async def generate_lab_number(dataset_key: str) -> str:
    sequence, year, prefix = await allocate_dataset_sequence(dataset_key)
    return f"{prefix} {sequence}/{year % 100:02d}"


def mr_sample_prefix(sample_type: str) -> str:
    normalized = re.sub(r"\s+", " ", str(sample_type or "").strip().lower())
    if normalized == "serum":
        return "WM S"
    if normalized == "urine":
        return "WM U"
    if normalized == "throat swab":
        return "WM T"
    if normalized in {"nasopharyngeal swab", "naso pharyngeal swab"}:
        return "WM N"
    if normalized == "oropharyngeal swab":
        raise HTTPException(
            status_code=400,
            detail="Oropharyngeal Swab has no configured MR Surveillance lab-number prefix",
        )
    raise HTTPException(
        status_code=400,
        detail=(
            "MR Surveillance lab numbering supports Serum, Urine, "
            "Throat Swab and Nasopharyngeal Swab"
        ),
    )


async def generate_mr_patient_number() -> tuple[int, int]:
    sequence, year, _ = await allocate_dataset_sequence("mr_surveillance")
    return sequence, year


def assign_mr_lab_numbers(
    samples: List[Dict[str, Any]],
    sequence: int,
    year: int,
) -> None:
    for sample in samples:
        if sample.get("dataset") == "mr_surveillance":
            sample["lab_number"] = (
                f"{mr_sample_prefix(sample.get('sample_type'))} {sequence}/{year % 100:02d}"
            )




def pertussis_sample_prefix(sample_type: str) -> str:
    normalized = re.sub(
        r"\s+",
        " ",
        str(sample_type or "").strip().lower(),
    )

    if normalized == "serum":
        return "WP S"

    if normalized in {
        "nasopharyngeal swab",
        "naso pharyngeal swab",
    }:
        return "WP NP"

    raise HTTPException(
        status_code=400,
        detail=(
            "Pertussis patient numbering supports Serum and "
            "Nasopharyngeal Swab"
        ),
    )


async def generate_pertussis_patient_number() -> tuple[int, int, str]:
    sequence, year, prefix = await allocate_dataset_sequence("pertussis")
    return sequence, year, prefix


def assign_pertussis_lab_numbers(
    samples: List[Dict[str, Any]],
    sequence: int,
    master_prefix: str = "WP",
    year: Optional[int] = None,
) -> None:
    base_prefix = str(master_prefix or "WP").strip()

    for sample in samples:
        if sample.get("dataset") != "pertussis":
            continue

        normalized = re.sub(
            r"\s+",
            " ",
            str(sample.get("sample_type") or "").strip().lower(),
        )

        if normalized == "serum":
            sample_prefix = f"{base_prefix} S"
        elif normalized in {
            "nasopharyngeal swab",
            "naso pharyngeal swab",
        }:
            sample_prefix = f"{base_prefix} NP"
        else:
            # Reuse the validation/error message already defined for
            # Pertussis sample types.
            pertussis_sample_prefix(sample.get("sample_type"))
            continue

        sample["lab_number"] = f"{sample_prefix} {sequence}/{(year or lab_year()) % 100:02d}"


def rabies_sample_suffix(sample_type: str) -> str:
    normalized = re.sub(r"\s+", " ", str(sample_type or "").strip().lower())
    aliases = {
        "csf": "C",
        "brain": "B",
        "nuchal biopsy": "T",
        "saliva": "S",
        "conjunctival swab": "CS",
        "corneal swab": "CS",
        "conjunctival/corneal swab": "CS",
        "plasma": "P",
        "serum": "SR",
    }
    if normalized not in aliases:
        raise HTTPException(
            status_code=400,
            detail=(
                "Rabies numbering supports CSF, Brain, Nuchal biopsy, Saliva, "
                "Conjunctival/Corneal swab, Plasma and Serum"
            ),
        )
    return aliases[normalized]


async def generate_rabies_patient_number() -> tuple[int, int]:
    sequence, year, _ = await allocate_dataset_sequence("rabies")
    return sequence, year


def assign_rabies_lab_numbers(samples: List[Dict[str, Any]], sequence: int, year: int) -> None:
    """Assign one patient sequence with the Rabies specimen code attached to R."""
    year_suffix = str(year)[-2:]
    for sample in samples:
        if sample.get("dataset") == "rabies":
            specimen_suffix = rabies_sample_suffix(sample.get("sample_type"))
            sample["lab_number"] = f"R{specimen_suffix} {sequence:03d}/{year_suffix}"


async def get_current_user(request: Request):
    token = request.cookies.get("session_token")
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:]
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    session = await db.user_sessions.find_one({"session_token": token}, {"_id": 0})
    if not session:
        raise HTTPException(status_code=401, detail="Invalid session")

    expires_at = session.get("expires_at")
    try:
        if isinstance(expires_at, str):
            expires_at = datetime.fromisoformat(expires_at)
        if not isinstance(expires_at, datetime):
            raise ValueError("Invalid session expiry")
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        await db.user_sessions.delete_one(
            {"session_token": token}
        )
        raise HTTPException(
            status_code=401,
            detail="Invalid session",
        )

    if expires_at < datetime.now(timezone.utc):
        await db.user_sessions.delete_one(
            {"session_token": token}
        )
        raise HTTPException(
            status_code=401,
            detail="Session expired",
        )

    user = await db.users.find_one({"user_id": session["user_id"]}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user



@api_router.get("/lab-number/preview")
async def preview_lab_number(
    dataset: str,
    user=Depends(get_current_user),
):
    key = normalize_key(dataset)
    ds = await get_dataset(key)
    year = lab_year()
    year_suffix = str(year)[-2:]

    if key == "mr_surveillance":
        sequence = await _effective_dataset_sequence(ds, year)
        return {
            "display": f"WM S/T/U/N {sequence}/{year_suffix}",
            "note": "One patient sequence; prefix depends on specimen",
        }

    if key == "rabies":
        sequence = await _effective_dataset_sequence(ds, year)
        return {
            "display": (
                "RC/RB/RT/RS/RCS/RP/RSR "
                f"{sequence:03d}/{year_suffix}"
            ),
            "note": "One patient sequence; code depends on specimen",
        }

    if key == "pertussis":
        sequence = await _effective_dataset_sequence(ds, year)
        prefix = str(ds.get("prefix") or "WP").strip()
        return {
            "display": f"{prefix} S/NP {sequence}",
            "note": "S=Serum, NP=Nasopharyngeal Swab",
        }

    sequence = await _effective_dataset_sequence(ds, year)
    prefix = str(ds.get("prefix") or "").strip()
    return {
        "display": f"{prefix} {sequence}".strip(),
        "note": "",
    }

# ---------- Startup ----------
@app.on_event("startup")
async def seed_defaults():
    # Dataset master.
    for ds in DEFAULT_DATASETS:
        existing = await db.datasets.find_one({"key": ds["key"]})
        if not existing:
            await db.datasets.insert_one(ds.copy())
        else:
            await db.datasets.update_one(
                {"key": ds["key"]},
                {"$set": {"name": ds["name"], "prefix": ds["prefix"], "active": existing.get("active", True)}},
            )

    # Master options.
    if await db.options.count_documents({"type": "district"}) == 0:
        await db.options.insert_many([{"type": "district", "value": d} for d in KERALA_DISTRICTS])

    if await db.options.count_documents({"type": "sample_type"}) == 0:
        await db.options.insert_many([{"type": "sample_type", "value": s} for s in DEFAULT_SAMPLE_TYPES])

    # Seed default tests only for a completely new installation. Once users manage
    # Test Master, deleted tests must not be recreated during every deployment.
    if await db.options.count_documents({"type": "test"}) == 0:
        default_test_docs = [
            {"type": "test", "dataset": dataset, "value": test}
            for dataset, tests in DEFAULT_TESTS_BY_DATASET.items()
            for test in tests
        ]
        if default_test_docs:
            await db.options.insert_many(default_test_docs)

    # Helpful indexes.
    await db.records.create_index("id", unique=True)
    await db.records.create_index("patient_id")
    await db.records.create_index("lab_number")
    await db.records.create_index("date")
    await db.records.create_index("dataset")
    await db.records.create_index("district")
    await db.records.create_index("requesting_institution")
    await db.records.create_index("tests.test")
    await db.master_sessions.create_index("expires_at")
    await db.records.create_index("samples.dataset")
    await db.records.create_index("samples.lab_number")
    await db.records.create_index(
        [("samples.dataset", 1), ("samples.lab_number", 1)],
        unique=True,
        name="samples.dataset_1_samples.lab_number_1",
    )
    await db.records.create_index("samples.epid_number")
    await db.records.create_index("samples.tests.test")
    await db.records.create_index("samples.sample_type")
    await db.datasets.create_index("key", unique=True)
    try:
        await db.tat_thresholds.drop_index("dataset_1_test_1")
    except Exception:
        pass
    await db.tat_thresholds.create_index(
        [("dataset", 1), ("item_type", 1), ("test", 1)],
        unique=True,
    )


# ---------- Auth Routes ----------
class GoogleLoginPayload(BaseModel):
    credential: str


@api_router.post("/auth/google")
async def google_login(payload: GoogleLoginPayload, response: Response):
    client_id = os.environ.get("GOOGLE_CLIENT_ID")
    if not client_id:
        raise HTTPException(
            status_code=500,
            detail="Google authentication is not configured",
        )

    try:
        token_data = id_token.verify_oauth2_token(
            payload.credential,
            google_requests.Request(),
            client_id,
        )
    except ValueError:
        raise HTTPException(
            status_code=401,
            detail="Invalid Google credential",
        )

    email = str(token_data.get("email") or "").strip().lower()
    name = str(token_data.get("name") or email).strip()
    picture = str(token_data.get("picture") or "")
    email_verified = token_data.get("email_verified", False)

    if not email or not email_verified:
        raise HTTPException(
            status_code=401,
            detail="Google email is not verified",
        )

    allowed_emails = [
        item.strip().lower()
        for item in os.environ.get("ALLOWED_EMAILS", "").split(",")
        if item.strip()
    ]

    if allowed_emails and email not in allowed_emails:
        raise HTTPException(
            status_code=403,
            detail=(
                "Access denied. Your Google account is not authorized "
                "to use the MDS Laboratory Information Management System."
            ),
        )

    existing = await db.users.find_one(
        {"email": email},
        {"_id": 0},
    )
    now = now_iso()

    if existing:
        user_id = existing["user_id"]

        await db.users.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "name": name,
                    "picture": picture,
                    "email_verified": True,
                    "last_login_at": now,
                }
            },
        )
    else:
        user_id = f"user_{uuid.uuid4().hex[:12]}"

        await db.users.insert_one(
            {
                "user_id": user_id,
                "email": email,
                "name": name,
                "picture": picture,
                "email_verified": True,
                "created_at": now,
                "last_login_at": now,
            }
        )

    session_token = uuid.uuid4().hex + uuid.uuid4().hex
    expires_at = datetime.now(timezone.utc) + timedelta(days=7)

    # Multiple browser windows/computers may legitimately use the same
    # authorized Google account. Do not invalidate the user's other active
    # sessions when a new login occurs. Only remove expired sessions.
    await db.user_sessions.delete_many(
        {
            "user_id": user_id,
            "expires_at": {
                "$lt": datetime.now(timezone.utc).isoformat()
            },
        }
    )

    await db.user_sessions.insert_one(
        {
            "user_id": user_id,
            "session_token": session_token,
            "expires_at": expires_at.isoformat(),
            "created_at": now,
        }
    )

    response.set_cookie(
        key="session_token",
        value=session_token,
        max_age=7 * 24 * 60 * 60,
        httponly=True,
        secure=True,
        samesite="none",
        path="/",
    )

    return {
        "user_id": user_id,
        "email": email,
        "name": name,
        "picture": picture,
        "session_token": session_token,
    }


@api_router.get("/auth/me")
async def me(user=Depends(get_current_user)):
    return {
        "user_id": user["user_id"],
        "email": user["email"],
        "name": user["name"],
        "picture": user.get("picture", ""),
    }
@api_router.post("/auth/logout")
async def logout(request: Request, response: Response):
    token = request.cookies.get("session_token")
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:]

    if token:
        await db.user_sessions.delete_one({"session_token": token})

    response.delete_cookie(
        "session_token",
        path="/",
        samesite="none",
        secure=True,
    )
    return {"ok": True}



# ---------- Master Data Security ----------
MASTER_UNLOCK_MINUTES = int(os.environ.get("MASTER_UNLOCK_MINUTES", "15"))


def _request_session_token(request: Request) -> Optional[str]:
    token = request.cookies.get("session_token")
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:]
    return token


async def require_master_access(
    request: Request,
    user=Depends(get_current_user),
):
    """
    Validate the temporary Master Data unlock against the authenticated
    application session.

    The previous implementation additionally required a
    `master_access_token` cookie. Because the frontend and backend are on
    different Render subdomains, some browsers block that cookie as a
    cross-site/third-party cookie. The normal authenticated session is already
    carried reliably via Authorization: Bearer, so the admin unlock is stored
    server-side against that session token instead.
    """
    session_token = _request_session_token(request)
    if not session_token:
        raise HTTPException(
            status_code=403,
            detail="Master Data is locked",
        )

    access = await db.master_sessions.find_one(
        {"session_token": session_token},
        {"_id": 0},
        sort=[("created_at", -1)],
    )

    if not access:
        raise HTTPException(
            status_code=403,
            detail="Master Data is locked",
        )

    expires_at = access.get("expires_at")
    if isinstance(expires_at, str):
        try:
            expires_at = datetime.fromisoformat(expires_at)
        except ValueError:
            expires_at = None

    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if not expires_at or expires_at <= datetime.now(timezone.utc):
        await db.master_sessions.delete_many(
            {"session_token": session_token}
        )
        raise HTTPException(
            status_code=403,
            detail="Master Data access expired",
        )

    return user


@api_router.get("/lab-number/annual-status")
async def annual_lab_number_status(user=Depends(require_master_access)):
    """Read-only dataset sequence diagnostics; no patient identifiers returned."""
    year = lab_year()
    datasets = await db.datasets.find(
        {}, {"_id": 0, "key": 1, "name": 1, "prefix": 1,
             "sequence_year": 1, "sequence_verified_year": 1, "next_number": 1}
    ).sort("key", 1).to_list(200)
    rows = []
    for ds in datasets:
        highest = await _highest_issued_dataset_sequence(ds["key"], year)
        expected = await _effective_dataset_sequence(ds, year)
        rows.append({
            "dataset": ds["key"],
            "year": year,
            "sequence_year": ds.get("sequence_year"),
            "verified_year": ds.get("sequence_verified_year"),
            "stored_next_number": ds.get("next_number"),
            "highest_issued_this_year": highest,
            "effective_next_number": expected,
            "review_existing_2027_numbers": bool(highest and year == 2027),
        })
    return {"year": year, "read_only": True, "datasets": rows}


@api_router.get("/master/status")
async def master_status(
    request: Request,
    user=Depends(get_current_user),
):
    try:
        await require_master_access(request, user)
        return {"unlocked": True}
    except HTTPException:
        return {"unlocked": False}


@api_router.post("/master/unlock")
async def unlock_master_data(
    payload: MasterUnlockPayload,
    request: Request,
    response: Response,
    user=Depends(get_current_user),
):
    configured_password = os.environ.get("MASTER_ADMIN_PASSWORD", "")
    if not configured_password:
        raise HTTPException(
            status_code=503,
            detail="MASTER_ADMIN_PASSWORD is not configured in Render",
        )

    if payload.password != configured_password:
        raise HTTPException(status_code=403, detail="Incorrect admin password")

    session_token = _request_session_token(request)
    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=MASTER_UNLOCK_MINUTES
    )

    await db.master_sessions.delete_many(
        {"session_token": session_token}
    )
    await db.master_sessions.insert_one(
        {
            "session_token": session_token,
            "expires_at": expires_at.isoformat(),
            "created_at": now_iso(),
        }
    )

    return {
        "ok": True,
        "unlocked_until": expires_at.isoformat(),
    }


@api_router.post("/master/lock")
async def lock_master_data(
    request: Request,
    response: Response,
    user=Depends(get_current_user),
):
    session_token = _request_session_token(request)
    if session_token:
        await db.master_sessions.delete_many(
            {"session_token": session_token}
        )

    # Delete the legacy cookie too, so older browser state is harmless.
    response.delete_cookie(
        "master_access_token",
        path="/",
        samesite="none",
        secure=True,
    )
    return {"ok": True}


# Backup & Restore uses the same administrative lock/session as Master Data.
register_backup(
    app,
    api_router,
    db,
    get_current_user,
    require_master_access,
)


@api_router.put("/records/{rid}/admin-results")
async def admin_correct_results(
    rid: str,
    payload: AdminResultCorrectionPayload,
    user=Depends(require_master_access),
):
    record = await db.records.find_one({"id": rid}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=404, detail="Record not found")

    samples = record.get("samples") or []
    previous_samples = copy.deepcopy(samples)
    updated = 0

    for correction in payload.corrections:
        sample = next(
            (
                value for value in samples
                if str(value.get("id")) == correction.sample_id
            ),
            None,
        )
        if not sample:
            continue

        test_item = next(
            (
                value for value in (sample.get("tests") or [])
                if (
                    correction.test_id
                    and str(value.get("id")) == correction.test_id
                )
                or str(value.get("test") or "") == correction.test
            ),
            None,
        )
        if not test_item:
            continue

        test_item["result1"] = correction.result1 or ""
        test_item["result2"] = correction.result2 or ""
        test_item["result_date"] = correction.result_date or None
        test_item["remarks"] = correction.remarks or ""
        updated += 1

    _validate_not_tested_reasons(samples, previous_samples)
    _validate_result_dates(record.get("date"), samples)
    compatibility = _legacy_from_samples(samples)
    await db.records.update_one(
        {"id": rid},
        {
            "$set": {
                "samples": samples,
                **compatibility,
                "updated_at": now_iso(),
            }
        },
    )
    return {"ok": True, "updated": updated}


# ---------- Datasets and Options ----------
@api_router.get("/datasets")
async def list_datasets(user=Depends(require_master_access)):
    docs = await db.datasets.find({}, {"_id": 0}).sort("name", 1).to_list(100)
    return docs


@api_router.post("/datasets")
async def upsert_dataset(item: DatasetMaster, user=Depends(require_master_access)):
    data = item.model_dump()
    data["key"] = normalize_key(data["key"] or data["name"])
    if data["next_number"] < 1:
        data["next_number"] = 1

    mappings = []
    seen_samples = set()
    for raw in data.get("sample_mappings") or []:
        sample_type = str(raw.get("sample_type") or "").strip()
        if not sample_type:
            continue
        sample_key = sample_type.lower()
        if sample_key in seen_samples:
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate sample mapping: {sample_type}",
            )
        seen_samples.add(sample_key)
        tests = list(
            dict.fromkeys(
                str(test).strip()
                for test in (raw.get("tests") or [])
                if str(test).strip()
            )
        )
        panel_ids = list(
            dict.fromkeys(
                str(panel_id).strip()
                for panel_id in (raw.get("panels") or [])
                if str(panel_id).strip()
            )
        )
        mappings.append(
            {
                "sample_type": sample_type,
                "tests": tests,
                "auto_assign": bool(raw.get("auto_assign")),
                "panels": panel_ids,
                "auto_assign_panels": bool(
                    raw.get("auto_assign_panels")
                ),
            }
        )

    data["sample_mappings"] = mappings
    if mappings:
        # Keep legacy arrays synchronized for older screens and reports.
        data["sample_types"] = [mapping["sample_type"] for mapping in mappings]
        data["tests"] = list(
            dict.fromkeys(
                test for mapping in mappings for test in mapping["tests"]
            )
        )
    else:
        data["sample_types"] = list(
            dict.fromkeys(
                str(value).strip()
                for value in (data.get("sample_types") or [])
                if str(value).strip()
            )
        )
        data["tests"] = list(
            dict.fromkeys(
                str(value).strip()
                for value in (data.get("tests") or [])
                if str(value).strip()
            )
        )

    await db.datasets.update_one({"key": data["key"]}, {"$set": data}, upsert=True)
    return {"ok": True}


@api_router.get("/options")
async def list_options(dataset: Optional[str] = None, user=Depends(get_current_user)):
    docs = await db.options.find({}, {"_id": 0}).to_list(10000)
    datasets = await db.datasets.find({}, {"_id": 0}).sort("name", 1).to_list(100)
    grouped: Dict[str, Any] = {
        "test": [],
        "tests_by_dataset": {},
        "district": [],
        "sample_type": [],
        "sample_types_by_dataset": {},
        "sample_mappings_by_dataset": {},
        "datasets": datasets,
        "dataset": datasets,
        "panels": [],
        "panels_by_dataset": {},
        "report_remark": [],
    }

    for ds in datasets:
        key = ds.get("key")
        if key:
            if ds.get("tests"):
                grouped["tests_by_dataset"][key] = list(ds["tests"])
            mappings = ds.get("sample_mappings") or []
            if mappings:
                grouped["sample_mappings_by_dataset"][key] = mappings
                grouped["sample_types_by_dataset"][key] = [
                    mapping.get("sample_type")
                    for mapping in mappings
                    if mapping.get("sample_type")
                ]
                grouped["tests_by_dataset"][key] = list(
                    dict.fromkeys(
                        test
                        for mapping in mappings
                        for test in (mapping.get("tests") or [])
                    )
                )
            elif ds.get("sample_types"):
                grouped["sample_types_by_dataset"][key] = list(ds["sample_types"])

    dataset_key = normalize_key(dataset) if dataset else None
    for d in docs:
        typ = d.get("type")
        val = d.get("value")
        if typ == "test":
            ds = d.get("dataset") or "routine"
            grouped["tests_by_dataset"].setdefault(ds, []).append(val)
            if not dataset_key or ds == dataset_key:
                grouped["test"].append(val)
        elif typ in ("district", "sample_type"):
            grouped.setdefault(typ, []).append(val)

    panels = await db.panels.find({"active": True}, {"_id": 0}).sort("name", 1).to_list(1000)
    grouped["panels"] = panels
    grouped["panels_by_dataset"] = {}
    for panel in panels:
        grouped["panels_by_dataset"].setdefault(panel.get("dataset"), []).append(panel)

    for k in ("test", "district", "sample_type"):
        grouped[k] = sorted(set(grouped[k]))
    for ds in grouped["tests_by_dataset"]:
        grouped["tests_by_dataset"][ds] = sorted(set(grouped["tests_by_dataset"][ds]))
    panels = await db.panels.find(
        {"active": {"$ne": False}},
        {"_id": 0},
    ).sort("name", 1).to_list(1000)
    grouped["panels"] = panels
    for panel in panels:
        grouped["panels_by_dataset"].setdefault(
            panel.get("dataset"), []
        ).append(panel)

    return grouped


@api_router.post("/options")
async def add_option(item: OptionItem, user=Depends(require_master_access)):
    if item.type not in ("test", "district", "sample_type"):
        raise HTTPException(status_code=400, detail="Invalid type")
    val = item.value.strip()
    if not val:
        raise HTTPException(status_code=400, detail="Empty value")
    doc = {"type": item.type, "value": val}
    if item.type == "test" and item.dataset:
        doc["dataset"] = normalize_key(item.dataset)
        await get_dataset(doc["dataset"])
    existing = await db.options.find_one(doc)
    if not existing:
        await db.options.insert_one(doc)
    return {"ok": True}


@api_router.put("/options/rename")
async def rename_option(
    payload: RenameOptionPayload,
    user=Depends(require_master_access),
):
    if payload.type != "test":
        raise HTTPException(
            status_code=400,
            detail="Only Test Master names can be edited",
        )

    old_value = str(payload.old_value or "").strip()
    new_value = str(payload.new_value or "").strip()

    if not old_value or not new_value:
        raise HTTPException(
            status_code=400,
            detail="Old and new test names are required",
        )

    if old_value.lower() == new_value.lower():
        return {"ok": True}

    duplicate = await db.options.find_one(
        {
            "type": "test",
            "value": {
                "$regex": f"^{re.escape(new_value)}$",
                "$options": "i",
            },
        }
    )
    if duplicate:
        raise HTTPException(
            status_code=409,
            detail="A test with this name already exists",
        )

    await db.options.update_many(
        {"type": "test", "value": old_value},
        {"$set": {"value": new_value}},
    )

    datasets = await db.datasets.find(
        {
            "$or": [
                {"tests": old_value},
                {"sample_mappings.tests": old_value},
            ]
        }
    ).to_list(1000)

    for dataset in datasets:
        updated_tests = [
            new_value if value == old_value else value
            for value in (dataset.get("tests") or [])
        ]
        updated_mappings = []
        for mapping in dataset.get("sample_mappings") or []:
            updated_mappings.append(
                {
                    **mapping,
                    "tests": [
                        new_value if value == old_value else value
                        for value in (mapping.get("tests") or [])
                    ],
                }
            )

        await db.datasets.update_one(
            {"_id": dataset["_id"]},
            {
                "$set": {
                    "tests": list(dict.fromkeys(updated_tests)),
                    "sample_mappings": updated_mappings,
                }
            },
        )

    await db.panels.update_many(
        {"tests": old_value},
        {"$set": {"tests.$[test]": new_value}},
        array_filters=[{"test": old_value}],
    )

    # Existing laboratory records retain the historical test name.
    return {"ok": True}


@api_router.delete("/options")
async def delete_option(type: str, value: str, dataset: Optional[str] = None, user=Depends(require_master_access)):
    value = str(value or "").strip()
    if not value:
        raise HTTPException(status_code=400, detail="Value is required")

    if type == "test":
        mapped_dataset = await db.datasets.find_one(
            {"$or": [{"tests": value}, {"sample_mappings.tests": value}]},
            {"_id": 0, "name": 1},
        )
        mapped_panel = await db.panels.find_one({"tests": value}, {"_id": 0, "name": 1})
        if mapped_dataset:
            raise HTTPException(status_code=409, detail=f"Remove this test from Dataset Master '{mapped_dataset.get('name', '')}' before deleting it")
        if mapped_panel:
            raise HTTPException(status_code=409, detail=f"Remove this test from Panel '{mapped_panel.get('name', '')}' before deleting it")
        result = await db.options.delete_many({"type": "test", "value": value})
        return {"ok": True, "deleted": result.deleted_count}

    if type == "sample_type":
        mapped_dataset = await db.datasets.find_one(
            {"$or": [{"sample_types": value}, {"sample_mappings.sample_type": value}]},
            {"_id": 0, "name": 1},
        )
        if mapped_dataset:
            raise HTTPException(status_code=409, detail=f"Remove this sample type from Dataset Master '{mapped_dataset.get('name', '')}' before deleting it")

    result = await db.options.delete_many({"type": type, "value": value})
    return {"ok": True, "deleted": result.deleted_count}


@api_router.get("/masters")
async def list_masters(user=Depends(require_master_access)):
    docs = await db.options.find({}, {"_id": 0}).sort([("type", 1), ("value", 1)]).to_list(10000)
    result = {"test": [], "district": [], "sample_type": [], "report_remark": []}

    for doc in docs:
        option_type = doc.get("type")
        if option_type not in result:
            continue
        value = str(doc.get("value") or "").strip()
        if value and value not in result[option_type]:
            result[option_type].append(value)

    for key in result:
        result[key] = sorted(result[key])

    return result


@api_router.get("/institutions")
async def list_institutions(search: Optional[str] = None, user=Depends(get_current_user)):
    query: Dict[str, Any] = {}
    if search:
        query["$or"] = [
            {"value": {"$regex": re.escape(search), "$options": "i"}},
            {"aliases": {"$regex": re.escape(search), "$options": "i"}},
        ]
    docs = await db.institutions.find(query, {"_id": 0}).sort("value", 1).limit(100).to_list(100)
    # Include canonical suggestions even when old aliases are still stored.
    candidates = [doc.get("value") for doc in docs if doc.get("value")]
    candidates.extend(CANONICAL_NAMES)
    if search:
        needle = institution_key(search)
        # The DB query already matches saved aliases; retain the approved target name.
        # Old aliases must still suggest the canonical name after master cleanup.
        candidates.extend(matching_canonical_institutions(search))
    return sorted(
        set(canonical_institution(value) for value in candidates if value),
        key=str.casefold,
    )[:100]



# ---------- Institution Master: nonblocking entry, controlled approval ----------
class InstitutionReviewPayload(BaseModel):
    action: str  # approve or merge
    target: Optional[str] = None
    reason: str = ""

async def _resolve_institution(name: str) -> str:
    """Honor approved aliases created by an administrator's merge."""
    canonical = canonical_institution(name)
    if not canonical:
        return ""
    match = await db.institutions.find_one(
        {"$or": [
            {"value_lower": canonical.casefold()},
            {"alias_keys": institution_key(canonical)},
            {"aliases": canonical},
        ]},
        {"_id": 0, "value": 1},
    )
    return str(match.get("value") or canonical) if match else canonical


async def _register_institution(name: str, user: dict):
    """New names are usable immediately but await admin approval.

    The master suggestion list is supplementary; failure here must never make
    an already-inserted patient registration appear to have failed.
    """
    name = canonical_institution(name)
    if not name:
        return
    try:
        lower = name.casefold()
        existing = await db.institutions.find_one({
            "$or": [{"value_lower": lower}, {"aliases": name}]
        })
        if existing:
            return
        await db.institutions.update_one(
            {"value_lower": lower},
            {"$setOnInsert": {
                "value": name, "value_lower": lower, "aliases": [],
                "status": "approved" if is_known_institution(name) else "pending",
                "created_at": now_iso(), "created_by": user.get("user_id", ""),
            }},
            upsert=True,
        )
    except Exception:
        logging.getLogger(__name__).exception("Institution suggestion update failed")


async def _institution_review_counts():
    """Both new pending names and old unregistered names require human review."""
    pending = await db.institutions.count_documents({"status": "pending"})
    master_names = await db.institutions.distinct("value")
    known_keys = {institution_key(name) for name in master_names if name}
    old_names = await db.records.distinct("requesting_institution")
    unregistered = len({institution_key(name) for name in old_names if name
                        and institution_key(name) not in known_keys})
    return {"pending": pending, "unregistered": unregistered,
            "needs_review": pending + unregistered}


@api_router.get("/institutions/pending-count")
async def institution_pending_count(user=Depends(require_master_access)):
    return await _institution_review_counts()

async def _institution_usage_snapshot():
    """Consistent patient-count snapshot; read only, includes blank and missing names."""
    result = await db.records.aggregate([{"$facet": {
        "total": [{"$count": "count"}],
        "by_institution": [{"$group": {
            "_id": "$requesting_institution", "count": {"$sum": 1}
        }}],
    }}]).to_list(length=1)
    data = result[0] if result else {}
    total = data.get("total") or []
    record_total = total[0]["count"] if total else 0
    masters = await db.institutions.find({}, {"_id": 0}).to_list(length=100000)
    return reconcile_institution_counts(
        data.get("by_institution") or [], masters, total_records=record_total
    ), masters


@api_router.get("/institutions/reconciliation")
async def institution_reconciliation(user=Depends(require_master_access)):
    """Reconcile all patient records: master-linked + unregistered + ambiguous + unassigned."""
    report, _ = await _institution_usage_snapshot()
    return report


@api_router.get("/institutions/master")
async def institution_master(user=Depends(require_master_access)):
    report, docs = await _institution_usage_snapshot()
    usage = {row["value"]: row for row in report["master"]}
    names = [d.get("value", "") for d in docs if d.get("value")]
    names.extend(row["name"] for row in report["unregistered"])
    result = []
    for entry in docs:
        name = entry.get("value") or ""
        if not name:
            continue
        count = usage.get(name, {})
        result.append({
            "value": name, "status": entry.get("status") or "approved",
            "patient_count": count.get("patient_count", 0),
            "exact_count": count.get("exact_count", 0),
            "variation_count": count.get("variation_count", 0),
            "variations": count.get("variations", []),
            "aliases": entry.get("aliases") or [],
            "suggestions": possible_duplicate_institutions(name, names),
        })
    for row in report["unregistered"]:
        result.append({
            "value": row["name"], "status": "unregistered",
            "patient_count": row["count"], "exact_count": row["count"],
            "variation_count": 0, "variations": [], "aliases": [],
            "suggestions": possible_duplicate_institutions(row["name"], names),
        })
    pending = sum(row["status"] == "pending" for row in result)
    unregistered = sum(row["status"] == "unregistered" for row in result)
    return {
        "items": sorted(result, key=lambda row: (
            row["status"] not in {"pending", "unregistered"}, row["value"].casefold()
        )),
        "pending": pending, "unregistered": unregistered,
        "needs_review": pending + unregistered + len(report["ambiguous"]),
        "reconciliation": {k: report[k] for k in (
            "total_records", "grouped_total", "classified_total", "matched",
            "master_linked_records", "unregistered_records", "ambiguous_records",
            "unassigned_records", "unused_master_institutions",
        )},
    }


class InstitutionVariationPayload(BaseModel):
    source_name: str = Field(min_length=1, max_length=250)
    target_name: str = Field(min_length=1, max_length=250)
    reason: str = Field(min_length=3, max_length=500)


@api_router.post("/institutions/standardize-variation")
async def standardize_institution_variation(
    payload: InstitutionVariationPayload, user=Depends(require_master_access),
):
    """Correct a reviewed raw spelling, never infer a merge from fuzzy similarity.

    The reconciliation engine must already identify this *exact raw name* as
    belonging uniquely to the requested master. Patient data is not altered
    until the administrator has explicitly chosen this variation and target.
    """
    source_name, target_name = payload.source_name, payload.target_name
    if source_name == target_name:
        raise HTTPException(status_code=422, detail="Source already uses the master institution name")
    master = await db.institutions.find_one({"value": target_name})
    if not master or master.get("status") == "pending":
        raise HTTPException(status_code=422, detail="Choose an existing approved institution as target")

    usage, _ = await _institution_usage_snapshot()
    if not usage["matched"]:
        raise HTTPException(status_code=409, detail="Record-count reconciliation failed; no data changed")
    target_usage = next(
        (row for row in usage["master"] if row["value"] == target_name), None,
    )
    source_variation = next(
        (row for row in (target_usage or {}).get("variations", [])
         if row["name"] == source_name), None,
    )
    if not source_variation or source_variation["count"] < 1:
        raise HTTPException(
            status_code=409,
            detail="Variation is no longer uniquely associated with this master. Refresh and review before continuing",
        )
    if source_variation["count"] >= 100000:
        raise HTTPException(status_code=409, detail="Too many records for a single reviewed correction")

    # Verify the exact set of records before changing their original spelling.
    snapshot = await db.records.find(
        {"requesting_institution": source_name},
        {"_id": 1, "id": 1, "requesting_institution": 1},
    ).to_list(length=100000)
    if len(snapshot) != source_variation["count"]:
        raise HTTPException(status_code=409, detail="Patient records changed; refresh and review again")

    audit_id = str(uuid.uuid4())
    await db.institution_audit.insert_one({
        "audit_id": audit_id, "action": "variation_standardize_started",
        "source": source_name, "target": target_name, "at": now_iso(),
        "user_id": user.get("user_id", ""), "reason": payload.reason,
        "record_count": len(snapshot),
    })
    await db.institution_merge_backups.insert_many([
        {"audit_id": audit_id, "record_object_id": row["_id"],
         "record_id": row.get("id"), "original_institution": source_name}
        for row in snapshot
    ])

    # Only update the verified records that still carry the original name.
    changed = await db.records.update_many(
        {"_id": {"$in": [row["_id"] for row in snapshot]},
         "requesting_institution": source_name},
        {"$set": {"requesting_institution": target_name}},
    )
    if changed.modified_count:
        await db.institutions.update_one(
            {"_id": master["_id"]},
            {"$addToSet": {
                "aliases": source_name,
                "alias_keys": institution_key(source_name),
            }},
        )
    await db.institution_audit.insert_one({
        "audit_id": audit_id, "action": "variation_standardize_completed",
        "source": source_name, "target": target_name, "at": now_iso(),
        "user_id": user.get("user_id", ""),
        "records_updated": changed.modified_count,
        "records_skipped": len(snapshot) - changed.modified_count,
    })
    if changed.modified_count != len(snapshot):
        return {
            "ok": False, "updated": changed.modified_count,
            "skipped": len(snapshot) - changed.modified_count,
            "message": "Some records changed concurrently. Refresh and review remaining variations",
        }
    return {"ok": True, "updated": changed.modified_count, "skipped": 0}


class InstitutionRenamePayload(BaseModel):
    new_name: str = Field(min_length=2, max_length=200)
    reason: str = Field(default="", max_length=500)


@api_router.put("/institutions/master/{institution_name:path}")
async def rename_institution(institution_name: str, payload: InstitutionRenamePayload,
                             user=Depends(require_master_access)):
    """An admin spelling correction, with exact-match record updates and durable audit."""
    original = await db.institutions.find_one({"value_lower": institution_name.casefold()})
    if not original:
        raise HTTPException(status_code=404, detail="Approve historical institution before editing its name")
    old = str(original.get("value") or "").strip()
    new = " ".join(str(payload.new_name or "").strip().split())
    if len(new) < 2:
        raise HTTPException(status_code=422, detail="Institution name must have at least 2 characters")
    if new == old:
        return {"ok": True, "updated": 0, "value": old}
    if (canonical_institution(old) in CANONICAL_NAMES
            and canonical_institution(new) in CANONICAL_NAMES
            and canonical_institution(old) != canonical_institution(new)):
        raise HTTPException(status_code=409, detail="Do not rename a distinct confirmed hospital")
    exists = await db.institutions.find_one({
        "$or": [{"value_lower": new.casefold()}, {"alias_keys": institution_key(new)}]
    })
    if exists and exists["_id"] != original["_id"]:
        raise HTTPException(status_code=409, detail="Name already belongs to another institution; use Review and merge instead")
    collision = await db.records.count_documents({"requesting_institution": new})
    if collision:
        raise HTTPException(status_code=409, detail="Patient records already use the new name; approve and merge them instead")
    snapshot = await db.records.find(
        {"requesting_institution": old}, {"_id": 1, "id": 1}
    ).to_list(length=100000)
    if len(snapshot) >= 100000:
        raise HTTPException(status_code=409, detail="Too many records for a safe rename; contact administrator")
    audit_id = str(uuid.uuid4())
    await db.institution_audit.insert_one({
        "audit_id": audit_id, "action": "rename_started", "source": old,
        "target": new, "at": now_iso(), "user_id": user.get("user_id", ""),
        "reason": payload.reason, "record_count": len(snapshot),
    })
    if snapshot:
        await db.institution_merge_backups.insert_many([
            {"audit_id": audit_id, "record_object_id": row["_id"],
             "record_id": row.get("id"), "original_institution": old}
            for row in snapshot
        ])
    # Update the master first. Optimistic condition prevents concurrent renames.
    result = await db.institutions.update_one(
        {"_id": original["_id"], "value_lower": old.casefold()},
        {"$set": {"value": new, "value_lower": new.casefold(),
                  "updated_at": now_iso(), "reviewed_by": user.get("user_id", "")},
         "$addToSet": {"aliases": old, "alias_keys": institution_key(old)}},
    )
    if result.matched_count != 1:
        raise HTTPException(status_code=409, detail="Institution changed; refresh and retry")
    changed = await db.records.update_many(
        {"requesting_institution": old}, {"$set": {"requesting_institution": new}}
    )
    await db.institution_audit.insert_one({
        "audit_id": audit_id, "action": "rename_completed", "source": old,
        "target": new, "at": now_iso(), "user_id": user.get("user_id", ""),
        "records_updated": changed.modified_count,
    })
    return {"ok": True, "updated": changed.modified_count, "value": new}


@api_router.delete("/institutions/master/{institution_name:path}")
async def delete_institution(institution_name: str, user=Depends(require_master_access)):
    """Never delete a master entry referenced by patient records (including aliases)."""
    entry = await db.institutions.find_one({"value_lower": institution_name.casefold()})
    if not entry:
        raise HTTPException(status_code=404, detail="Institution not found in master")
    # Do not infer safety from a zero in the table. Reconcile *all* records
    # immediately before deletion, including confirmed aliases and spelling variants.
    audit, _ = await _institution_usage_snapshot()
    if not audit["matched"]:
        raise HTTPException(status_code=409, detail="Institution-count reconciliation failed; do not delete")
    usage = next((row for row in audit["master"] if row["value"] == entry.get("value")), None)
    if usage is None:
        raise HTTPException(status_code=409, detail="Institution not found in count audit")
    if usage["patient_count"]:
        raise HTTPException(status_code=409, detail=(
            f"Institution or its confirmed aliases are referenced by {usage['patient_count']} "
            "patient record(s). Correct spelling or merge instead."
        ))
    if any(entry.get("value") in issue["master_candidates"] for issue in audit["ambiguous"]):
        raise HTTPException(status_code=409, detail="Ambiguous institution variants require review before deletion")
    # Plausible, unconfirmed spellings cannot be merged automatically, but
    # they must prevent an unsafe deletion until an administrator reviews them.
    if possible_duplicate_institutions(
        entry.get("value"), [row["name"] for row in audit["unregistered"]], limit=100000
    ):
        raise HTTPException(status_code=409, detail="Possible unregistered spelling variants require review before deletion")
    result = await db.institutions.delete_one({"_id": entry["_id"], "value_lower": institution_name.casefold()})
    if result.deleted_count != 1:
        raise HTTPException(status_code=409, detail="Institution changed; refresh and retry")
    await db.institution_audit.insert_one({
        "action": "delete_unused", "source": entry.get("value"), "at": now_iso(),
        "user_id": user.get("user_id", ""), "aliases": entry.get("aliases") or [],
    })
    return {"ok": True, "deleted": entry.get("value")}


@api_router.post("/institutions/review/{institution_name:path}")
async def review_institution(institution_name: str, payload: InstitutionReviewPayload,
                             user=Depends(require_master_access)):
    source = await db.institutions.find_one({"value_lower": institution_name.casefold()})
    if not source:
        # Older imported patient records can contain names not yet present in
        # the autocomplete collection. They must also be reviewable.
        in_records = await db.records.count_documents({"requesting_institution": institution_name})
        if not in_records:
            raise HTTPException(status_code=404, detail="Institution not found")
        source = {"_id": None, "value": institution_name, "aliases": [], "status": "unregistered"}
    if payload.action not in {"approve", "merge"}:
        raise HTTPException(status_code=422, detail="Action must be approve or merge")
    if payload.action == "approve":
        if source["_id"] is None:
            await db.institutions.update_one(
                {"value_lower": institution_name.casefold()},
                {"$set": {"value": institution_name, "status": "approved",
                          "reviewed_at": now_iso(), "reviewed_by": user.get("user_id", "")},
                 "$setOnInsert": {"value_lower": institution_name.casefold(),
                                  "aliases": [], "created_at": now_iso()}},
                upsert=True,
            )
        else:
            await db.institutions.update_one(
                {"_id": source["_id"]},
                {"$set": {"status": "approved", "reviewed_at": now_iso(),
                          "reviewed_by": user.get("user_id", "")}},
            )
        await db.institution_audit.insert_one({
            "action": "approve", "source": source["value"], "at": now_iso(),
            "user_id": user.get("user_id", ""), "reason": payload.reason,
        })
        return {"ok": True, "updated": 0}
    target_name = str(payload.target or "").strip()
    target = await db.institutions.find_one({"value_lower": target_name.casefold()})
    if not target or (target.get("status") == "pending"):
        raise HTTPException(status_code=422, detail="Select an approved target institution")
    if target["_id"] == source["_id"]:
        raise HTTPException(status_code=422, detail="Source and target must differ")
    if not payload.reason.strip():
        raise HTTPException(status_code=422, detail="Reason is required for a merge")
    old_name, new_name = source["value"], target["value"]
    if (canonical_institution(old_name) in CANONICAL_NAMES
            and canonical_institution(new_name) in CANONICAL_NAMES
            and canonical_institution(old_name) != canonical_institution(new_name)):
        raise HTTPException(status_code=409, detail="Distinct confirmed hospitals cannot be merged")
    # A master row may represent several exact stored names. Reconciliation
    # identifies only *unique* verified variants; ambiguous names are excluded.
    usage, _ = await _institution_usage_snapshot()
    if not usage["matched"]:
        raise HTTPException(status_code=409, detail="Institution counts do not balance; no data changed")
    if source["_id"] is not None:
        source_usage = next(
            (row for row in usage["master"] if row["value"] == old_name), None
        )
        if source_usage is None:
            raise HTTPException(status_code=409, detail="Institution counts changed; refresh and retry")
        variants = [row["name"] for row in source_usage["variations"]]
        expected_records = source_usage["patient_count"]
    else:
        variants = []
        expected_records = next(
            (row["count"] for row in usage["unregistered"] if row["name"] == old_name), None
        )
        if expected_records is None:
            raise HTTPException(status_code=409, detail="Historical institution changed; refresh and retry")
    raw_names = list(dict.fromkeys([old_name, *variants]))
    if expected_records >= 100000:
        raise HTTPException(status_code=409, detail="Too many records for a single merge")
    snapshot = await db.records.find(
        {"requesting_institution": {"$in": raw_names}},
        {"_id": 1, "id": 1, "requesting_institution": 1},
    ).to_list(length=100000)
    if len(snapshot) != expected_records:
        raise HTTPException(status_code=409, detail="Records changed; refresh before merging")

    audit_id = str(uuid.uuid4())
    await db.institution_audit.insert_one({
        "audit_id": audit_id, "action": "merge_started",
        "source": old_name, "source_variations": variants,
        "target": new_name, "at": now_iso(),
        "user_id": user.get("user_id", ""), "reason": payload.reason,
        "record_count": len(snapshot),
    })
    if snapshot:
        await db.institution_merge_backups.insert_many([
            {"audit_id": audit_id, "record_object_id": row["_id"],
             "record_id": row.get("id"),
             "original_institution": row.get("requesting_institution")}
            for row in snapshot
        ])
    changed = await db.records.update_many(
        {"_id": {"$in": [row["_id"] for row in snapshot]},
         "requesting_institution": {"$in": raw_names}},
        {"$set": {"requesting_institution": new_name}},
    ) if snapshot else None
    updated = changed.modified_count if changed else 0
    complete = updated == len(snapshot)
    if complete:
        aliases = list(dict.fromkeys([*raw_names, *(source.get("aliases") or [])]))
        await db.institutions.update_one(
            {"_id": target["_id"]}, {"$addToSet": {
                "aliases": {"$each": aliases},
                "alias_keys": {"$each": [institution_key(v) for v in aliases]},
            }}
        )
        if source["_id"] is not None:
            await db.institutions.delete_one({"_id": source["_id"]})
    await db.institution_audit.insert_one({
        "audit_id": audit_id,
        "action": "merge_completed" if complete else "merge_partial",
        "source": old_name, "target": new_name, "at": now_iso(),
        "user_id": user.get("user_id", ""),
        "records_updated": updated,
        "records_skipped": len(snapshot) - updated,
    })
    return {
        "ok": complete, "updated": updated,
        "skipped": len(snapshot) - updated,
        "message": "All verified name variations merged" if complete
                   else "Some records changed concurrently; refresh and review",
    }

# ---------- Configurable test reference information ----------
class TestReferencePayload(BaseModel):
    dataset: str
    test: str
    normal_range: str = ""
    reference_remarks: str = ""
    unit: str = ""
    display_on_report: bool = True


@api_router.get("/test-references")
async def list_test_references(user=Depends(get_current_user)):
    return await db.test_references.find({}, {"_id": 0}).to_list(5000)


@api_router.post("/test-references")
async def save_test_reference(payload: TestReferencePayload, user=Depends(require_master_access)):
    dataset = normalize_key(payload.dataset)
    dataset_doc = await get_dataset(dataset)
    test = payload.test.strip()
    if not test or test.casefold() not in {str(t).casefold() for t in dataset_doc.get("tests", [])}:
        raise HTTPException(status_code=400, detail="Select a test belonging to the dataset")
    doc = {
        "dataset": dataset, "test": test,
        "normal_range": payload.normal_range.strip(),
        "reference_remarks": payload.reference_remarks.strip(),
        "unit": payload.unit.strip(),
        "display_on_report": payload.display_on_report,
        "updated_at": now_iso(),
    }
    await db.test_references.update_one(
        {"dataset": dataset, "test": test}, {"$set": doc}, upsert=True
    )
    return doc


# ---------- Panel Master ----------
@api_router.get("/panels")
async def list_panels(dataset: Optional[str] = None, active: Optional[bool] = None, user=Depends(get_current_user)):
    query: Dict[str, Any] = {}
    if dataset:
        dataset_key = normalize_key(dataset)
        clauses.append(
            {
                "$or": [
                    {"dataset": dataset_key},
                    {"samples.dataset": dataset_key},
                ]
            }
        )
    if active is not None:
        query["active"] = active
    return await db.panels.find(query, {"_id": 0}).sort("name", 1).to_list(1000)


@api_router.post("/panels")
async def save_panel(payload: PanelMaster, user=Depends(require_master_access)):
    dataset_key = normalize_key(payload.dataset)
    await get_dataset(dataset_key)

    name = str(payload.name or "").strip()
    tests = list(dict.fromkeys(
        str(item).strip() for item in (payload.tests or []) if str(item).strip()
    ))

    if not name:
        raise HTTPException(status_code=400, detail="Panel name is required")
    if not tests:
        raise HTTPException(status_code=400, detail="Select at least one test")

    supplied_id = str(payload.id or "").strip()
    panel_id = supplied_id or f"panel_{uuid.uuid4().hex[:12]}"

    duplicate = await db.panels.find_one(
        {
            "dataset": dataset_key,
            "name": {"$regex": f"^{re.escape(name)}$", "$options": "i"},
            "id": {"$ne": panel_id},
        },
        {"_id": 0},
    )
    if duplicate:
        raise HTTPException(
            status_code=409,
            detail="A panel with this name already exists in the selected dataset",
        )

    existing = await db.panels.find_one({"id": panel_id}, {"_id": 0})
    doc = {
        "id": panel_id,
        "name": name,
        "dataset": dataset_key,
        "tests": tests,
        "active": bool(payload.active),
        "updated_at": now_iso(),
    }

    if existing:
        await db.panels.update_one({"id": panel_id}, {"$set": doc})
    else:
        doc["created_at"] = now_iso()
        await db.panels.insert_one(doc.copy())

    return {key: value for key, value in doc.items() if key != "_id"}


@api_router.delete("/panels/{panel_id}")
async def delete_panel(panel_id: str, user=Depends(require_master_access)):
    result = await db.panels.delete_one({"id": panel_id})
    if not result.deleted_count:
        raise HTTPException(status_code=404, detail="Panel not found")
    return {"ok": True}


# ---------- Records CRUD ----------
def _apply_filters(query: dict, dataset: Optional[str], test: Optional[str], district: Optional[str], sample_type: Optional[str], result_contains: Optional[str], search: Optional[str], date_from: Optional[str], date_to: Optional[str]):
    clauses = []
    if dataset:
        normalized_dataset = normalize_key(dataset)
        clauses.append({"$or": [{"dataset": normalized_dataset}, {"samples.dataset": normalized_dataset}]})
    if test:
        clauses.append({"$or": [{"samples.tests.test": {"$regex": re.escape(test), "$options": "i"}}, {"tests.test": {"$regex": re.escape(test), "$options": "i"}}, {"test": {"$regex": re.escape(test), "$options": "i"}}]})
    if district:
        query["district"] = {"$regex": re.escape(district), "$options": "i"}
    if sample_type:
        clauses.append({"$or": [{"samples.sample_type": {"$regex": re.escape(sample_type), "$options": "i"}}, {"sample_type": {"$regex": re.escape(sample_type), "$options": "i"}}]})
    if result_contains:
        regex = {"$regex": result_contains, "$options": "i"}
        clauses.append({"$or": [
            {"samples.tests.result1": regex}, {"samples.tests.result2": regex},
            {"tests.result1": regex}, {"tests.result2": regex},
            {"results.value": regex}, {"results.name": regex},
        ]})
    if search:
        regex = {"$regex": re.escape(search), "$options": "i"}
        clauses.append({"$or": [
            {"name": regex}, {"lab_number": regex}, {"samples.lab_number": regex}, {"patient_id": regex},
            {"requesting_institution": regex}, {"epid_number": regex},
            {"samples.tests.test": regex}, {"tests.test": regex},
        ]})
    if clauses:
        query["$and"] = clauses
    if date_from or date_to:
        date_query = {}
        if date_from:
            date_query["$gte"] = date_from
        if date_to:
            date_query["$lte"] = date_to
        query["date"] = date_query


def _sample_key(sample):
    return str(sample.get("sample_type") or "").strip().casefold()


def _has_recorded_result(test):
    return any(str(test.get(field) or "").strip() for field in ("result1", "result2", "result_date"))


DUPLICATE_SPECIMEN_MESSAGE = (
    "This specimen type has already been added to this patient record. "
    "If needed, open a new record."
)


def _validate_unique_sample_types(samples):
    """Disallow duplicate specimen types within each dataset of a patient record.

    Special-dataset aliases that produce the same lab-number prefix are treated
    as equivalent, preventing duplicate generated laboratory numbers.
    """
    seen = set()
    for sample in samples:
        dataset = normalize_key(sample.get("dataset") or "")
        sample_type = re.sub(r"\s+", " ", str(sample.get("sample_type") or "").strip()).casefold()
        if dataset == "mr_surveillance":
            specimen_key = mr_sample_prefix(sample_type)
        elif dataset == "pertussis":
            specimen_key = pertussis_sample_prefix(sample_type)
        elif dataset == "rabies":
            specimen_key = rabies_sample_suffix(sample_type)
        else:
            specimen_key = sample_type
        key = (dataset, specimen_key)
        if key in seen:
            raise HTTPException(status_code=400, detail=DUPLICATE_SPECIMEN_MESSAGE)
        seen.add(key)


def _protect_existing_samples(existing_samples, submitted_samples):
    old_by_id = {str(s.get("id")): s for s in existing_samples if s.get("id")}
    new_by_id = {str(s.get("id")): s for s in submitted_samples if s.get("id")}
    if len(new_by_id) != len([s for s in submitted_samples if s.get("id")]):
        raise HTTPException(status_code=400, detail="Repeated sample identifiers are not allowed")
    for sid, old in old_by_id.items():
        new = new_by_id.get(sid)
        if new is None:
            raise HTTPException(status_code=409, detail=f"Existing sample {old.get('lab_number') or sid} cannot be removed through ordinary editing")
        old_tests = {str(t.get("id")): t for t in old.get("tests") or [] if t.get("id")}
        new_tests = {str(t.get("id")): t for t in new.get("tests") or [] if t.get("id")}
        if len(new_tests) != len([t for t in new.get("tests") or [] if t.get("id")]):
            raise HTTPException(status_code=400, detail="Repeated test identifiers are not allowed")
        if _sample_key(old) != _sample_key(new) and any(_has_recorded_result(t) for t in old.get("tests") or []):
            raise HTTPException(status_code=409, detail="Cannot change dataset or sample type after results have been entered")
        for tid, old_test in old_tests.items():
            new_test = new_tests.get(tid)
            if new_test is None:
                # Registered tests must be removed using the audited
                # administrator-only endpoint, not an ordinary record save.
                # A visible Pending label is not proof that the stored test has
                # no dates, remarks, panel link, or issued-report dependency.
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Use Administrator — Remove assigned test for "
                        f"'{old_test.get('test')}', after saving any result "
                        "corrections and reloading the record."
                    ),
                )
            if _has_recorded_result(old_test):
                if str(old_test.get("test") or "").casefold() != str(new_test.get("test") or "").casefold():
                    raise HTTPException(status_code=409, detail="Cannot change the identity of a test with recorded results")
                for field in ("result1", "result2", "result_date"):
                    if str(old_test.get(field) or "") != str(new_test.get(field) or ""):
                        raise HTTPException(status_code=409, detail="Existing test results must be changed using the authorized result-entry workflow")


@api_router.post("/records", response_model=LabRecord)
async def create_record(
    payload: LabRecordCreate,
    request: Request = None,
    user=Depends(get_current_user),
):
    # The current-number / historical-date exception requires an active
    # Master Data unlock on the authenticated browser session.
    try:
        override_reason = validate_admin_backdate_override(
            payload.date, payload.admin_backdate_override,
            payload.admin_backdate_reason,
            datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat(),
        )
    except AdminBackdateError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if override_reason:
        if request is None:
            raise HTTPException(status_code=403, detail="Administrator authorization is required for backdated registration")
        await require_master_access(request, user)
    dataset_doc = await get_dataset(payload.dataset)
    samples = await _samples_from_payload(payload, dataset_doc)
    if not samples:
        raise HTTPException(status_code=400, detail="At least one sample with one test is required")
    validate_sample_conditions(samples)
    _validate_unique_sample_types(samples)
    _validate_not_tested_reasons(samples)
    _validate_result_dates(payload.date, samples, payload.result_date)
    if not override_reason:
        await _check_lab_date_order(payload.date, samples)

    # Create requests must never inherit lab numbers from a stale edit form.
    # The server alone allocates numbers for newly registered samples.
    for sample in samples:
        sample["lab_number"] = None
        sample["id"] = f"sample_{uuid.uuid4().hex}"

    mr_number = None
    mr_year = None
    if any(
        sample.get("dataset") == "mr_surveillance"
        for sample in samples
    ):
        mr_number, mr_year = await generate_mr_patient_number()
        assign_mr_lab_numbers(samples, mr_number, mr_year)

    rabies_number = None
    rabies_year = None
    if any(sample.get("dataset") == "rabies" for sample in samples):
        rabies_number, rabies_year = await generate_rabies_patient_number()
        assign_rabies_lab_numbers(samples, rabies_number, rabies_year)

    pertussis_number = None
    pertussis_year = None
    if any(
        sample.get("dataset") == "pertussis"
        for sample in samples
    ):
        (
            pertussis_number,
            pertussis_year,
            pertussis_master_prefix,            
        ) = await generate_pertussis_patient_number()

        assign_pertussis_lab_numbers(
            samples,
            pertussis_number,
            pertussis_master_prefix,
            pertussis_year,
        )

    for sample in samples:
        if (
            sample.get("dataset") not in {
                "mr_surveillance",
                "rabies",
                "pertussis",
            }
            and not sample.get("lab_number")
        ):
            sample["lab_number"] = await generate_lab_number(
                sample.get("dataset") or dataset_doc["key"]
            )

    if not override_reason:
        await _check_lab_date_order(payload.date, samples)
    lab_number = samples[0]["lab_number"]
    patient_id = await generate_patient_id()
    compatibility = _legacy_from_samples(samples)
    rec = LabRecord(
        patient_id=patient_id,
        dataset=dataset_doc["key"],
        lab_number=lab_number,
        date=payload.date,
        name=payload.name,
        age=payload.age,
        age_years=payload.age_years if payload.age_years is not None else (
            payload.age if payload.age_months is None and payload.age_days is None else None
        ),
        age_months=payload.age_months,
        age_days=payload.age_days,
        sex=payload.sex,
        district=payload.district or "Trivandrum",
        requesting_institution=await _resolve_institution(payload.requesting_institution) or None,
        epid_number=payload.epid_number,
        mr_patient_number=mr_number,
        mr_sequence_year=mr_year,
        rabies_patient_number=rabies_number,
        rabies_sequence_year=rabies_year,
        pertussis_patient_number=pertussis_number,
        pertussis_sequence_year=pertussis_year,
        samples=samples,
        remarks=payload.remarks,
        created_by=user["user_id"],
        **compatibility,
    )
    doc = rec.model_dump()
    if override_reason:
        doc["admin_backdate_registration"] = {
            "override_type": "chronological_lab_sequence",
            "record_date": payload.date,
            "actual_entry_at": now_iso(),
            "authorized_by_user_id": user["user_id"],
            "authorized_by_email": user.get("email") or "",
            "reason": override_reason,
            "allocated_lab_numbers": [str(s.get("lab_number") or "") for s in samples],
        }
    doc["created_at"] = doc["created_at"].isoformat()
    doc["updated_at"] = doc["updated_at"].isoformat()
    await db.records.insert_one(doc)

    institution = await _resolve_institution(payload.requesting_institution)
    if institution:
        await _register_institution(institution, user)
    return rec


@api_router.get("/records")
async def list_records(
    dataset: Optional[str] = None,
    test: Optional[str] = None,
    district: Optional[str] = None,
    sample_type: Optional[str] = None,
    result_contains: Optional[str] = None,
    search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    pending: Optional[bool] = None,
    nvhcp_program: Optional[bool] = None,
    sort_by: str = "date",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 25,
    user=Depends(get_current_user),
):
    query: dict = {}
    _apply_filters(query, dataset, test, district, sample_type, result_contains, search, date_from, date_to)
    if nvhcp_program is not None:
        query.setdefault("$and", []).append(
            {"samples": {"$elemMatch": {"nvhcp_program": nvhcp_program}}}
        )
    if pending is True:
        pending_test = {
            "$or": [
                {"samples.tests": {"$elemMatch": {"result1": {"$in": [None, ""]}, "result2": {"$in": [None, ""]}}}},
                {"tests": {"$elemMatch": {"result1": {"$in": [None, ""]}, "result2": {"$in": [None, ""]}}}},
                {"samples": {"$size": 0}}, {"samples": {"$exists": False}},
            ]
        }
        if test:
            pending_test = {"$or": [
                {"samples.tests": {"$elemMatch": {"test": test, "result1": {"$in": [None, ""]}, "result2": {"$in": [None, ""]}}}},
                {"tests": {"$elemMatch": {"test": test, "result1": {"$in": [None, ""]}, "result2": {"$in": [None, ""]}}}},
            ]}
        query.setdefault("$and", []).append(pending_test)
    elif pending is False:
        # Result Entered: at least one actual result value, not merely an assigned test.
        entered = {"$regex": r"\S", "$options": "i"}
        query.setdefault("$and", []).append({"$or": [
            {"samples.tests.result1": entered}, {"samples.tests.result2": entered},
            {"tests.result1": entered}, {"tests.result2": entered},
            {"results.value": entered},
        ]})

    total = await db.records.count_documents(query)
    skip = max(0, (page - 1) * page_size)
    # Sort the complete matching set BEFORE pagination, not just the visible page.
    allowed_sort = {"date", "name", "age", "district", "requestingInstitution",
                    "lab_number", "epid_number", "sample_type", "test", "result",
                    "result_date", "tat"}
    if sort_by not in allowed_sort:
        raise HTTPException(status_code=400, detail="Unsupported sort column")
    if sort_dir not in {"asc", "desc"}:
        raise HTTPException(status_code=400, detail="Unsupported sort direction")
    direction = 1 if sort_dir == "asc" else -1
    first_sample = {"$arrayElemAt": [{"$ifNull": ["$samples", []]}, 0]}
    first_test = {"$arrayElemAt": [{"$ifNull": ["$_sort_sample.tests", []]}, 0]}
    # Fallbacks retain support for historical records without samples.
    stages = [
        {"$match": query},
        {"$addFields": {"_sort_sample": first_sample}},
        {"$addFields": {"_sort_test": first_test}},
    ]
    expressions = {
        "date": "$date", "name": {"$toLower": {"$ifNull": ["$name", ""]}},
        "age": {"$add": [
            {"$multiply": [{"$convert": {"input": {"$ifNull": ["$age_years", "$age"]},
                "to": "double", "onError": -1, "onNull": -1}}, 372]},
            {"$multiply": [{"$convert": {"input": "$age_months", "to": "double", "onError": 0, "onNull": 0}}, 31]},
            {"$convert": {"input": "$age_days", "to": "double", "onError": 0, "onNull": 0}},
        ]},
        "district": {"$toLower": {"$ifNull": ["$district", ""]}},
        "requestingInstitution": {"$toLower": {"$ifNull": ["$requesting_institution", ""]}},
        "lab_number": {"$ifNull": ["$_sort_sample.lab_number", "$lab_number"]},
        "epid_number": {"$ifNull": ["$_sort_sample.epid_number", "$epid_number"]},
        "sample_type": {"$toLower": {"$ifNull": ["$_sort_sample.sample_type", "$sample_type"]}},
        "test": {"$toLower": {"$ifNull": ["$_sort_test.test", "$test"]}},
        "result_date": {"$ifNull": ["$_sort_test.result_date", "$result_date"]},
    }
    if sort_by == "lab_number":
        # Extract numeric sequence from e.g. MDS 2491/26 for numerical ordering.
        stages.append({"$addFields": {"_lab_text": {"$ifNull": ["$_sort_sample.lab_number", "$lab_number"]}}})
        stages.append({"$addFields": {"_lab_match": {"$regexFind": {"input": {"$ifNull": ["$_lab_text", ""]}, "regex": r"[0-9]+"}}}})
        sort_expr = {"$convert": {"input": "$_lab_match.match", "to": "long", "onError": -1, "onNull": -1}}
    elif sort_by == "result":
        # Pending first, then positive, negative, indeterminate, other.
        value = {"$toLower": {"$ifNull": ["$_sort_test.result1", ""]}}
        sort_expr = {"$switch": {"branches": [
            {"case": {"$eq": [value, ""]}, "then": 0},
            {"case": {"$eq": [value, "positive"]}, "then": 1},
            {"case": {"$eq": [value, "negative"]}, "then": 2},
            {"case": {"$eq": [value, "indeterminate"]}, "then": 3},
        ], "default": 4}}
    elif sort_by == "tat":
        sort_expr = {"$cond": [{"$and": [
            {"$regexMatch": {"input": {"$ifNull": ["$date", ""]}, "regex": r"^\d{4}-\d{2}-\d{2}$"}},
            {"$regexMatch": {"input": {"$ifNull": ["$_sort_test.result_date", ""]}, "regex": r"^\d{4}-\d{2}-\d{2}$"}},
        ]}, {"$dateDiff": {"startDate": {"$dateFromString": {"dateString": "$date", "onError": None}},
                            "endDate": {"$dateFromString": {"dateString": "$_sort_test.result_date", "onError": None}}, "unit": "day"}}, 999999]}
    else:
        sort_expr = expressions[sort_by]
    stages.extend([
        {"$addFields": {"_sort_value": sort_expr}},
        {"$sort": {"_sort_value": direction, "date": -1, "created_at": -1, "id": 1}},
        {"$skip": skip}, {"$limit": page_size},
        {"$project": {"_id": 0, "_sort_sample": 0, "_sort_test": 0, "_sort_value": 0,
                      "_lab_text": 0, "_lab_match": 0}},
    ])
    items = await db.records.aggregate(stages).to_list(page_size)
    institution_values = {str(it.get("requesting_institution") or "").casefold()
                          for it in items if it.get("requesting_institution")}
    pending_institutions = set()
    if institution_values:
        pending_institutions = {str(d.get("value") or "").casefold()
                                async for d in db.institutions.find(
                                    {"value_lower": {"$in": list(institution_values)},
                                     "status": "pending"}, {"_id": 0, "value": 1})}
    for it in items:
        it["institution_status"] = (
            "pending" if str(it.get("requesting_institution") or "").casefold() in pending_institutions
            else "approved"
        )
        _serialize_record(it)
    return {"total": total, "page": page, "page_size": page_size, "items": items}


# BEGIN MDS DIPHTHERIA AST 2026-12
class DiphtheriaASTPayload(BaseModel):
    entries: List[Dict[str, Any]] = Field(default_factory=list)
    expected_updated_at: Optional[str] = None


def _normalize_diphtheria_ast(record: dict, entries: List[Dict[str, Any]]) -> list:
    """Only positive Diphtheria culture tests may have manually interpreted AST."""
    eligible = {}
    for sample in record.get("samples") or []:
        if normalize_key(sample.get("dataset") or record.get("dataset")) != "diphtheria":
            continue
        for test in sample.get("tests") or []:
            if ("culture" in str(test.get("test") or "").casefold()
                and str(test.get("result1") or "").strip().casefold() == "positive"
                and str(test.get("result2") or "").strip()):
                eligible[(str(sample.get("id")), str(test.get("id")))] = str(test.get("result2") or "").strip()
    if len(entries) > len(eligible):
        raise HTTPException(status_code=400, detail="Too many AST entries for eligible Diphtheria cultures")
    cleaned = []
    used_keys = set()
    allowed = {"Susceptible", "Intermediate", "Resistant", "Susceptible, increased exposure", "Not interpreted"}
    for entry in entries:
        if not isinstance(entry, dict):
            raise HTTPException(status_code=400, detail="Invalid AST entry")
        sample_id = str(entry.get("sample_id") or "").strip()
        test_id = str(entry.get("test_id") or "").strip()
        key = (sample_id, test_id)
        if key not in eligible or key in used_keys:
            raise HTTPException(status_code=400, detail="AST must refer to a unique, saved positive Diphtheria culture with organism")
        used_keys.add(key)
        raw_rows = entry.get("antibiotics") or []
        if not isinstance(raw_rows, list) or len(raw_rows) > 40:
            raise HTTPException(status_code=400, detail="An AST can contain up to 40 antibiotic rows")
        rows = []
        antibiotic_seen = set()
        for row in raw_rows:
            if not isinstance(row, dict):
                raise HTTPException(status_code=400, detail="Invalid AST antibiotic row")
            antibiotic = str(row.get("antibiotic") or "").strip()
            mic = str(row.get("mic") or "").strip()
            interpretation = str(row.get("interpretation") or "").strip()
            if not mic and not interpretation:
                continue  # unused default row or empty added row
            if not antibiotic or len(antibiotic) > 120 or not mic or len(mic) > 60:
                raise HTTPException(status_code=400, detail="Complete antibiotic name and MIC for each entered AST row")
            if interpretation not in allowed:
                raise HTTPException(status_code=400, detail=f"Select a valid AST interpretation for {antibiotic}")
            if antibiotic.casefold() in antibiotic_seen:
                raise HTTPException(status_code=400, detail=f"Duplicate AST antibiotic: {antibiotic}")
            antibiotic_seen.add(antibiotic.casefold())
            rows.append({"antibiotic": antibiotic, "mic": mic, "interpretation": interpretation})
        if rows:
            cleaned.append({"sample_id": sample_id, "test_id": test_id, "organism": eligible[key], "antibiotics": rows})
    return cleaned


@api_router.put("/records/{rid}/diphtheria-ast")
async def update_diphtheria_ast(rid: str, payload: DiphtheriaASTPayload, user=Depends(get_current_user)):
    record = await db.records.find_one({"id": rid}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=404, detail="Record not found")
    cleaned = _normalize_diphtheria_ast(record, payload.entries)
    if payload.expected_updated_at and str(record.get("updated_at")) != str(payload.expected_updated_at):
        raise HTTPException(status_code=409, detail="This record has changed. Reload before saving AST.")
    stamped = now_iso()
    result = await db.records.update_one(
        {"id": rid, "updated_at": record.get("updated_at")},
        {"$set": {"diphtheria_ast": cleaned, "diphtheria_ast_updated_by": user["user_id"],
                  "diphtheria_ast_updated_at": stamped, "updated_at": stamped}},
    )
    if result.matched_count != 1:
        raise HTTPException(status_code=409, detail="Record changed during AST save. Reload before retrying.")
    return {"ok": True, "diphtheria_ast": cleaned, "updated_at": stamped}
# END MDS DIPHTHERIA AST 2026-12

class ReportRemarksPayload(BaseModel):
    report_remarks: str = ""


@api_router.put("/records/{rid}/report-remarks")
async def save_report_remarks(rid: str, payload: ReportRemarksPayload, user=Depends(get_current_user)):
    # A report-specific field: never overwrite clinical sample/test remarks.
    text = payload.report_remarks.strip()
    if len(text) > 5000:
        raise HTTPException(status_code=400, detail="Report remarks must not exceed 5000 characters")
    result = await db.records.update_one(
        {"id": rid},
        {"$set": {"report_remarks": text, "report_remarks_updated_at": now_iso(),
                  "report_remarks_updated_by": user["user_id"]}},
    )
    if not result.matched_count:
        raise HTTPException(status_code=404, detail="Record not found")
    return {"id": rid, "report_remarks": text}


# Capture the reference information once, when the individual report is first issued.
# An empty snapshot is intentional: later Master Data changes must not populate it.
@api_router.post("/records/{rid}/issue-reference-snapshot")
async def issue_reference_snapshot(rid: str, user=Depends(get_current_user)):
    record = await db.records.find_one({"id": rid}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=404, detail="Record not found")
    if "report_reference_snapshot" in record:
        return {"report_reference_snapshot": record["report_reference_snapshot"],
                "report_reference_issued_at": record.get("report_reference_issued_at")}

    # Include hidden reference settings as well, to preserve their display flag.
    references = await db.test_references.find({}, {"_id": 0}).to_list(5000)
    by_key = {(str(ref.get("dataset") or "").casefold(),
               str(ref.get("test") or "").strip().casefold()): ref for ref in references}
    snapshot = []
    seen = set()
    samples = record.get("samples") or [{"dataset": record.get("dataset"),
                                         "tests": record.get("tests") or []}]
    for sample in samples:
        dataset = str(sample.get("dataset") or record.get("dataset") or "").casefold()
        for test in sample.get("tests") or []:
            test_name = str(test.get("test") or test.get("name") or "").strip()
            key = (dataset, test_name.casefold())
            if not test_name or key in seen:
                continue
            seen.add(key)
            ref = by_key.get(key)
            if ref:
                snapshot.append({"dataset": dataset, "test": test_name,
                                 "normal_range": ref.get("normal_range", ""),
                                 "unit": ref.get("unit", ""),
                                 "reference_remarks": ref.get("reference_remarks", ""),
                                 "display_on_report": ref.get("display_on_report", True)})

    # Atomic first-issue wins, including when two users print simultaneously.
    issued_at = now_iso()
    updated = await db.records.find_one_and_update(
        {"id": rid, "report_reference_snapshot": {"$exists": False}},
        {"$set": {"report_reference_snapshot": snapshot,
                  "report_reference_issued_at": issued_at,
                  "report_reference_issued_by": user["user_id"]}},
        return_document=ReturnDocument.AFTER, projection={"_id": 0})
    if updated is None:
        updated = await db.records.find_one({"id": rid}, {"_id": 0})
    return {"report_reference_snapshot": updated.get("report_reference_snapshot", []),
            "report_reference_issued_at": updated.get("report_reference_issued_at")}


@api_router.get("/records/{rid}")
async def get_record(rid: str, user=Depends(get_current_user)):
    doc = await db.records.find_one({"id": rid}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Not found")
    return _serialize_record(doc)



def _previous_sample_for_update(
    sample: Dict[str, Any],
    index: int,
    existing_samples: List[Dict[str, Any]],
    existing_by_id: Dict[str, Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Only a verified sample ID identifies an existing sample.

    Never match by lab number or array position: either can silently attach
    a new sample to an existing number when editing a patient.
    """
    sample_id = str(sample.get("id") or "")
    return existing_by_id.get(sample_id) if sample_id else None


def _sequence_from_mr_lab_number(value: str) -> Optional[int]:
    match = re.search(r"(\d+)(?:\s*/\s*\d{2,4})?\s*$", str(value or "").strip())
    return int(match.group(1)) if match else None


def _sequence_from_rabies_lab_number(
    value: str,
) -> tuple[Optional[int], Optional[int]]:
    match = re.search(
        r"(\d+)\s*/\s*(\d{2,4})\s*$",
        str(value or "").strip(),
    )
    if not match:
        return None, None
    sequence = int(match.group(1))
    year_part = int(match.group(2))
    year = 2000 + year_part if year_part < 100 else year_part
    return sequence, year


def _sequence_from_pertussis_lab_number(
    value: str,
) -> Optional[int]:
    match = re.search(r"(\d+)(?:\s*/\s*\d{2,4})?\s*$", str(value or "").strip())
    return int(match.group(1)) if match else None


@api_router.put("/records/{rid}")
async def update_record(rid: str, payload: LabRecordUpdate, user=Depends(get_current_user)):
    existing = await db.records.find_one({"id": rid}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Not found")

    raw = payload.model_dump(exclude_unset=True)
    expected_updated_at = raw.get("expected_updated_at")
    # Age fields must allow explicit nulls so a user can clear a previously entered component.
    age_fields = {"age", "age_years", "age_months", "age_days"}
    update = {key: value for key, value in raw.items()
              if (value is not None or key in age_fields)
              and key not in {"auto_assign_tests", "expected_updated_at"}}
    if "requesting_institution" in update:
        update["requesting_institution"] = await _resolve_institution(
            update["requesting_institution"]
        ) or None
    dataset_doc = await get_dataset(update.get("dataset") or existing.get("dataset") or "routine")
    if "dataset" in update:
        update["dataset"] = dataset_doc["key"]
    update.pop("lab_number", None)  # laboratory identity is server-owned

    sample_fields = {"samples", "sample_type", "tests", "test", "results", "result_date", "auto_assign_tests"}
    if sample_fields.intersection(raw):
        samples = await _samples_from_payload(payload, dataset_doc)
        if not samples:
            raise HTTPException(status_code=400, detail="At least one sample with one test is required")
        validate_sample_conditions(samples)
        _validate_unique_sample_types(samples)
        _validate_not_tested_reasons(samples, existing.get("samples") or [])
        _validate_result_dates(update.get("date", existing.get("date")), samples, update.get("result_date", existing.get("result_date")))

        existing_samples = existing.get("samples") or []
        _protect_existing_samples(existing_samples, samples)
        existing_by_id = {
            str(sample.get("id")): sample
            for sample in existing_samples
            if sample.get("id")
        }

        # Never accept a client-provided number for a new sample.
        # Existing sample numbers are authoritative only when the ID matches.
        for sample in samples:
            previous = existing_by_id.get(str(sample.get("id") or ""))
            sample["lab_number"] = previous.get("lab_number") if previous else None
            if not previous:
                sample["id"] = f"sample_{uuid.uuid4().hex}"

        # Reattach the existing assigned number before any numbering logic.
        # Correcting sample type must never make an existing sample consume a
        # new sequence.
        for sample_index, sample in enumerate(samples):
            previous = _previous_sample_for_update(
                sample,
                sample_index,
                existing_samples,
                existing_by_id,
            )
            if not previous:
                continue

            previous_dataset = normalize_key(
                previous.get("dataset")
                or existing.get("dataset")
                or ""
            )
            current_dataset = normalize_key(
                sample.get("dataset")
                or dataset_doc["key"]
            )

            if previous_dataset == current_dataset:
                sample["lab_number"] = previous.get("lab_number")


        mr_number = existing.get("mr_patient_number")
        mr_year = existing.get("mr_sequence_year")

        if any(
            sample.get("dataset") == "mr_surveillance"
            for sample in samples
        ):
            if not mr_number:
                for previous in existing_samples:
                    if previous.get("dataset") != "mr_surveillance":
                        continue
                    mr_number = _sequence_from_mr_lab_number(
                        previous.get("lab_number")
                    )
                    if mr_number:
                        break

            if not mr_number:
                mr_number, mr_year = await generate_mr_patient_number()
            elif not mr_year:
                prior = next((str(x.get("lab_number") or "") for x in existing_samples if x.get("dataset") == "mr_surveillance"), "")
                match = re.search(r"/(\d{2,4})$", prior)
                mr_year = (2000 + int(match.group(1)) if len(match.group(1)) == 2 else int(match.group(1))) if match else lab_year()
            assign_mr_lab_numbers(samples, int(mr_number), int(mr_year))
            for sample in samples:
                previous = next((x for x in existing_samples if x.get("id") == sample.get("id") and x.get("dataset") == "mr_surveillance"), None)
                if previous and previous.get("lab_number"):
                    sample["lab_number"] = previous["lab_number"]
            update["mr_patient_number"] = int(mr_number)
            update["mr_sequence_year"] = int(mr_year)

        rabies_number = existing.get("rabies_patient_number")
        rabies_year = existing.get("rabies_sequence_year")
        if any(sample.get("dataset") == "rabies" for sample in samples):
            if not rabies_number:
                for previous in existing_samples:
                    if previous.get("dataset") != "rabies":
                        continue
                    (
                        rabies_number,
                        recovered_year,
                    ) = _sequence_from_rabies_lab_number(
                        previous.get("lab_number")
                    )
                    if rabies_number:
                        rabies_year = (
                            rabies_year
                            or recovered_year
                            or lab_year()
                        )
                        break

            if not rabies_number:
                rabies_number, rabies_year = await generate_rabies_patient_number()
            elif not rabies_year:
                rabies_year = lab_year()
            assign_rabies_lab_numbers(samples, int(rabies_number), int(rabies_year))
            for sample in samples:
                previous = next((x for x in existing_samples if x.get("id") == sample.get("id") and x.get("dataset") == "rabies"), None)
                if previous and previous.get("lab_number"):
                    sample["lab_number"] = previous["lab_number"]
            update["rabies_patient_number"] = int(rabies_number)
            update["rabies_sequence_year"] = int(rabies_year)

        pertussis_number = existing.get("pertussis_patient_number")
        pertussis_year = existing.get("pertussis_sequence_year")
        if any(
            sample.get("dataset") == "pertussis"
            for sample in samples
        ):
            if not pertussis_number:
                for previous in existing_samples:
                    if previous.get("dataset") != "pertussis":
                        continue
                    pertussis_number = _sequence_from_pertussis_lab_number(
                        previous.get("lab_number")
                    )
                    if pertussis_number:
                        break

            if not pertussis_number:
                (
                    pertussis_number,
                    pertussis_year,
                    pertussis_master_prefix,
                ) = await generate_pertussis_patient_number()
            else:
                if not pertussis_year:
                    prior = next((str(x.get("lab_number") or "") for x in existing_samples if x.get("dataset") == "pertussis"), "")
                    match = re.search(r"/(\d{2,4})$", prior)
                    pertussis_year = (2000 + int(match.group(1)) if len(match.group(1)) == 2 else int(match.group(1))) if match else lab_year()
                pertussis_dataset = await get_dataset("pertussis")
                pertussis_master_prefix = str(
                    pertussis_dataset.get("prefix") or "WP"
                ).strip()

            assign_pertussis_lab_numbers(
                samples,
                int(pertussis_number),
                pertussis_master_prefix,
                pertussis_year,
            )
            for sample in samples:
                previous = next((x for x in existing_samples if x.get("id") == sample.get("id") and x.get("dataset") == "pertussis"), None)
                if previous and previous.get("lab_number"):
                    sample["lab_number"] = previous["lab_number"]
            update["pertussis_patient_number"] = int(
                pertussis_number
            )
            update["pertussis_sequence_year"] = int(
                pertussis_year
            )

        for sample_index, sample in enumerate(samples):
            previous = _previous_sample_for_update(
                sample,
                sample_index,
                existing_samples,
                existing_by_id,
            )

            if (
                sample.get("dataset")
                not in {"mr_surveillance", "rabies", "pertussis"}
                and not sample.get("lab_number")
                and previous
                and normalize_key(previous.get("dataset") or "")
                == normalize_key(sample.get("dataset") or "")
            ):
                sample["lab_number"] = previous.get("lab_number")

            if (
                sample.get("dataset")
                not in {"mr_surveillance", "rabies", "pertussis"}
                and not sample.get("lab_number")
            ):
                # Only a genuinely new sample reaches this point.
                sample["lab_number"] = await generate_lab_number(
                    sample.get("dataset") or dataset_doc["key"]
                )

        update["samples"] = samples
        update["lab_number"] = samples[0]["lab_number"]
        update.update(_legacy_from_samples(samples))

    final_samples = update.get("samples", existing.get("samples") or [])
    _validate_result_dates(update.get("date", existing.get("date")), final_samples, update.get("result_date", existing.get("result_date")))
    # Sequence chronology is a registration rule, not a result-entry rule.
    # An approved backdated registration can make neighboring existing numbers
    # appear out of order. Do not reject edits to untouched registrations.
    # Re-check chronology when the date, dataset, or specimen identity changes.
    proposed_date = update.get("date", existing.get("date"))
    registration_unchanged = preserves_registration_identity(
        existing, proposed_date, final_samples,
        proposed_dataset=update.get("dataset", existing.get("dataset")),
    )
    authorized_backdate_unchanged = preserves_authorized_backdated_registration(
        existing, proposed_date, final_samples
    )
    if not (registration_unchanged or authorized_backdate_unchanged):
        await _check_lab_date_order(proposed_date, final_samples, exclude_id=rid)

    if not existing.get("patient_id"):
        update["patient_id"] = await generate_patient_id()

    if not update:
        raise HTTPException(status_code=400, detail="Nothing to update")
    update["updated_at"] = now_iso()
    selector = {"id": rid}
    if expected_updated_at:
        selector["updated_at"] = existing.get("updated_at")
        if str(existing.get("updated_at") or "") != str(expected_updated_at):
            raise HTTPException(status_code=409, detail="This record has been modified by another user. Reload before saving.")
    outcome = await db.records.update_one(selector, {"$set": update})
    if outcome.matched_count != 1:
        raise HTTPException(status_code=409, detail="This record changed while you were editing. Reload before saving.")

    institution = await _resolve_institution(update.get("requesting_institution"))
    if institution:
        await _register_institution(institution, user)
    return _serialize_record(await db.records.find_one({"id": rid}, {"_id": 0}))


class AdminSampleRemovalPayload(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)
    confirm_lab_number: str = Field(min_length=1, max_length=100)
    expected_updated_at: str = Field(min_length=1)


@api_router.post('/records/{rid}/samples/{sample_id}/admin-remove')
async def admin_remove_registered_sample(
    rid: str,
    sample_id: str,
    payload: AdminSampleRemovalPayload,
    user=Depends(require_master_access),
):
    # This is deliberately separate from ordinary record editing and the
    # whole-patient deletion endpoint. It cannot run without an active
    # administrator Master Data unlock for the authenticated session.
    reason = str(payload.reason or '').strip()
    if len(reason) < 10:
        raise HTTPException(status_code=400, detail='Enter a removal reason (at least 10 characters)')

    existing = await db.records.find_one({'id': rid}, {'_id': 0})
    if not existing:
        raise HTTPException(status_code=404, detail='Patient record not found')
    if str(existing.get('updated_at') or '') != str(payload.expected_updated_at or ''):
        raise HTTPException(status_code=409, detail='Record changed. Reload before removing a sample')
    try:
        removed, remaining = plan_registered_sample_removal(
            existing, sample_id, payload.confirm_lab_number
        )
    except SampleRemovalError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    # Keep the original numbered specimen in the audit snapshot, not among
    # active samples. The dataset number counter is never decremented/reused.
    timestamp = now_iso()
    removal_event = {
        'id': f'sample_removal_{uuid.uuid4().hex}',
        'removed_at': timestamp,
        'removed_by_user_id': user['user_id'],
        'removed_by_email': user.get('email') or '',
        'reason': reason,
        'sample_id': sample_id,
        'lab_number': removed.get('lab_number'),
        'sample_type': removed.get('sample_type'),
        'dataset': removed.get('dataset') or existing.get('dataset'),
        'sample_snapshot': copy.deepcopy(removed),
    }
    first = remaining[0]
    compatibility = _legacy_from_samples(remaining)
    updated = await db.records.update_one(
        {'id': rid, 'updated_at': existing.get('updated_at')},
        {
            '$set': {
                'samples': remaining,
                'dataset': first.get('dataset') or existing.get('dataset'),
                'lab_number': first.get('lab_number'),
                'updated_at': timestamp,
                **compatibility,
            },
            '$push': {'sample_removal_history': removal_event},
        },
    )
    if updated.matched_count != 1:
        raise HTTPException(status_code=409, detail='Record changed during removal. Reload and retry')
    return {
        'ok': True,
        'removed_sample_id': sample_id,
        'removed_lab_number': removed.get('lab_number'),
        'remaining_samples': len(remaining),
        'audit_event_id': removal_event['id'],
        'updated_at': timestamp,
    }


@api_router.get("/records/{rid}/samples/{sample_id}/tests/{test_id}/admin-remove-check")
async def admin_check_registered_test_removal(
    rid: str,
    sample_id: str,
    test_id: str,
    user=Depends(require_master_access),
):
    """Read-only eligibility check for administrators, with specific blockers."""
    existing = await db.records.find_one({"id": rid}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Patient record not found")
    try:
        review = review_registered_test_removal(existing, sample_id, test_id)
    except TestRemovalError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {**review, "read_only": True}


class AdminTestRemovalPayload(BaseModel):
    reason: str = Field(min_length=10, max_length=1000)
    confirm_lab_number: str = Field(min_length=1, max_length=100)
    confirm_test_name: str = Field(min_length=1, max_length=300)
    expected_updated_at: str = Field(min_length=1)
    acknowledge_report_revision: bool = False


@api_router.post("/records/{rid}/samples/{sample_id}/tests/{test_id}/admin-remove")
async def admin_remove_registered_test(
    rid: str,
    sample_id: str,
    test_id: str,
    payload: AdminTestRemovalPayload,
    user=Depends(require_master_access),
):
    """Remove one pending, non-panel test with an auditable full snapshot.

    A previous result correction may already have cleared the result. This
    endpoint records the current state, not an unavailable historical value.
    """
    existing = await db.records.find_one({"id": rid}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Patient record not found")
    if str(existing.get("updated_at") or "") != str(payload.expected_updated_at):
        raise HTTPException(status_code=409, detail="Record changed; reload before removing a test")
    try:
        removed, remaining_samples, affected_sample = plan_registered_test_removal(
            existing, sample_id, test_id,
            payload.confirm_lab_number, payload.confirm_test_name,
            acknowledge_report_revision=payload.acknowledge_report_revision,
        )
    except TestRemovalError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error

    timestamp = now_iso()
    report_snapshot_present = (
        "report_reference_snapshot" in existing or
        bool(existing.get("report_reference_issued_at"))
    )
    event_id = f"test_removal_{uuid.uuid4().hex}"
    event = {
        "id": event_id,
        "removed_at": timestamp,
        "removed_by_user_id": user["user_id"],
        "removed_by_email": user.get("email") or "",
        "reason": payload.reason.strip(),
        "sample_id": sample_id,
        "lab_number": affected_sample.get("lab_number"),
        "test_id": test_id,
        "test_name": removed.get("test"),
        "test_snapshot": removed,
        "report_reference_snapshot_existed": report_snapshot_present,
        "report_revision_acknowledged": bool(payload.acknowledge_report_revision),
    }
    updates = {
        "samples": remaining_samples,
        "updated_at": timestamp,
        **_legacy_from_samples(remaining_samples),
    }
    if report_snapshot_present:
        # Preserve the original frozen report references and full previous
        # laboratory test list for later clinical/audit review.
        event["prior_report_context"] = {
            "report_reference_snapshot": copy.deepcopy(existing.get("report_reference_snapshot")),
            "report_reference_issued_at": existing.get("report_reference_issued_at"),
            "report_reference_issued_by": existing.get("report_reference_issued_by"),
            "samples_before_correction": copy.deepcopy(existing.get("samples") or []),
        }
        updates.update({
            "report_revision_required": True,
            "report_revision_marked_at": timestamp,
            "report_revision_marked_by": user["user_id"],
            "report_revision_trigger_event_id": event_id,
            "report_revision_reason": payload.reason.strip(),
        })
    # Compare-and-swap protects against edits to the samples AND against a
    # concurrent first report issue, which does not update updated_at.
    selector = {
        "id": rid,
        "updated_at": existing.get("updated_at"),
        "samples": existing.get("samples", []),
        "report_reference_snapshot": (
            existing["report_reference_snapshot"]
            if "report_reference_snapshot" in existing
            else {"$exists": False}
        ),
    }
    result = await db.records.update_one(
        selector,
        {"$set": updates, "$push": {"test_removal_history": event}},
    )
    if result.matched_count != 1:
        raise HTTPException(status_code=409, detail="Record changed; reload and retry")
    return {
        "ok": True,
        "removed_test_id": test_id,
        "removed_test_name": removed.get("test"),
        "lab_number": affected_sample.get("lab_number"),
        "remaining_tests": len(affected_sample.get("tests") or []),
        "audit_event_id": event["id"],
        "report_revision_required": report_snapshot_present,
        "updated_at": timestamp,
    }


@api_router.delete("/records/{rid}")
async def delete_record(
    rid: str,
    user=Depends(require_master_access),
):
    record = await db.records.find_one(
        {"id": rid},
        {"_id": 0, "id": 1, "name": 1, "lab_number": 1},
    )
    if not record:
        raise HTTPException(status_code=404, detail="Record not found")

    result = await db.records.delete_one({"id": rid})
    if result.deleted_count != 1:
        raise HTTPException(
            status_code=500,
            detail="Record could not be deleted",
        )

    return {
        "ok": True,
        "deleted_id": rid,
        "name": record.get("name"),
        "lab_number": record.get("lab_number"),
    }


# ---------- Bulk result apply ----------
@api_router.post("/records/bulk-result")
async def bulk_result(payload: BulkResultPayload, user=Depends(get_current_user)):
    if not payload.ids:
        raise HTTPException(status_code=400, detail="No ids provided")
    if not payload.test.strip():
        raise HTTPException(status_code=400, detail="Test is required")

    # Require one justification for each newly applied Not Tested outcome.
    if "not tested" in {str(payload.result1 or "").strip().casefold(), str(payload.result2 or "").strip().casefold()} and not str(payload.remarks or "").strip():
        raise HTTPException(status_code=400, detail="A test remark is required for Not Tested")

    # Validate all targets before writing any records, to avoid partial bulk updates.
    if payload.result_date:
        for rid in payload.ids:
            record = await db.records.find_one({"id": rid}, {"_id": 0})
            if not record:
                continue
            samples = _serialize_record(record).get("samples") or []
            for sample in samples:
                if payload.sample_id and sample.get("id") != payload.sample_id:
                    continue
                if any(str(t.get("test") or "").strip() == payload.test.strip() for t in sample.get("tests") or []):
                    _validate_result_dates(record.get("date"), [{"tests": [{"test": payload.test, "result_date": payload.result_date}]}])
                    break

    matched = modified = 0
    for rid in payload.ids:
        record = await db.records.find_one({"id": rid}, {"_id": 0})
        if not record:
            continue
        serialized = _serialize_record(record)
        samples = serialized.get("samples") or []
        changed = False
        for sample in samples:
            if payload.sample_id and sample.get("id") != payload.sample_id:
                continue
            for item in sample.get("tests") or []:
                if str(item.get("test") or "").strip() == payload.test.strip():
                    matched += 1
                    item["result1"] = payload.result1 or ""
                    item["result2"] = payload.result2 or ""
                    item["result_date"] = payload.result_date or item.get("result_date")
                    if payload.remarks is not None:
                        item["remarks"] = payload.remarks
                    changed = True
                    break
            if changed:
                break
        if not changed:
            continue
        compatibility = _legacy_from_samples(samples)
        result = await db.records.update_one(
            {"id": rid},
            {"$set": {"samples": samples, **compatibility, "updated_at": now_iso()}},
        )
        modified += result.modified_count
    return {"matched": matched, "modified": modified}


# ---------- Import ----------
def _get_cell(row, *names):
    for name in names:
        key = str(name).lower().replace(" ", "_")
        if key in row and pd.notna(row.get(key)):
            val = row.get(key)
            if str(val).strip() != "":
                return val
    return None


@api_router.post("/records/import")
async def import_records(file: UploadFile = File(...), user=Depends(get_current_user)):
    content = await file.read()
    try:
        if file.filename.lower().endswith((".xlsx", ".xls")):
            df = pd.read_excel(io.BytesIO(content))
        else:
            df = pd.read_csv(io.BytesIO(content))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Parse error: {e}")

    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    required_any = {
        "dataset": ["dataset", "data_set"],
        "date": ["date", "sample_date"],
        "name": ["name", "patient_name", "patient"],
        "district": ["district"],
        "sample_type": ["sample_type", "sample"],
        "test": ["test", "test_name"],
    }
    missing = []
    for label, choices in required_any.items():
        if not any(c in df.columns for c in choices):
            missing.append(label)
    if missing:
        raise HTTPException(status_code=400, detail=f"Missing columns: {missing}")

    inserted = 0
    errors = []
    groups: List[Dict[str, Any]] = []
    current_group = None
    current_key = None
    panel_cache: Dict[tuple, Optional[Dict[str, Any]]] = {}

    async def resolve_import_panel(dataset_key: str, name: str):
        clean_name = " ".join(str(name or "").split()).strip()
        cache_key = (normalize_key(dataset_key), clean_name.lower())
        if cache_key in panel_cache:
            return panel_cache[cache_key]

        candidates = await db.panels.find(
            {"active": {"$ne": False}},
            {"_id": 0},
        ).to_list(5000)

        match = None
        for candidate in candidates:
            if (
                normalize_key(candidate.get("dataset") or "")
                == normalize_key(dataset_key)
                and " ".join(
                    str(candidate.get("name") or "").split()
                ).strip().lower()
                == clean_name.lower()
            ):
                match = candidate
                break

        panel_cache[cache_key] = match
        return match

    # Group only consecutive rows, preserving Excel sequence exactly.
    for idx, row in df.iterrows():
        try:
            row_dict = row.to_dict()
            dataset_raw = str(_get_cell(row_dict, "dataset", "data_set") or "").strip()
            date = normalize_date(_get_cell(row_dict, "date", "sample_date"))
            name = str(_get_cell(row_dict, "name", "patient_name", "patient") or "").strip()
            age_val = _get_cell(row_dict, "age")
            age_years_val = _get_cell(row_dict, "age_years")
            age_months_val = _get_cell(row_dict, "age_months")
            age_days_val = _get_cell(row_dict, "age_days")
            district = str(_get_cell(row_dict, "district") or "").strip()
            sample_type = str(_get_cell(row_dict, "sample_type", "sample") or "").strip()
            test_name = str(_get_cell(row_dict, "test", "test_name") or "").strip()

            if not dataset_raw or not date or not name or not district or not sample_type or not test_name:
                raise ValueError("Dataset, Date, Name, District, Sample Type, and Test are required")

            dataset_doc = await get_dataset(dataset_raw)
            panel = await resolve_import_panel(
                dataset_doc["key"], test_name
            )

            if panel is None and test_name.strip().lower().endswith("panel"):
                raise ValueError(
                    f"Panel '{test_name}' was not found as an active panel "
                    f"for dataset '{dataset_doc.get('name') or dataset_doc['key']}'. "
                    "Check Panel Master name, dataset, active status, and component tests."
                )
            def import_age_part(value, label, upper):
                if value is None:
                    return None
                try:
                    number = float(value)
                    converted = int(number)
                except (ValueError, TypeError, OverflowError) as error:
                    raise ValueError(f"{label} must be a whole number") from error
                if number != converted or not 0 <= converted <= upper:
                    raise ValueError(f"{label} must be an integer between 0 and {upper}")
                return converted
            age_years = import_age_part(
                age_years_val if age_years_val is not None else age_val,
                "Age Years", 150,
            )
            age_months = import_age_part(age_months_val, "Age Months", 11)
            age_days = import_age_part(age_days_val, "Age Days", 30)
            age = age_years if age_years is not None else (
                0 if age_months is not None or age_days is not None else None
            )

            result1 = _get_cell(row_dict, "result_1", "result1", "result", "result_field_1")
            result2 = _get_cell(row_dict, "result_2", "result2", "result_field_2")
            result_date = normalize_date(_get_cell(row_dict, "result_date")) or None
            _validate_result_dates(date, [{"tests": [{"test": test_name, "result_date": result_date}]}])
            remarks = _get_cell(row_dict, "remarks")
            sex = _get_cell(row_dict, "sex", "gender")
            institution = _get_cell(row_dict, "requesting_institution", "institution")
            epid_number = _get_cell(row_dict, "epid_number", "epid")

            key = (dataset_doc["key"], date, name, age_years, age_months, age_days,
                   district, sample_type)
            test_item = {
                "test": test_name,
                "result1": str(result1).strip() if result1 is not None else None,
                "result2": str(result2).strip() if result2 is not None else None,
                "result_date": result_date,
            }

            if current_group is None or key != current_key:
                current_group = {
                    "row": int(idx) + 2,
                    "dataset": dataset_doc["key"],
                    "date": date,
                    "name": name,
                    "age": age,
                    "age_years": age_years,
                    "age_months": age_months,
                    "age_days": age_days,
                    "district": district,
                    "sample_type": sample_type,
                    "tests": [],
                    "assigned_panels": [],
                    "remarks": str(remarks).strip() if remarks is not None else None,
                    "sex": str(sex).strip() if sex is not None else None,
                    "requesting_institution": await _resolve_institution(institution) or None,
                    "epid_number": str(epid_number).strip() if epid_number is not None else None,
                }
                groups.append(current_group)
                current_key = key

            if panel:
                panel_id = str(panel.get("id") or "").strip()
                panel_name = str(panel.get("name") or test_name).strip()
                panel_tests = [
                    str(value).strip()
                    for value in (panel.get("tests") or [])
                    if str(value).strip()
                ]
                if not panel_tests:
                    raise ValueError(
                        f"Panel '{panel_name}' has no component tests"
                    )

                if any(
                    str(p.get("panel_name") or "").lower()
                    == panel_name.lower()
                    for p in current_group["assigned_panels"]
                ):
                    raise ValueError(
                        f"Duplicate panel in same consecutive group: {panel_name}"
                    )

                current_group["assigned_panels"].append({
                    "panel_id": panel_id,
                    "panel_name": panel_name,
                    "tests": panel_tests,
                })

                existing = {
                    str(t.get("test") or "").lower(): t
                    for t in current_group["tests"]
                }
                for component in panel_tests:
                    source = {
                        "type": "panel",
                        "id": panel_id,
                        "name": panel_name,
                    }
                    key_name = component.lower()
                    if key_name in existing:
                        sources = existing[key_name].setdefault(
                            "sources", []
                        )
                        if not any(
                            s.get("type") == "panel"
                            and (
                                s.get("id") == panel_id
                                or str(s.get("name") or "").lower()
                                == panel_name.lower()
                            )
                            for s in sources
                        ):
                            sources.append(source)
                    else:
                        item = {
                            "test": component,
                            "result1": None,
                            "result2": None,
                            "result_date": None,
                            "remarks": None,
                            "sources": [source],
                        }
                        current_group["tests"].append(item)
                        existing[key_name] = item
            else:
                duplicate = next(
                    (
                        t for t in current_group["tests"]
                        if str(t.get("test") or "").lower()
                        == test_name.lower()
                    ),
                    None,
                )
                if duplicate:
                    sources = duplicate.setdefault("sources", [])
                    if (
                        any(s.get("type") == "panel" for s in sources)
                        and not any(
                            s.get("type") != "panel" for s in sources
                        )
                    ):
                        sources.append({
                            "type": "manual",
                            "id": None,
                            "name": test_name,
                        })
                        duplicate["result1"] = test_item["result1"]
                        duplicate["result2"] = test_item["result2"]
                        duplicate["result_date"] = test_item["result_date"]
                    else:
                        raise ValueError(
                            f"Duplicate test in same consecutive group: {test_name}"
                        )
                else:
                    test_item["sources"] = [{
                        "type": "manual",
                        "id": None,
                        "name": test_name,
                    }]
                    current_group["tests"].append(test_item)

        except Exception as e:
            errors.append({"row": int(idx) + 2, "error": str(e)})

    for group in groups:
        try:
            _validate_result_dates(group["date"], [{"tests": group["tests"]}])
            await _check_lab_date_order(group["date"], [{"dataset": group["dataset"], "lab_number": None}])
            lab_number = await generate_lab_number(group["dataset"])
            sample = {
                "id": f"sample_{uuid.uuid4().hex[:12]}",
                "dataset": group["dataset"],
                "lab_number": lab_number,
                "epid_number": group.get("epid_number"),
                "sample_type": group["sample_type"],
                "tests": _validate_tests(group["tests"]),
                "assigned_panels": group.get("assigned_panels", []),
                "remarks": None,
            }
            samples = [sample]
            legacy = _legacy_from_samples(samples)
            rec = {
                "id": str(uuid.uuid4()),
                "patient_id": await generate_patient_id(),
                "dataset": group["dataset"],
                "lab_number": lab_number,
                "date": group["date"],
                "name": group["name"],
                "age": group["age"],
                "age_years": group["age_years"],
                "age_months": group["age_months"],
                "age_days": group["age_days"],
                "district": group["district"],
                "sex": group.get("sex"),
                "requesting_institution": group.get("requesting_institution"),
                "epid_number": group.get("epid_number"),
                "samples": samples,
                "remarks": group.get("remarks"),
                "created_by": user["user_id"],
                "created_at": now_iso(),
                "updated_at": now_iso(),
                **legacy,
            }
            await db.records.insert_one(rec)
            if rec.get("requesting_institution"):
                await _register_institution(rec["requesting_institution"], user)
            inserted += 1
        except Exception as e:
            errors.append({"row": group.get("row"), "error": str(e)})

    return {"inserted": inserted, "errors": errors[:50]}


# ---------- Export ----------
def _flatten_records_for_export(records: List[dict]) -> List[dict]:
    rows = []
    for record in records:
        record = _serialize_record(record)
        samples = record.get("samples") or []
        if not samples:
            samples = [{"sample_type": record.get("sample_type", ""), "tests": record.get("tests") or []}]
        first_row = True
        for sample in samples:
            tests = sample.get("tests") or [{"test": "", "result1": "", "result2": "", "result_date": ""}]
            for test in tests:
                rows.append({
                    "Lab Number": sample.get("lab_number", "") or record.get("lab_number", ""),
                    "Date": record.get("date", "") if first_row else "",
                    "Name": record.get("name", "") if first_row else "",
                    "Age Years": record.get("age_years", record.get("age", "")) if first_row else "",
                    "Age Months": record.get("age_months", "") if first_row else "",
                    "Age Days": record.get("age_days", "") if first_row else "",
                    "Sex": record.get("sex", "") if first_row else "",
                    "District": record.get("district", "") if first_row else "",
                    "Requesting Institution": record.get("requesting_institution", "") if first_row else "",
                    "EPID Number": record.get("epid_number", "") if first_row else "",
                    "Sample Type": sample.get("sample_type", ""),
                    "Sample Quality": sample.get("sample_quality", ""),
                    "Transport Condition": sample.get("transport_condition", ""),
                    "Test": test.get("test", ""),
                    "Result 1": test.get("result1", ""),
                    "Result 2": test.get("result2", ""),
                    "Result Date": test.get("result_date", ""),
                    "Test Remarks": test.get("remarks", ""),
                    "Remarks": record.get("remarks", "") if first_row else "",
                })
                first_row = False
    return rows


@api_router.get("/export")
async def export_records(
    format: str = "csv",
    dataset: Optional[str] = None,
    test: Optional[str] = None,
    district: Optional[str] = None,
    sample_type: Optional[str] = None,
    result_contains: Optional[str] = None,
    search: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    user=Depends(get_current_user),
):
    query: dict = {}
    _apply_filters(query, dataset, test, district, sample_type, result_contains, search, date_from, date_to)
    cursor = db.records.find(query, {"_id": 0}).sort([("date", -1), ("created_at", -1)])
    items = await cursor.to_list(100000)
    if test:
        filtered_items = []
        for item in items:
            serialized = _serialize_record(item)
            matched_samples = []
            for sample in serialized.get("samples") or []:
                matched_tests = [item for item in (sample.get("tests") or []) if str(item.get("test") or "") == test]
                if matched_tests:
                    matched_samples.append({**sample, "tests": matched_tests})
            if matched_samples:
                serialized["samples"] = matched_samples
                serialized.update(_legacy_from_samples(matched_samples))
                filtered_items.append(serialized)
        items = filtered_items
    rows = _flatten_records_for_export(items)
    df = pd.DataFrame(rows)

    if format == "xlsx":
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="LabRecords")
        buf.seek(0)
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename=lab_records_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"},
        )

    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=lab_records_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"},
    )


@api_router.get("/import-template")
async def import_template(format: str = "xlsx", user=Depends(get_current_user)):
    rows = [{
        "Dataset": "Routine",
        "Date": datetime.now().strftime("%Y-%m-%d"),
        "Patient Name": "Sample Patient",
        "Age": 30,
        "Sex": "",
        "District": "Trivandrum",
        "Requesting Institution": "",
        "EPID Number": "",
        "Sample Type": "Serum",
        "Test Name": "Dengue NS1",
        "Result 1": "Positive",
        "Result 2": "",
        "Result Date": datetime.now().strftime("%Y-%m-%d"),
        "Remarks": "",
    }]
    df = pd.DataFrame(rows)
    if format == "xlsx":
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="ImportTemplate")
        buf.seek(0)
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=sphcl_import_template.xlsx"},
        )
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=sphcl_import_template.csv"})


# ---------- Version 2.1 Reports ----------
def _parse_day(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def _tat_days(record_date: Optional[str], result_date: Optional[str]) -> Optional[int]:
    start, end = _parse_day(record_date), _parse_day(result_date)
    return (end - start).days if start and end else None



@api_router.get("/tat-thresholds")
async def list_tat_thresholds(
    dataset: Optional[str] = None,
    user=Depends(get_current_user),
):
    query: Dict[str, Any] = {}
    if dataset:
        query["dataset"] = normalize_key(dataset)

    docs = await db.tat_thresholds.find(
        query,
        {"_id": 0},
    ).sort([("dataset", 1), ("item_type", 1), ("test", 1)]).to_list(5000)
    for doc in docs:
        doc.setdefault("item_type", "test")
    return docs


@api_router.post("/tat-thresholds")
async def save_tat_threshold(
    payload: TatThresholdPayload,
    user=Depends(require_master_access),
):
    dataset = normalize_key(payload.dataset)
    await get_dataset(dataset)

    test = str(payload.test or "").strip()
    if not test:
        raise HTTPException(status_code=400, detail="Test is required")
    if payload.threshold_days < 0:
        raise HTTPException(
            status_code=400,
            detail="TAT threshold cannot be negative",
        )

    item_type = str(payload.item_type or "test").strip().lower()
    if item_type not in {"test", "panel"}:
        raise HTTPException(
            status_code=400,
            detail="TAT item type must be test or panel",
        )

    doc = {
        "dataset": dataset,
        "test": test,
        "item_type": item_type,
        "threshold_days": float(payload.threshold_days),
        "updated_at": datetime.now(timezone.utc),
    }
    await db.tat_thresholds.update_one(
        {
            "dataset": dataset,
            "test": test,
            "item_type": item_type,
        },
        {"$set": doc},
        upsert=True,
    )
    return {**doc, "updated_at": doc["updated_at"].isoformat()}



@api_router.post("/tat-thresholds/bulk")
async def save_tat_thresholds_bulk(
    payload: TatThresholdBulkPayload,
    user=Depends(require_master_access),
):
    dataset = normalize_key(payload.dataset)
    await get_dataset(dataset)

    saved = 0
    deleted = 0
    now = datetime.now(timezone.utc)

    for item in payload.items:
        name = str(item.test or "").strip()
        item_type = str(item.item_type or "test").strip().lower()

        if not name or item_type not in {"test", "panel"}:
            continue

        key = {
            "dataset": dataset,
            "test": name,
            "item_type": item_type,
        }

        if item.threshold_days is None:
            result = await db.tat_thresholds.delete_one(key)
            deleted += result.deleted_count
            continue

        if item.threshold_days < 0:
            raise HTTPException(
                status_code=400,
                detail=f"TAT threshold cannot be negative: {name}",
            )

        await db.tat_thresholds.update_one(
            key,
            {
                "$set": {
                    **key,
                    "threshold_days": float(item.threshold_days),
                    "updated_at": now,
                }
            },
            upsert=True,
        )
        saved += 1

    return {"ok": True, "saved": saved, "deleted": deleted}


@api_router.delete("/tat-thresholds")
async def delete_tat_threshold(
    dataset: str,
    test: str,
    item_type: str = "test",
    user=Depends(require_master_access),
):
    result = await db.tat_thresholds.delete_one(
        {
            "dataset": normalize_key(dataset),
            "test": str(test or "").strip(),
            "item_type": str(item_type or "test").strip().lower(),
        }
    )
    return {"ok": True, "deleted": result.deleted_count}


@api_router.get("/reports/tat")
async def tat_report(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    dataset: Optional[str] = None,
    test: Optional[str] = None,
    district: Optional[str] = None,
    date_basis: str = "completion",
    user=Depends(get_current_user),
):
    # The graph X axis represents completed results. By default the date
    # filter must apply to completion, not registration (which can be years earlier).
    if date_basis not in {"completion", "registration"}:
        raise HTTPException(status_code=422, detail="Date basis must be completion or registration")
    for value in (date_from, date_to):
        if value and (_parse_day(value) is None or
                      len(value) != 10 or _parse_day(value).strftime("%Y-%m-%d") != value):
            raise HTTPException(status_code=422, detail="TAT dates must be valid YYYY-MM-DD")
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="From date must not exceed To date")
    query: Dict[str, Any] = {}
    if date_from or date_to:
        period: Dict[str, str] = {}
        if date_from:
            period["$gte"] = date_from
        if date_to:
            period["$lte"] = date_to
        if date_basis == "registration":
            query["date"] = period
        else:
            query.setdefault("$and", []).append({"$or": [
                {"samples.tests.result_date": period},
                {"tests.result_date": period},
            ]})
    if district:
        query["district"] = {"$regex": re.escape(district), "$options": "i"}

    dataset_key = normalize_key(dataset) if dataset else None
    if dataset_key:
        query.setdefault("$and", []).append({"$or": [
            {"dataset": dataset_key},
            {"samples.dataset": dataset_key},
        ]})

    projection = {
        "_id": 0,
        "id": 1,
        "lab_number": 1,
        "dataset": 1,
        "date": 1,
        "tests": 1,
        "samples.dataset": 1,
        "samples.lab_number": 1,
        "samples.tests": 1,
        "samples.assigned_panels": 1,
    }
    records = await db.records.find(
        query,
        projection,
    ).sort("date", 1).to_list(25000)

    points = []
    not_done = []
    for raw in records:
        record = _serialize_record(raw)
        samples = record.get("samples") or []

        if samples:
            for sample in samples:
                sample_dataset = sample.get("dataset") or record.get("dataset")
                if dataset_key and sample_dataset != dataset_key:
                    continue
                for item in sample.get("tests") or []:
                    if test and item.get("test") != test:
                        continue
                    bucket = _statistics_bucket(item.get("result1"), item.get("result2"))
                    if bucket == "not_done":
                        not_done.append({"lab_number": sample.get("lab_number") or record.get("lab_number"), "dataset": sample_dataset, "test": item.get("test"), "item_type": "test", "status": "Completed — Not Tested"})
                        continue
                    if bucket == "pending":
                        continue
                    tat = _tat_days(
                        record.get("date"),
                        item.get("result_date"),
                    )
                    if tat is None:
                        continue
                    points.append(
                        {
                            "record_id": record.get("id"),
                            "lab_number": sample.get("lab_number")
                            or record.get("lab_number"),
                            "dataset": sample_dataset,
                            "date": record.get("date"),
                            "result_date": item.get("result_date"),
                            "test": item.get("test"),
                            "item_type": "test",
                            "tat_days": tat,
                        }
                    )

                test_by_name = {
                    item.get("test"): item
                    for item in (sample.get("tests") or [])
                    if item.get("test")
                }
                for panel in sample.get("assigned_panels") or []:
                    panel_name = panel.get("panel_name")
                    panel_tests = panel.get("tests") or []
                    if not panel_name or not panel_tests:
                        continue

                    result_dates = []
                    complete = True
                    for test_name in panel_tests:
                        item = test_by_name.get(test_name)
                        if not item or not item.get("result_date") or _statistics_bucket(item.get("result1"), item.get("result2")) in {"pending", "not_done"}:
                            complete = False
                            break
                        result_dates.append(item.get("result_date"))

                    if not complete or not result_dates:
                        continue

                    last_result_date = max(result_dates)
                    panel_tat = _tat_days(
                        record.get("date"),
                        last_result_date,
                    )
                    if panel_tat is None:
                        continue

                    points.append(
                        {
                            "record_id": record.get("id"),
                            "lab_number": sample.get("lab_number")
                            or record.get("lab_number"),
                            "dataset": sample_dataset,
                            "date": record.get("date"),
                            "result_date": last_result_date,
                            "test": panel_name,
                            "item_type": "panel",
                            "tat_days": panel_tat,
                        }
                    )
        else:
            if dataset_key and record.get("dataset") != dataset_key:
                continue
            for item in record.get("tests") or []:
                if test and item.get("test") != test:
                    continue
                bucket = _statistics_bucket(item.get("result1"), item.get("result2"))
                if bucket == "not_done":
                    not_done.append({"lab_number": record.get("lab_number"), "dataset": record.get("dataset"), "test": item.get("test"), "item_type": "test", "status": "Completed — Not Tested"})
                    continue
                if bucket == "pending":
                    continue
                tat = _tat_days(record.get("date"), item.get("result_date"))
                if tat is None:
                    continue
                points.append(
                    {
                        "record_id": record.get("id"),
                        "lab_number": record.get("lab_number"),
                        "dataset": record.get("dataset"),
                        "date": record.get("date"),
                        "result_date": item.get("result_date"),
                        "test": item.get("test"),
                        "item_type": "test",
                        "tat_days": tat,
                    }
                )

    # A record can have results on multiple days. Apply the chosen date basis
    # to each graph point, not just to its parent record.
    if date_from or date_to:
        points = [point for point in points if tat_point_in_date_range(
            point, date_from, date_to, date_basis)]
    values = sorted([point["tat_days"] for point in points])
    median = None
    if values:
        middle = len(values) // 2
        median = (
            values[middle]
            if len(values) % 2
            else (values[middle - 1] + values[middle]) / 2
        )

    return {
        "points": points,
        "not_done": not_done,
        "date_basis": date_basis,
        "suspect_tat_count": sum(suspicious_tat_days(p["tat_days"]) for p in points),
        "summary": {
            "count": len(values),
            "not_done": len(not_done),
            "average": (
                round(sum(values) / len(values), 2)
                if values
                else None
            ),
            "median": median,
            "minimum": min(values) if values else None,
            "maximum": max(values) if values else None,
        },
    }


def _statistics_bucket(result: Any, result2: Any = None) -> str:
    """Result 1 'Not Done' is terminal, irrespective of Result 2."""
    first = str(result or "").strip().lower()
    second = str(result2 or "").strip().lower()
    if first in {"not done", "not tested"}:
        return "not_done"
    if not first and not second:
        return "pending"
    if not first and second in {"not done", "not tested"}:
        return "not_done"
    value = first or second
    if value in {"positive", "negative", "indeterminate"}:
        return value
    return "other"


def _panel_statistics_bucket(component_tests: List[Dict[str, Any]]) -> str:
    if not component_tests:
        return "pending"
    buckets = [_statistics_bucket(t.get("result1"), t.get("result2")) for t in component_tests]
    if "pending" in buckets:
        return "pending"
    if "not_done" in buckets:
        return "not_done"
    if "positive" in buckets:
        return "positive"
    if "indeterminate" in buckets:
        return "indeterminate"
    if "other" in buckets:
        return "other"
    return "negative"


def _add_statistics_row(stats: Dict[str, Dict[str, Any]], name: str, item_type: str, bucket: str) -> None:
    key = f"{item_type}:{name}"
    row = stats.setdefault(key, {"test": name, "item_type": item_type, "total": 0,
        "positive": 0, "negative": 0, "indeterminate": 0, "other": 0,
        "not_done": 0, "pending": 0})
    row["total"] += 1
    row[bucket] += 1


def _sample_panel_test_names(
    sample: Dict[str, Any],
) -> Dict[str, set]:
    panels = {}
    for panel in sample.get("assigned_panels") or []:
        panel_id = str(panel.get("panel_id") or "")
        panel_name = str(panel.get("panel_name") or "").strip()
        if not panel_name:
            continue
        panel_tests = {
            str(value).strip()
            for value in (panel.get("tests") or [])
            if str(value).strip()
        }
        panels[panel_id or panel_name] = {
            "name": panel_name,
            "tests": panel_tests,
        }
    return panels



# Monthly summary: receipt and completion cohorts are intentionally independent.
def _monthly_bucket(value):
    value = str(value or "").strip().lower()
    return _statistics_bucket(value)


async def _monthly_summary_data(date_from: str, date_to: str, selected: List[str]):
    # Inclusive clinical date range; internal comparison uses an exclusive end.
    from datetime import date as calendar_date
    try:
        first = calendar_date.fromisoformat(date_from)
        last = calendar_date.fromisoformat(date_to)
        if first > last:
            raise ValueError("From date exceeds To date")
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="Supply valid From and To dates (YYYY-MM-DD), in order") from exc
    start = first.isoformat()
    end = (last + timedelta(days=1)).isoformat()
    month = first.strftime("%Y-%m") if first.year == last.year and first.month == last.month else ""
    configured = await db.datasets.find({}, {"_id": 0, "key": 1, "name": 1}).to_list(1000)
    names = {d["key"]: d.get("name") or d["key"] for d in configured}
    keys = set(selected or names)
    unknown = keys - set(names)
    if unknown:
        raise HTTPException(status_code=422, detail="Unknown dataset: " + ", ".join(sorted(unknown)))
    thresholds = await db.tat_thresholds.find({}, {"_id": 0}).to_list(10000)
    limits = {(d.get("dataset"), d.get("item_type") or "test", d.get("test")): d.get("threshold_days") for d in thresholds}
    def fresh(key):
        return {"dataset": key, "name": names.get(key, key), "received": 0, "completed": 0, "not_done": 0,
                "tests_performed": 0, "panels_completed": 0,
                "pending": 0, "rejected": 0, "tat_assessed": 0, "tat_within": 0,
                "tat_exceeded": 0, "tat_days_sum": 0, "tat_without_threshold": 0}
    rows = {key: fresh(key) for key in sorted(keys)}
    tests = {}
    # Query both cohorts: older receipts may be completed this month.
    query = {"$or": [{"date": {"$gte": start, "$lt": end}},
                      {"samples.tests.result_date": {"$gte": start, "$lt": end}},
                      {"tests.result_date": {"$gte": start, "$lt": end}}]}
    async for record in db.records.find(query, {"_id": 0}):
        received_date = str(record.get("date") or "")[:10]
        samples = record.get("samples") or [{"dataset": record.get("dataset"),
                                               "tests": record.get("tests") or [],
                                               "assigned_panels": []}]
        for sample in samples:
            key = sample.get("dataset") or record.get("dataset")
            if key not in rows:
                continue
            row = rows[key]
            received = start <= received_date < end
            items = sample.get("tests") or []
            # Workload: one performed assay for each completed test entry in this period.
            # Panel components count as performed assays; the panel is separate.
            for assay in items:
                name = str(assay.get("test") or "").strip()
                result_day = str(assay.get("result_date") or "")[:10]
                state = _statistics_bucket(assay.get("result1"), assay.get("result2"))
                if not performed_assay_in_period(assay, start, end, state):
                    continue
                row["tests_performed"] += 1
                detail = tests.setdefault((key, "test", name), {
                    "dataset": key, "dataset_name": names[key], "item_type": "test",
                    "test": name, "assigned": 0, "performed_in_period": 0,
                    "positive": 0, "negative": 0, "indeterminate": 0,
                    "other": 0, "not_done": 0, "pending": 0,
                })
                detail["performed_in_period"] += 1
            panel_defs = _sample_panel_test_names(sample)
            completed_in_month = any(start <= str(t.get("result_date") or "")[:10] < end and _statistics_bucket(t.get("result1"), t.get("result2")) not in {"pending", "not_done"} for t in items)
            not_done_in_month = any(start <= str(t.get("result_date") or "")[:10] < end and _statistics_bucket(t.get("result1"), t.get("result2")) == "not_done" for t in items)
            if received:
                row["received"] += 1
                if not any(_statistics_bucket(t.get("result1"), t.get("result2")) != "pending" for t in items):
                    row["pending"] += 1
                if str(sample.get("status") or "").lower() == "rejected":
                    row["rejected"] += 1
            if completed_in_month:
                row["completed"] += 1
            if not_done_in_month:
                row["not_done"] += 1
            panel_components = {name for panel in panel_defs.values() for name in panel["tests"]}
            entities = [(t.get("test"), "test", [t]) for t in items
                        if t.get("test") and (t.get("test") not in panel_components or
                        any(src.get("type") != "panel" for src in t.get("sources") or []))]
            for panel in panel_defs.values():
                components = [t for t in items if t.get("test") in panel["tests"]]
                # Preserve a placeholder for each missing assigned component.
                # A partially populated panel must remain pending, not performed.
                found_names = {str(t.get("test") or "").strip() for t in components}
                components.extend({"test": name, "result1": None, "result2": None,
                                   "result_date": None} for name in panel["tests"]
                                  if name not in found_names)
                entities.append((panel["name"], "panel", components))
            for name, kind, components in entities:
                if not components:
                    continue
                dates = [str(t.get("result_date") or "")[:10] for t in components]
                complete = all(dates) and all(_statistics_bucket(t.get("result1"), t.get("result2")) not in {"pending", "not_done"} for t in components)
                finished = max(dates) if complete else None
                if received:
                    test_row = tests.setdefault((key, kind, name), {"dataset": key, "dataset_name": names[key],
                        "item_type": kind, "test": name, "assigned": 0, "performed_in_period": 0,
                        "positive": 0, "negative": 0,
                        "indeterminate": 0, "other": 0, "not_done": 0, "pending": 0})
                    test_row["assigned"] += 1
                    bucket = (_panel_statistics_bucket(components) if kind == "panel" else
                              _statistics_bucket(components[0].get("result1"), components[0].get("result2")))
                    test_row[bucket if bucket in test_row else "pending"] += 1
                if not finished or not start <= finished < end:
                    continue
                if kind == "panel":
                    row["panels_completed"] += 1
                    detail = tests.setdefault((key, "panel", name), {
                        "dataset": key, "dataset_name": names[key], "item_type": "panel",
                        "test": name, "assigned": 0, "performed_in_period": 0,
                        "positive": 0, "negative": 0, "indeterminate": 0,
                        "other": 0, "not_done": 0, "pending": 0,
                    })
                    detail["performed_in_period"] += 1
                tat = _tat_days(received_date, finished)
                if tat is None or tat < 0:
                    continue
                limit = limits.get((key, kind, name))
                if limit is None:
                    row["tat_without_threshold"] += 1
                    continue
                row["tat_assessed"] += 1
                row["tat_days_sum"] += tat
                if tat <= float(limit):
                    row["tat_within"] += 1
                else:
                    row["tat_exceeded"] += 1
    for row in rows.values():
        n = row["tat_assessed"]
        row["average_tat_days"] = round(row["tat_days_sum"] / n, 2) if n else None
        row["tat_compliance_percent"] = round(100 * row["tat_within"] / n, 1) if n else None
    totals = fresh("all")
    totals["name"] = "Total (selected datasets)"
    for row in rows.values():
        for field in ("received", "completed", "not_done", "tests_performed", "panels_completed",
                      "pending", "rejected", "tat_assessed", "tat_within",
                      "tat_exceeded", "tat_days_sum", "tat_without_threshold"):
            totals[field] += row[field]
    n = totals["tat_assessed"]
    totals["average_tat_days"] = round(totals["tat_days_sum"] / n, 2) if n else None
    totals["tat_compliance_percent"] = round(100 * totals["tat_within"] / n, 1) if n else None
    return {"month": month, "date_from": date_from, "date_to": date_to,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "datasets": sorted(keys), "rows": list(rows.values()), "totals": totals,
            "testing": sorted(tests.values(), key=lambda r: (r["dataset_name"], r["item_type"], r["test"]))}


class SMORemarksPayload(BaseModel):
    remarks: Dict[str, str] = Field(default_factory=dict)


async def _get_smo_monthly_report(month: Optional[str] = None,
                                  date_from: Optional[str] = None,
                                  date_to: Optional[str] = None):
    first, last = _statistics_date_range(month, date_from, date_to)
    # Validate the inclusive range before deriving the exclusive MongoDB bound.
    from datetime import date as calendar_date
    try:
        first_day, last_day = calendar_date.fromisoformat(first), calendar_date.fromisoformat(last)
    except (ValueError, TypeError) as error:
        raise HTTPException(status_code=422, detail="Invalid From or To date") from error
    if first_day > last_day:
        raise HTTPException(status_code=422, detail="From date exceeds To date")
    start, end = first_day.isoformat(), (last_day + timedelta(days=1)).isoformat()
    # The query includes historical registrations completed within this month.
    # Explicit projection avoids loading unrelated personal data for report math.
    query = {"$or": [
        {"samples.tests.result_date": {"$gte": start, "$lt": end}},
        {"tests.result_date": {"$gte": start, "$lt": end}},
    ]}
    projection = {"_id": 0, "id": 1, "date": 1, "district": 1,
                  "requesting_institution": 1, "dataset": 1,
                  "samples": 1, "tests": 1, "sample_type": 1, "lab_number": 1}
    records = []
    async for record in db.records.find(query, projection):
        records.append(record)
    # Read Test Master, dataset test lists, mapping-specific assays, and panel
    # names, including assays with no tests completed in the selected month.
    catalogue = {"routine": set(), "special_serology": set()}
    async for dataset in db.datasets.find(
        {"key": {"$in": ["routine", "special_serology"]}},
        {"_id": 0, "key": 1, "tests": 1, "sample_mappings": 1}
    ):
        names = catalogue[dataset["key"]]
        names.update(str(t).strip() for t in dataset.get("tests") or [] if str(t).strip())
        for mapping in dataset.get("sample_mappings") or []:
            names.update(str(t).strip() for t in mapping.get("tests") or [] if str(t).strip())
    async for option in db.options.find(
        {"type": "test", "dataset": {"$in": ["routine", "special_serology"]}},
        {"_id": 0, "dataset": 1, "value": 1}
    ):
        value = str(option.get("value") or "").strip()
        if value:
            catalogue[option["dataset"]].add(value)
    async for panel in db.panels.find(
        {"dataset": {"$in": ["routine", "special_serology"]}, "active": {"$ne": False}},
        {"_id": 0, "dataset": 1, "name": 1}
    ):
        name = str(panel.get("name") or "").strip()
        if name:
            catalogue[panel["dataset"]].add(name)
    # Historical registrations may retain assays deleted from the current
    # Test Master. Include these too, even if no result was finished this month.
    historical = db.records.aggregate([
        {"$unwind": "$samples"},
        {"$match": {"samples.dataset": {"$in": ["routine", "special_serology"]}}},
        {"$unwind": "$samples.tests"},
        {"$group": {"_id": {"dataset": "$samples.dataset",
                             "test": "$samples.tests.test"}}},
    ])
    async for entry in historical:
        key = entry.get("_id") or {}
        dataset = key.get("dataset")
        name = str(key.get("test") or "").strip()
        if dataset in catalogue and name:
            catalogue[dataset].add(name)
    report = aggregate_smo(month or start[:7], records, {
        dataset: sorted(names) for dataset, names in catalogue.items()
    }, date_from=first, date_to=last)
    report["total_registered_records"] = await db.records.count_documents({"date": {"$gte": start, "$lt": end}})
    report["date_from"] = first
    report["date_to"] = last
    return report


@api_router.get("/reports/smo-monthly")
async def smo_monthly_report(month: Optional[str] = None,
                             date_from: Optional[str] = None,
                             date_to: Optional[str] = None,
                             user=Depends(get_current_user)):
    return await _get_smo_monthly_report(month, date_from, date_to)


@api_router.post("/reports/smo-monthly/export")
async def smo_monthly_report_export(
    format: str,
    payload: SMORemarksPayload,
    month: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    user=Depends(get_current_user),
):
    if format not in {"pptx", "xlsx"}:
        raise HTTPException(status_code=422, detail="Use pptx or xlsx format")
    data = await _get_smo_monthly_report(month, date_from, date_to)
    if len(payload.remarks) > 2000:
        raise HTTPException(status_code=422, detail="Too many report remarks")
    for section in data["sections"]:
        for row in section["rows"]:
            key = section["id"] + "::" + row["name"]
            if key in payload.remarks:
                value = payload.remarks[key]
                if not isinstance(value, str) or len(value) > 1000:
                    raise HTTPException(status_code=422, detail="Remarks must be text of 1000 characters or fewer")
                row["remarks"] = value.strip()
    content = build_smo_pptx(data) if format == "pptx" else build_smo_xlsx(data)
    media_type = ("application/vnd.openxmlformats-officedocument.presentationml.presentation"
                  if format == "pptx" else
                  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    return StreamingResponse(
        content, media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename=MDS_SMO_Statistics_{data['date_from']}_{data['date_to']}.{format}"},
    )


def _statistics_date_range(month: Optional[str], date_from: Optional[str], date_to: Optional[str]):
    if date_from and date_to:
        return date_from, date_to
    if month and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        first = datetime.strptime(month, "%Y-%m").date()
        next_month = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
        return first.isoformat(), (next_month - timedelta(days=1)).isoformat()
    raise HTTPException(status_code=422, detail="Select From and To dates")


@api_router.get("/reports/monthly-summary")
async def monthly_summary(month: Optional[str] = None, datasets: Optional[str] = None,
                          date_from: Optional[str] = None, date_to: Optional[str] = None,
                          user=Depends(get_current_user)):
    first, last = _statistics_date_range(month, date_from, date_to)
    return await _monthly_summary_data(first, last, [v for v in (datasets or "").split(",") if v])


@api_router.get("/reports/monthly-summary/export")
async def monthly_summary_export(month: Optional[str] = None, datasets: Optional[str] = None,
                                 date_from: Optional[str] = None, date_to: Optional[str] = None,
                                 user=Depends(get_current_user)):
    first, last = _statistics_date_range(month, date_from, date_to)
    data = await _monthly_summary_data(first, last, [v for v in (datasets or "").split(",") if v])
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    book = openpyxl.Workbook()
    book.remove(book.active)
    sheets = [("Dataset Summary", data["rows"] + [data["totals"]],
               [("Dataset", "name"), ("Received", "received"),
                ("Tests performed (assays)", "tests_performed"),
                ("Completed panels (separate)", "panels_completed"),
                ("Samples with completed result", "completed"),
                ("Completed — Not Tested", "not_done"), ("Pending*", "pending"), ("Rejected", "rejected"),
                ("TAT assessed", "tat_assessed"), ("Within TAT", "tat_within"),
                ("Exceeded TAT", "tat_exceeded"), ("Average TAT (days)", "average_tat_days"),
                ("TAT compliance (%)", "tat_compliance_percent"),
                ("Without threshold", "tat_without_threshold")]),
              ("Testing Summary", data["testing"],
               [("Dataset", "dataset_name"), ("Type", "item_type"), ("Test / Panel", "test"),
                ("Assigned to received samples", "assigned"),
                ("Performed in period", "performed_in_period"), ("Positive", "positive"),
                ("Negative", "negative"), ("Indeterminate", "indeterminate"),
                ("Other", "other"), ("Not Tested", "not_done"), ("Pending", "pending")])]
    for title, entries, columns in sheets:
        ws = book.create_sheet(title)
        ws.append(["MDS LIMS — Statistics", "Period: " + first + " to " + last])
        ws.append(["Datasets: " + ", ".join(data["datasets"])])
        ws.append([heading for heading, _ in columns])
        for item in entries:
            ws.append([item.get(field) for _, field in columns])
        ws.freeze_panes = "A4"
        ws.auto_filter.ref = f"A3:{get_column_letter(len(columns))}{max(3, ws.max_row)}"
        for cell in ws[3]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1E3A8A")
            cell.alignment = Alignment(wrap_text=True)
        for col, (heading, _) in enumerate(columns, 1):
            ws.column_dimensions[get_column_letter(col)].width = min(40, max(16, len(heading) + 3))
        ws.row_dimensions[3].height = 34
    notes = book.create_sheet("Definitions")
    for line in ["Statistics report definitions", "Selected period: " + first + " to " + last,
                 "Tests performed: each individual assay result completed in this period, including panel components once each.",
                 "Completed panels are shown separately and NOT added to the assays-performed total.",
                 "Received: sample receipt date in selected period.",
                 "Completed: samples with at least one performed test result dated in selected month (not necessarily all tests completed).",
                 "Completed — Not Tested: samples with a Not Tested result dated in selected month; excluded from performed counts and TAT.",
                 "Pending: samples received in month with no result recorded at report generation.",
                 "Undated Not Tested results cannot be assigned to a completion month.",
                 "Testing summary: test/panel results for samples received in selected month.",
                 "TAT: completed test/panel results in month with a configured threshold; measured in calendar days.",
                 "Average TAT is weighted across assessed test/panel results; pending and missing thresholds excluded.",
                 "Reports reflect current record state; not a locked month-end snapshot."]:
        notes.append([line])
    notes.column_dimensions["A"].width = 110
    output = io.BytesIO()
    book.save(output)
    output.seek(0)
    return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="MDS_LIMS_Statistics_{first}_{last}.xlsx"'})

@api_router.get("/reports/test-statistics")
async def test_statistics_report(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    dataset: Optional[str] = None,
    district: Optional[str] = None,
    user=Depends(get_current_user),
):
    query: Dict[str, Any] = {}
    clauses = []

    if date_from or date_to:
        query["date"] = {}
        if date_from:
            query["date"]["$gte"] = date_from
        if date_to:
            query["date"]["$lte"] = date_to

    if dataset:
        dataset_key = normalize_key(dataset)
        clauses.append(
            {
                "$or": [
                    {"dataset": dataset_key},
                    {"samples.dataset": dataset_key},
                ]
            }
        )

    if district:
        query["district"] = {"$regex": re.escape(district), "$options": "i"}

    if clauses:
        query["$and"] = clauses

    raw_records = await db.records.find(
        query,
        {"_id": 0},
    ).to_list(100000)

    stats: Dict[str, Dict[str, Any]] = {}

    for raw in raw_records:
        record = _serialize_record(raw)

        for sample in record.get("samples") or []:
            if (
                dataset
                and normalize_key(sample.get("dataset") or "")
                != normalize_key(dataset)
            ):
                continue

            tests = sample.get("tests") or []
            panels = _sample_panel_test_names(sample)

            # Count each assigned panel exactly once for this sample.
            for panel in panels.values():
                panel_name = panel["name"]
                panel_test_names = panel["tests"]

                component_tests = [
                    item
                    for item in tests
                    if (
                        str(item.get("test") or "").strip()
                        in panel_test_names
                    )
                    or any(
                        source.get("type") == "panel"
                        and (
                            str(source.get("name") or "").strip()
                            == panel_name
                        )
                        for source in (item.get("sources") or [])
                    )
                ]

                # Treat every missing assigned component as pending.  Do not
                # count a partially saved panel as performed.
                present = {str(item.get("test") or "").strip() for item in component_tests}
                component_tests.extend(
                    {"test": name, "result1": None, "result2": None}
                    for name in panel_test_names if name not in present
                )
                _add_statistics_row(
                    stats,
                    panel_name,
                    "panel",
                    _panel_statistics_bucket(component_tests),
                )

            # Individual test statistics are separate. A test that exists only
            # because it belongs to a panel does NOT increment its individual
            # test statistic.
            panel_component_names = {
                test_name
                for panel in panels.values()
                for test_name in panel["tests"]
            }

            for item in tests:
                name = str(item.get("test") or "").strip()
                if not name:
                    continue

                sources = item.get("sources") or []
                has_panel_source = any(
                    source.get("type") == "panel"
                    for source in sources
                )
                has_non_panel_source = any(
                    source.get("type") != "panel"
                    for source in sources
                )

                panel_only = (
                    has_panel_source
                    and not has_non_panel_source
                ) or (
                    not sources
                    and name in panel_component_names
                )

                if panel_only:
                    continue

                _add_statistics_row(
                    stats,
                    name,
                    "test",
                    _statistics_bucket(item.get("result1"), item.get("result2")),
                )

    rows = []
    for row in stats.values():
        completed = (
            row["positive"]
            + row["negative"]
            + row["indeterminate"]
            + row["other"]
        )
        row["positivity_rate"] = (
            round(row["positive"] / completed * 100, 2)
            if completed
            else 0
        )
        rows.append(row)

    rows.sort(
        key=lambda item: (
            0 if item["item_type"] == "panel" else 1,
            item["test"].lower(),
        )
    )

    return {
        "items": rows,
        "total_entities": sum(item["total"] for item in rows),
    }


@api_router.get("/reports/test-statistics/export")
async def export_test_statistics(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    dataset: Optional[str] = None,
    district: Optional[str] = None,
    user=Depends(get_current_user),
):
    result = await test_statistics_report(
        date_from=date_from,
        date_to=date_to,
        dataset=dataset,
        district=district,
        user=user,
    )

    rows = []
    for item in result.get("items") or []:
        rows.append(
            {
                "Type": (
                    "Panel"
                    if item.get("item_type") == "panel"
                    else "Individual Test"
                ),
                "Test / Panel": item.get("test", ""),
                "Total": item.get("total", 0),
                "Positive": item.get("positive", 0),
                "Negative": item.get("negative", 0),
                "Indeterminate": item.get("indeterminate", 0),
                "Pending": item.get("pending", 0),
                "Positivity Rate (%)": item.get(
                    "positivity_rate",
                    0,
                ),
            }
        )

    dataframe = pd.DataFrame(rows)
    if dataframe.empty:
        dataframe = pd.DataFrame(
            columns=[
                "Type",
                "Test / Panel",
                "Total",
                "Positive",
                "Negative",
                "Indeterminate",
                "Pending",
                "Positivity Rate (%)",
            ]
        )

    buffer = io.BytesIO()
    with pd.ExcelWriter(
        buffer,
        engine="openpyxl",
    ) as writer:
        dataframe.to_excel(
            writer,
            index=False,
            sheet_name="Test Statistics",
        )

    buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": (
                "attachment; "
                f"filename=MDS_LIMS_Test_Statistics_"
                f"{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
            )
        },
    )


# ---------- Stats ----------
@api_router.get("/stats")
async def stats(user=Depends(get_current_user)):
    total = await db.records.count_documents({})
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    today_count = await db.records.count_documents({"date": today})
    pending = await db.records.count_documents({
        "$or": [
            {"samples": {"$size": 0}},
            {"samples": {"$exists": False}},
            {"samples.tests.result1": {"$in": [None, ""]}},
            {"tests.result1": {"$in": [None, ""]}},
        ]
    })
    districts = len(await db.records.distinct("district"))
    tests_agg = await db.records.aggregate([
        {"$project": {"all_tests": {"$cond": [{"$gt": [{"$size": {"$ifNull": ["$samples", []]}}, 0]}, {"$reduce": {"input": "$samples", "initialValue": [], "in": {"$concatArrays": ["$$value", {"$ifNull": ["$$this.tests", []]}]}}}, {"$ifNull": ["$tests", []]}]}}},
        {"$unwind": {"path": "$all_tests", "preserveNullAndEmptyArrays": True}},
        {"$group": {"_id": "$all_tests.test", "count": {"$sum": 1}}},
        {"$match": {"_id": {"$ne": None}}},
        {"$sort": {"count": -1}},
        {"$limit": 5},
    ]).to_list(5)
    dataset_agg = await db.records.aggregate([
        {"$group": {"_id": "$dataset", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
    ]).to_list(50)
    return {
        "total": total,
        "today": today_count,
        "pending": pending,
        "districts": districts,
        "top_tests": [{"test": t["_id"], "count": t["count"]} for t in tests_agg],
        "datasets": [{"dataset": d["_id"], "count": d["count"]} for d in dataset_agg],
    }


# ---------- Test data reset ----------
@api_router.delete("/admin/operational-data")
async def clear_operational_data(
    confirm: str,
    user=Depends(require_master_access),
):
    """
    Clear transactional/test laboratory data while preserving all Master Data
    and system configuration.

    Safety sequence:
    1. Require the shared Master Data administrator unlock.
    2. Require the exact destructive-action confirmation.
    3. Create a fresh Google Drive pre-clear backup.
    4. Delete laboratory records.
    5. Reset every operational sequence/counter so real-data numbering starts
       again from 1.
    """
    if confirm != "DELETE TEST DATA":
        raise HTTPException(
            status_code=400,
            detail='Confirmation must be exactly: DELETE TEST DATA',
        )

    # Do not clear anything unless a recoverable safety backup succeeds.
    # Retention cleanup is skipped so this backup cannot remove an older
    # recovery point during the destructive operation itself.
    try:
        safety_backup = await perform_backup(
            db,
            "pre_clear_test_data",
            apply_cleanup=False,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=(
                "Test data was NOT deleted because the mandatory "
                f"pre-clear backup failed: {exc}"
            ),
        ) from exc

    records_deleted = (
        await db.records.delete_many({})
    ).deleted_count

    # The counters collection contains generated operational sequences such as:
    # patient_YYYY, mr_patient_YYYY and rabies_patient_YYYY.
    counters_deleted = (
        await db.counters.delete_many({})
    ).deleted_count

    # Normal lab numbers and Pertussis patient numbering consume the Dataset
    # Master's next_number. Reset only that operational sequence field while
    # preserving dataset names, prefixes, tests, mappings and configuration.
    dataset_reset = await db.datasets.update_many(
        {},
        {"$set": {"next_number": 1}},
    )

    # Record the destructive administrative action in backup_logs, which is
    # deliberately preserved.
    await db.backup_logs.insert_one(
        {
            "id": str(uuid.uuid4()),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "status": "test_data_cleared",
            "trigger": "admin_clear_test_data",
            "records_deleted": records_deleted,
            "counters_deleted": counters_deleted,
            "datasets_reset": dataset_reset.modified_count,
            "safety_backup": safety_backup.get("filename"),
            "safety_excel_backup": safety_backup.get(
                "excel_filename"
            ),
        }
    )

    return {
        "ok": True,
        "records_deleted": records_deleted,
        "counters_deleted": counters_deleted,
        "datasets_reset": dataset_reset.modified_count,
        "safety_backup": safety_backup.get("filename"),
        "safety_excel_backup": safety_backup.get(
            "excel_filename"
        ),
        "numbering_restarts_from": 1,
        "preserved": [
            "datasets and dataset prefixes",
            "tests and sample types",
            "sample-test mappings",
            "panels",
            "institutions",
            "TAT thresholds",
            "users",
            "backup settings and Google Drive connection",
            "backup history/logs",
            "Master Data configuration",
        ],
    }


# ---------- Root health ----------
@api_router.get("/")
async def root():
    return {"service": "SPHCL Molecular Diagnosis - Lab Data Management"}

app.include_router(api_router)
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
