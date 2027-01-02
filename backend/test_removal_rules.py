"""Guarded, read-only planning for a single administrator test removal.

The caller performs the authenticated, audited database update. This module
never accesses the database or alters a patient record in place.
"""
from copy import deepcopy


class TestRemovalError(ValueError):
    def __init__(self, message, status_code=409):
        super().__init__(message)
        self.status_code = status_code


def _pending_only(test):
    for field in ("result1", "result2"):
        value = str(test.get(field) or "").strip().casefold()
        if value not in ("", "pending"):
            return False
    return not str(test.get("result_date") or "").strip() and not str(
        test.get("remarks") or ""
    ).strip()


def review_registered_test_removal(record, sample_id, test_id):
    """Read-only eligibility preview with all blocking reasons; no patient changes."""
    report_issued = bool(record.get("report_reference_issued_at")) or (
        "report_reference_snapshot" in record
    )
    sample = next((s for s in record.get("samples") or []
                   if str(s.get("id")) == str(sample_id)), None)
    if sample is None:
        raise TestRemovalError("Registered sample not found", 404)
    test = next((t for t in sample.get("tests") or []
                 if str(t.get("id")) == str(test_id)), None)
    if test is None:
        raise TestRemovalError("Selected test was not found", 404)

    reasons = []
    # A report snapshot requires a separately acknowledged, auditable revision;
    # it is not by itself evidence of an active test result.
    if len(sample.get("tests") or []) <= 1:
        reasons.append("This is the only test on the registered sample.")
    for field, label in (("result1", "Primary result"), ("result2", "Additional result")):
        value = str(test.get(field) or "").strip()
        if value and value.casefold() != "pending":
            reasons.append(f"{label} is still recorded.")
    if str(test.get("result_date") or "").strip():
        reasons.append("Result date is still saved.")
    if str(test.get("remarks") or "").strip():
        reasons.append("Test remarks are still saved.")

    if any(str(source.get("type") or "").casefold() == "panel"
           for source in test.get("sources") or [] if isinstance(source, dict)):
        reasons.append("The test has a direct panel source.")
    name = str(test.get("test") or "").strip().casefold()
    for panel in sample.get("assigned_panels") or []:
        if not isinstance(panel, dict) or not panel.get("tests"):
            reasons.append("A panel assignment has missing component information.")
            continue
        if name in {str(t or "").strip().casefold() for t in panel["tests"]}:
            reasons.append("The test belongs to assigned panel "
                           + str(panel.get("panel_name") or "(unnamed)") + ".")
    return {
        "eligible": not reasons,
        "requires_report_revision_ack": report_issued,
        "report_revision_warning": (
            "An individual report reference snapshot already exists. "
            "The original report must be treated as superseded; "
            "review and reissue a corrected report if it was distributed."
            if report_issued else None
        ),
        "reasons": list(dict.fromkeys(reasons)),
        "pending": _pending_only(test),
        "stored_result_status": "Pending" if any(
            str(test.get(key) or "").strip().casefold() == "pending"
            for key in ("result1", "result2")
        ) else "Blank",
        "lab_number": sample.get("lab_number"),
        "test_name": test.get("test"),
    }


def plan_registered_test_removal(record, sample_id, test_id, confirm_lab_number, confirm_test_name, acknowledge_report_revision=False):
    """Return (removed_test, updated_samples, sample) without mutating record."""
    samples = deepcopy(record.get("samples") or [])
    target = next((s for s in samples if str(s.get("id")) == str(sample_id)), None)
    if target is None:
        raise TestRemovalError("Registered sample not found", 404)
    if str(target.get("lab_number") or "").strip() != str(confirm_lab_number or "").strip():
        raise TestRemovalError("Laboratory number confirmation does not match")
    tests = target.get("tests") or []
    test = next((t for t in tests if str(t.get("id")) == str(test_id)), None)
    if test is None:
        raise TestRemovalError("Selected test was not found", 404)
    if str(test.get("test") or "").strip() != str(confirm_test_name or "").strip():
        raise TestRemovalError("Test-name confirmation does not match")
    review = review_registered_test_removal(record, sample_id, test_id)
    if not review["eligible"]:
        raise TestRemovalError("Test removal blocked: " + "; ".join(review["reasons"]))
    if review["requires_report_revision_ack"] and not acknowledge_report_revision:
        raise TestRemovalError(
            "A report was previously generated or snapshotted. "
            "Acknowledge the report correction/reissue obligation before removing this test."
        )
    snapshot = deepcopy(test)
    target["tests"] = [t for t in tests if str(t.get("id")) != str(test_id)]
    return snapshot, samples, target
