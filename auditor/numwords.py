"""Parse dollar amounts written in words (Rule P2-1: words vs numerals on the Note).

Handles the phrasing typical of promissory notes, e.g.:
  "One Hundred Fifty-Five Thousand and 00/100 Dollars"
  "ONE HUNDRED TWENTY-FOUR THOUSAND NINE HUNDRED FIFTY AND NO/100 DOLLARS"
Returns None when the text cannot be parsed with confidence — the engine then
raises a manual-review flag instead of guessing.
"""

from __future__ import annotations

import re
from decimal import Decimal

_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_SCALES = {"hundred": 100, "thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}
_IGNORE = {"and", "dollars", "dollar", "only", "even", "exactly", "sum", "of",
           "the", "principal", "amount"}


def words_to_number(text: str) -> Decimal | None:
    if not text or not str(text).strip():
        return None
    s = str(text).lower()

    # Cents written as a fraction: "and 00/100", "and no/100", "& 50/100"
    cents = Decimal(0)
    frac = re.search(r"(\d{1,2}|no|xx)\s*/\s*100", s)
    if frac:
        c = frac.group(1)
        cents = Decimal(0) if c in ("no", "xx") else Decimal(c)
        s = s[: frac.start()] + " " + s[frac.end():]

    # "and fifty cents"
    cents_words = re.search(r"\band\s+([a-z\- ]+?)\s+cents?\b", s)
    if cents_words:
        c = _parse_word_run(cents_words.group(1))
        if c is None:
            return None
        cents = Decimal(c)
        s = s[: cents_words.start()] + " " + s[cents_words.end():]

    tokens = re.split(r"[\s\-,]+", s)
    tokens = [t for t in tokens if t and t not in _IGNORE]
    if not tokens:
        return None
    value = _parse_tokens(tokens)
    if value is None:
        return None
    return Decimal(value) + cents / 100


def _parse_word_run(text: str) -> int | None:
    tokens = [t for t in re.split(r"[\s\-]+", text.strip()) if t and t not in _IGNORE]
    return _parse_tokens(tokens)


def _parse_tokens(tokens: list[str]) -> int | None:
    total = 0
    current = 0
    seen_any = False
    for tok in tokens:
        if tok in _UNITS:
            current += _UNITS[tok]
            seen_any = True
        elif tok in _TENS:
            current += _TENS[tok]
            seen_any = True
        elif tok == "hundred":
            if current == 0:
                current = 1
            current *= 100
            seen_any = True
        elif tok in _SCALES and tok != "hundred":
            if current == 0:
                current = 1
            total += current * _SCALES[tok]
            current = 0
            seen_any = True
        elif re.fullmatch(r"\d+", tok):
            current += int(tok)
            seen_any = True
        else:
            return None  # unknown word — refuse to guess
    if not seen_any:
        return None
    return total + current
