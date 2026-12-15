"""Read-only, conservative reconciliation of patient records and Institution Master.

Every patient registration goes into exactly one bucket: unassigned,
uniquely matched to a master institution, unregistered name, or ambiguous
name requiring manual review. Similarity suggestions NEVER assign records.
"""
from collections import defaultdict
from institution_names import canonical_institution, institution_key


def reconcile_institution_counts(raw_groups, master_docs, total_records=None):
    entries = []
    for doc in master_docs:
        label = str(doc.get("value") or "").strip()
        if not label:
            continue
        aliases = [str(a).strip() for a in (doc.get("aliases") or []) if str(a).strip()]
        keys = {institution_key(x) for x in [label, *aliases]}
        keys.discard("")
        entries.append({
            "value": label,
            "aliases": aliases,
            "status": doc.get("status") or "approved",
            "keys": keys,
            "exact_count": 0,
            "linked_count": 0,
            "variations": [],
        })

    normalized_index = defaultdict(set)
    for i, doc in enumerate(entries):
        for key in doc["keys"]:
            normalized_index[key].add(i)

    unassigned = 0
    unregistered = []
    ambiguous = []
    assigned = 0
    grouped_total = 0
    assigned_names = 0
    distinct_names = set()
    for group in raw_groups:
        count = int(group.get("count") or 0)
        grouped_total += count
        raw = group.get("_id")
        if raw is None or not str(raw).strip():
            unassigned += count
            continue

        raw = str(raw)
        distinct_names.add(raw)
        # An exact master entry wins over other similarly named entries.
        exact = [i for i, row in enumerate(entries) if row["value"] == raw]
        case_insensitive = [
            i for i, row in enumerate(entries)
            if row["value"].casefold() == raw.casefold()
        ] if not exact else []
        if len(exact) == 1:
            candidates = exact
        elif len(exact) > 1:
            candidates = exact
        elif len(case_insensitive) == 1:
            candidates = case_insensitive
        elif len(case_insensitive) > 1:
            candidates = case_insensitive
        else:
            key = institution_key(raw)
            canonical_key = institution_key(canonical_institution(raw))
            candidates = sorted(normalized_index.get(key, set()) |
                                normalized_index.get(canonical_key, set()))
        if len(candidates) == 1:
            row = entries[candidates[0]]
            row["linked_count"] += count
            assigned += count
            assigned_names += 1
            if raw == row["value"]:
                row["exact_count"] += count
            else:
                row["variations"].append({"name": raw, "count": count})
        elif len(candidates) > 1:
            ambiguous.append({
                "name": raw, "count": count,
                "master_candidates": [entries[i]["value"] for i in candidates],
            })
        else:
            unregistered.append({"name": raw, "count": count})

    totals = {
        "master_linked_records": assigned,
        "unregistered_records": sum(i["count"] for i in unregistered),
        "ambiguous_records": sum(i["count"] for i in ambiguous),
        "unassigned_records": unassigned,
    }
    source_total = grouped_total if total_records is None else int(total_records)
    classified_total = sum(totals.values())
    return {
        "total_records": source_total,
        "grouped_total": grouped_total,
        "classified_total": classified_total,
        **totals,
        "matched": source_total == grouped_total == classified_total,
        "distinct_institution_names_in_records": len(distinct_names),
        "master_institutions": len(entries),
        "unused_master_institutions": sum(row["linked_count"] == 0 for row in entries),
        "master": [{
            "value": row["value"], "status": row["status"],
            "patient_count": row["linked_count"],
            "exact_count": row["exact_count"],
            "variation_count": row["linked_count"] - row["exact_count"],
            "variations": sorted(row["variations"], key=lambda x: x["name"].casefold()),
        } for row in entries],
        "unregistered": sorted(unregistered, key=lambda x: x["name"].casefold()),
        "ambiguous": sorted(ambiguous, key=lambda x: x["name"].casefold()),
    }
