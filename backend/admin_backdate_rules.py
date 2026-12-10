"""Administrator-only backdated registration validation. Lab numbering remains server-owned."""
from datetime import date
from typing import Optional

class AdminBackdateError(ValueError):
    pass

def validate_admin_backdate_override(registration_date: str, enabled: bool, reason: Optional[str], current_date: str) -> Optional[str]:
    if not enabled:
        if str(reason or "").strip():
            raise AdminBackdateError("An administrator reason requires selecting the backdated registration override")
        return None
    try:
        registration = date.fromisoformat(str(registration_date or ""))
        today = date.fromisoformat(str(current_date or ""))
    except (ValueError, TypeError) as error:
        raise AdminBackdateError("Registration date is invalid") from error
    if registration >= today:
        raise AdminBackdateError("Administrator backdated registration requires a date earlier than today")
    cleaned = str(reason or "").strip()
    if not 10 <= len(cleaned) <= 1000:
        raise AdminBackdateError("Enter a reason between 10 and 1000 characters for the administrator override")
    return cleaned


def preserves_registration_identity(
    existing, proposed_date: str, proposed_samples: list, proposed_dataset=None
) -> bool:
    """Do not revalidate lab-number order for edits unrelated to registration.

    Recheck whenever the date, record dataset, sample count, sample IDs,
    sample datasets, sample types, or allocated lab numbers change.
    Results, interpretations, test remarks, and result dates may change.
    """
    if str(proposed_date or "") != str(existing.get("date") or ""):
        return False
    if proposed_dataset is not None:
        old_dataset = str(existing.get("dataset") or "").strip().casefold()
        new_dataset = str(proposed_dataset or "").strip().casefold()
        if old_dataset != new_dataset:
            return False

    previous = existing.get("samples") or []
    if not previous or len(previous) != len(proposed_samples or []):
        return False
    old_by_id = {str(sample.get("id") or ""): sample for sample in previous}
    if "" in old_by_id or len(old_by_id) != len(previous):
        return False

    seen = set()
    for sample in proposed_samples:
        sid = str(sample.get("id") or "")
        prior = old_by_id.get(sid)
        if not sid or sid in seen or prior is None:
            return False
        seen.add(sid)
        for field in ("dataset", "lab_number", "sample_type"):
            if str(prior.get(field) or "").strip().casefold() != str(
                sample.get(field) or ""
            ).strip().casefold():
                return False
    return True

def preserves_authorized_backdated_registration(existing, proposed_date: str, proposed_samples: list) -> bool:
    """Allow result entry only when the originally approved registration stays intact.

    No new specimens, altered lab numbers, changed datasets, or changed registration
    dates are exempted from chronological sequence validation.
    """
    audit = existing.get("admin_backdate_registration")
    if not isinstance(audit, dict) or audit.get("override_type") != "chronological_lab_sequence":
        return False
    if str(proposed_date or "") != str(existing.get("date") or ""):
        return False
    if str(audit.get("record_date") or "") != str(existing.get("date") or ""):
        return False
    previous = existing.get("samples") or []
    if not previous or len(previous) != len(proposed_samples or []):
        return False
    previous_by_id = {str(s.get("id") or ""): s for s in previous}
    if "" in previous_by_id or len(previous_by_id) != len(previous):
        return False
    seen = set()
    for sample in proposed_samples:
        sid = str(sample.get("id") or "")
        old = previous_by_id.get(sid)
        if not sid or sid in seen or old is None:
            return False
        seen.add(sid)
        for field in ("dataset", "lab_number", "sample_type"):
            if str(old.get(field) or "").strip().casefold() != str(sample.get(field) or "").strip().casefold():
                return False
    numbers = sorted(str(s.get("lab_number") or "") for s in previous)
    authorized_numbers = sorted(str(n or "") for n in audit.get("allocated_lab_numbers") or [])
    return bool(authorized_numbers) and numbers == authorized_numbers
