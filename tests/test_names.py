from auditor.names import classify_pair


def test_ruleset_examples():
    # Smith vs Smithe — the skill's own HIGH example
    assert classify_pair("John A. Smith", "John A. Smithe") == "variation"
    # missing middle initial -> variation (HIGH)
    assert classify_pair("John A. Smith", "John Smith") == "variation"
    # completely different person -> different (CRITICAL)
    assert classify_pair("John A. Smith", "Robert T. Jones") == "different"
    # capitalization only -> LOW
    assert classify_pair("John A. Smith", "JOHN A. SMITH") == "case_only"
    # exact
    assert classify_pair("John A. Smith", "John A. Smith") == "match"


def test_entity_punctuation_is_low_not_high():
    assert classify_pair("Texas Greener Pastures LLC",
                         "Texas Greener Pastures, L.L.C.", entity=True) == "case_only"
    assert classify_pair("Texas Greener Pastures LLC",
                         "Lone Star Land Holdings LLC", entity=True) == "different"
