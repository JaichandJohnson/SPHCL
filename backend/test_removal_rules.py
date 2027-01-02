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


def plan_registered_test_removal(record, sample_id, test_id, confirm_lab_number, confirm_test_name):
    """Return (removed_test, updated_samples, sample) without mutating record."""
    if record.get("report_reference_issued_at") or "report_reference_snapshot" in record:
        raise TestRemovalError(
            "A report was already issued. Use the formal report correction workflow before test removal."
        )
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
    if len(tests) <= 1:
        raise TestRemovalError("Cannot remove the only test on a registered sample")
    if not _pending_only(test):
        raise TestRemovalError(
            "Test still has a recorded result, result date, or remarks. Clear these through the authorized administrator result correction, save, and reload before removal."
        )
    if any(str(source.get("type") or "").lower() == "panel"
           for source in (test.get("sources") or [])
           if isinstance(source, dict)):
        raise TestRemovalError(
            "This test belongs to an assigned panel. Review the panel assignment before removing a component."
        )
    if target.get("assigned_panels"):
        # Conservative: a panel member can be hidden behind older source formats.
        raise TestRemovalError(
            "This sample has assigned panels. Review its panel memberships before removing an individual test."
        )
    snapshot = deepcopy(test)
    target["tests"] = [t for t in tests if str(t.get("id")) != str(test_id)]
    return snapshot, samples, target
