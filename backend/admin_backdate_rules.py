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
