"""Pure, database-independent date and result predicates for laboratory reports.

All dates are ISO YYYY-MM-DD, and period_end_exclusive is not included.
"""
from typing import Mapping, Optional


def performed_assay_in_period(assay: Mapping, start: str, end_exclusive: str,
                              status: str) -> bool:
    """Actual completed individual assay, excluding pending and Not Tested."""
    result_day = str(assay.get("result_date") or "")[:10]
    return bool(assay.get("test") and start <= result_day < end_exclusive
                and status not in {"pending", "not_done"})


def tat_point_in_date_range(point: Mapping,
                            date_from: Optional[str] = None,
                            date_to: Optional[str] = None,
                            basis: str = "completion") -> bool:
    """Match a TAT *point*, not only the parent patient registration."""
    if basis not in {"registration", "completion"}:
        raise ValueError("TAT date basis must be registration or completion")
    if not date_from and not date_to:
        return True
    field = "result_date" if basis == "completion" else "date"
    day = str(point.get(field) or "")[:10]
    if not day:
        return False
    return (not date_from or day >= date_from) and (not date_to or day <= date_to)


def suspicious_tat_days(days: int, review_days: int = 365) -> bool:
    """Flag highly unusual date differences for human review, never discard."""
    return days < 0 or days > review_days
