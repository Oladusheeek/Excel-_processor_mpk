from __future__ import annotations

import math

import pytest

from core.normalizer import (
    canonical_code_key,
    clean_number,
    clean_optional_str,
    normalize_code_token,
    normalize_text,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("РСМ-10.01.15.102В", "100115102"),  # prefix РСМ + suffix В
        ("ГСМ 12345А", "12345"),  # prefix ГСМ (Г→?) + suffix А
        ("КЗК-98765Б", "98765"),  # prefix КЗК + suffix Б
        ("10.27.02.404ТР", "102702404"),  # suffix ТР -> TP stripped
        ("  123.456.789  ", "123456789"),  # separators only
        ("А54-43758", "A5443758"),  # homoglyph А->A, separator
        ("Р 232.10.000", "P23210000"),  # single-letter Р is not in prefix list -> kept as P
        ("", ""),
        ("   ", ""),
    ],
)
def test_canonical_code_key_rules(raw, expected):
    assert canonical_code_key(raw) == expected


@pytest.mark.parametrize("raw", ["н/д", "нет", "—", "–", "none", "null", "nan", "-"])
def test_clean_optional_str_empty_markers(raw):
    assert clean_optional_str(raw) is None


def test_clean_optional_str_none_and_nan():
    assert clean_optional_str(None) is None
    assert clean_optional_str(float("nan")) is None


def test_clean_optional_str_keeps_text_and_junk():
    assert clean_optional_str("  Вал 10.1  ") == "Вал 10.1"
    assert clean_optional_str("Вал\u00a0\ufeff10") == "Вал 10"


def test_normalize_text_lower_and_yo():
    assert normalize_text("Ёлка  ЁМОТ") == "елка емот"
    assert normalize_text("ABC", lower=False) == "ABC"


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("1 234", 1234),
        ("3,5", 3.5),
        ("5 шт.", 5),
        ("-12", -12),
        (100, 100),
        (3.0, 3),
        ("0,25", 0.25),
        (None, None),
        (True, None),
        ("abc", None),
        ("", None),
        (float("nan"), None),
        (float("inf"), None),
    ],
)
def test_clean_number_rules(raw, expected):
    result = clean_number(raw)
    if isinstance(expected, float):
        assert result == pytest.approx(expected)
    else:
        assert result == expected


def test_clean_number_rounds_float():
    assert clean_number("1.23456789") == 1.234568


def test_normalize_code_token_alias_matches_canonical():
    assert normalize_code_token("РСМ-10.01.15.102В") == canonical_code_key(
        "РСМ-10.01.15.102В"
    )


def test_homoglyph_letters_converted():
    # Cyrillic О and Latin O should unify; here we ensure Cyrillic О in code maps.
    key = canonical_code_key("ОС123")
    assert key == "OC123"


def test_nan_not_leaked():
    assert not math.isnan(clean_number("1.5") or 0)
