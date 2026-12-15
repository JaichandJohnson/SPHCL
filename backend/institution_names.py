"""Canonical institution names for LIMS entry, exports, and SMO reports.

Only explicitly identified aliases are merged. Distinct hospitals remain distinct.
Keep this mapping conservative: ambiguous names must be reviewed before adding.
"""
import re
from difflib import SequenceMatcher

INSTITUTION_ALIASES = {
    "District Hospital Peroorkada": (
        "District Hospital Peroorkada",
        "District Hospital Peroorkkada",
        "DMH Peroorkada",
        "DMH Peroorkkada",
    ),
    "SAT Hospital": (
        "SAT Hospital",
        "SAT",
        "S.A.T. Hospital",
        "Sree Avittom Thirunal Hospital",
    ),
    "Women and Children Hospital, Thycaud": (
        "Women and Children Hospital, Thycaud",
        "Women & Children Hospital, Thycaud",
        "Women & Children's Hospital, Thycaud",
        "W&C Thycaud",
        "W & C Thycaud",
        "W&C Hospital Thycaud",
        "Women and Children Hospital Thycaud",
        "Women & Children Hospital Thycaud",
    ),
}


def institution_key(value):
    """Comparison key: case, punctuation and excess spaces do not matter."""
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def _build_index():
    result = {}
    for canonical, aliases in INSTITUTION_ALIASES.items():
        for alias in (canonical, *aliases):
            key = institution_key(alias)
            prior = result.get(key)
            if prior is not None and prior != canonical:
                raise ValueError(
                    f"Ambiguous institution alias {alias!r}: {prior!r} vs {canonical!r}"
                )
            result[key] = canonical
    return result


_ALIAS_INDEX = _build_index()
CANONICAL_NAMES = tuple(INSTITUTION_ALIASES)


def canonical_institution(value):
    """Return a known canonical name, otherwise preserve the entered name.

    This is intentionally an exact alias lookup, not fuzzy matching.
    """
    name = re.sub(r"\s+", " ", str(value or "")).strip()
    if not name:
        return ""
    return _ALIAS_INDEX.get(institution_key(name), name)


def is_known_institution(value):
    return institution_key(value) in _ALIAS_INDEX


def matching_canonical_institutions(query):
    """Suggest canonical names when user types either a name or its alias."""
    needle = institution_key(query)
    if not needle:
        return list(CANONICAL_NAMES)
    return [
        canonical for canonical, aliases in INSTITUTION_ALIASES.items()
        if any(needle in institution_key(alias) for alias in (canonical, *aliases))
    ]


_GENERIC_WORDS = frozenset({
    "hospital", "district", "general", "government", "govt", "medical",
    "center", "centre", "health", "primary", "community", "clinic",
    "college", "institution", "institute", "the", "and", "of", "at", "chc",
    "phc", "gh", "dh", "private",
})


def possible_duplicate_institutions(name, options, limit=3):
    """Conservative spelling/alias suggestions; never performs automatic merging.

    Shared words such as 'District Hospital' or 'CHC' are insufficient:
    distinct localities, e.g. Kannur and Peroorkada, must not be suggested
    as duplicates without a matching distinctive word.
    """
    key = institution_key(name)
    if not key:
        return []
    canonical = canonical_institution(name)
    matches = []
    for other in options:
        other_key = institution_key(other)
        if not other_key or str(other) == str(name):
            continue
        if key == other_key:
            score = 1.0
        elif (is_known_institution(name) and is_known_institution(other)
              and canonical == canonical_institution(other)):
            score = 1.0
        else:
            similarity = SequenceMatcher(None, key, other_key).ratio()
            # Require an exceptionally close overall spelling and a very
            # close distinctive word, not merely shared hospital-type words.
            a = [token for token in key.split() if token not in _GENERIC_WORDS]
            b = [token for token in other_key.split() if token not in _GENERIC_WORDS]
            if similarity < 0.89 or not a or not b:
                continue
            distinctive = max(
                SequenceMatcher(None, left, right).ratio()
                for left in a for right in b
            )
            if distinctive < 0.86:
                continue
            score = round(similarity, 2)
        matches.append({"value": str(other), "similarity": score})
    matches.sort(key=lambda entry: (-entry["similarity"], entry["value"].casefold()))
    return matches[:limit]
