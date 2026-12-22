from core.normalizer import clean_number, canonical_code_key, normalize_text, clean_optional_str


def test_clean_number_int():
    assert clean_number("1 234") == 1234
    assert clean_number("3,5") == 3.5
    assert clean_number("5 шт.") == 5
    assert clean_number(None) is None
    assert clean_number("abc") is None


def test_canonical_code_key_strips():
    assert canonical_code_key("РСМ-10.01.15.102В") == "100115102"
    assert canonical_code_key("  ") == ""


def test_normalize_text():
    assert normalize_text("  Привет   МИР  ") == "привет мир"
    assert normalize_text(None) == ""
