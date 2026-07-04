from decimal import Decimal

from auditor.numwords import words_to_number


def test_typical_note_phrasings():
    assert words_to_number("One Hundred Fifty-Five Thousand and 00/100 Dollars") == Decimal("155000")
    assert words_to_number(
        "ONE HUNDRED TWENTY-FOUR THOUSAND NINE HUNDRED FIFTY AND NO/100 DOLLARS"
    ) == Decimal("124950")
    assert words_to_number("Two Hundred Seven Thousand Five Hundred and 50/100 Dollars") == Decimal("207500.50")
    assert words_to_number("Ninety-Nine Thousand Nine Hundred Ninety-Nine and 99/100 Dollars") == Decimal("99999.99")


def test_cents_in_words():
    assert words_to_number("One Thousand Dollars and Fifty Cents") == Decimal("1000.50")


def test_refuses_to_guess():
    assert words_to_number("see attached exhibit") is None
    assert words_to_number("") is None
    assert words_to_number(None) is None
