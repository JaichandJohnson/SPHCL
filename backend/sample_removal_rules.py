"""Pure safeguards for exceptional, administrator-authorized sample removal."""


class SampleRemovalError(ValueError):
    def __init__(self, message, status_code=409):
        super().__init__(message)
        self.status_code = status_code


def plan_registered_sample_removal(record, sample_id, confirm_lab_number):
    """Return (removed_sample, remaining_samples) without modifying record.

    A numbered specimen may be removed only when it has no laboratory result,
    result date, or remarks and at least one other specimen remains.
    """
    samples = record.get("samples") or []
    if len(samples) <= 1:
        raise SampleRemovalError("The only remaining sample cannot be removed")
    matches = [s for s in samples if s.get("id") and str(s["id"]) == str(sample_id)]
    if len(matches) != 1:
        raise SampleRemovalError("Registered sample not found or its identity is ambiguous", 404)
    selected = matches[0]
    lab_number = str(selected.get("lab_number") or "").strip()
    if not lab_number or str(confirm_lab_number or "").strip() != lab_number:
        raise SampleRemovalError("Confirm the exact laboratory number before removal", 400)

    for test in selected.get("tests") or []:
        if any(str(test.get(field) or "").strip() for field in
               ("result1", "result2", "result_date", "result_1", "result_2")):
            raise SampleRemovalError("This sample has recorded test results or result dates and cannot be removed")
        if str(test.get("remarks") or "").strip():
            raise SampleRemovalError("This sample has test remarks and cannot be removed")
    if str(selected.get("remarks") or "").strip():
        raise SampleRemovalError("This sample has sample remarks and cannot be removed")
    if any(str(e.get("sample_id")) == str(sample_id) for e in
           (record.get("diphtheria_ast") or []) if isinstance(e, dict)):
        raise SampleRemovalError("This sample has linked AST data and cannot be removed")

    remaining = [sample for sample in samples if sample is not selected]
    return selected, remaining
