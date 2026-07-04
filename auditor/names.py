"""Name comparison for Rules P3-1 / P3-2.

Classification per the ruleset:
  - "different"  -> completely different person / wrong entity (CRITICAL)
  - "variation"  -> spelling variation or missing middle initial (HIGH)
  - "case_only"  -> capitalization/punctuation only (LOW)
  - "match"      -> consistent

The engine always prints both raw values side by side so a human can confirm
the classification; the heuristic never hides the underlying text.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

_ENTITY_SUFFIXES = {
    "llc": "llc", "l.l.c": "llc", "l.l.c.": "llc",
    "inc": "inc", "inc.": "inc", "incorporated": "inc",
    "lp": "lp", "l.p": "lp", "l.p.": "lp",
    "ltd": "ltd", "ltd.": "ltd", "limited": "ltd",
    "co": "co", "co.": "co", "company": "co",
    "corp": "corp", "corp.": "corp", "corporation": "corp",
}

_VARIATION_THRESHOLD = 0.75  # normalized similarity at/above this = spelling variation


def normalize(name: str, entity: bool = False) -> str:
    s = str(name or "").lower().strip()
    s = s.replace(".", "")  # "L.L.C." -> "llc", "John A." -> "john a"
    s = re.sub(r"[,;:'\"]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if entity:
        tokens = s.split(" ")
        tokens = [_ENTITY_SUFFIXES.get(t, t) for t in tokens]
        s = " ".join(tokens)
    return s


def _tokens(name: str, entity: bool = False) -> list[str]:
    return [t for t in normalize(name, entity).split(" ") if t]


def _is_initial(tok: str) -> bool:
    return len(tok) == 1 and tok.isalpha()


def classify_pair(a: str, b: str, entity: bool = False) -> str:
    """Classify two name strings per Rule P3-1/P3-2."""
    if a is None or b is None:
        return "different"
    ra, rb = str(a).strip(), str(b).strip()
    if ra == rb:
        return "match"
    na, nb = normalize(ra, entity), normalize(rb, entity)
    if na == nb:
        return "case_only"

    ta, tb = _tokens(ra, entity), _tokens(rb, entity)

    if not entity:
        # Missing middle initial / middle name: one token list is a subset of
        # the other with first and last tokens equal -> variation (HIGH).
        if ta and tb and ta[0] == tb[0] and ta[-1] == tb[-1]:
            shorter, longer = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
            extras = [t for t in longer if t not in shorter]
            if all(_is_initial(t) or len(t) > 1 for t in extras) and set(shorter) <= set(longer):
                return "variation"
        # Same first name, near-identical surname (Smith vs Smithe) -> variation.
        if ta and tb and ta[0] == tb[0]:
            if SequenceMatcher(None, ta[-1], tb[-1]).ratio() >= 0.7:
                return "variation"

    ratio = SequenceMatcher(None, na, nb).ratio()
    if ratio >= _VARIATION_THRESHOLD:
        return "variation"
    return "different"


def worst_classification(values: list[str], entity: bool = False) -> tuple[str, tuple[str, str] | None]:
    """Compare every pair; return the worst classification and the offending pair.

    Order of badness: different > variation > case_only > match.
    """
    order = {"match": 0, "case_only": 1, "variation": 2, "different": 3}
    worst = "match"
    worst_pair = None
    for i in range(len(values)):
        for j in range(i + 1, len(values)):
            c = classify_pair(values[i], values[j], entity=entity)
            if order[c] > order[worst]:
                worst = c
                worst_pair = (values[i], values[j])
    return worst, worst_pair
