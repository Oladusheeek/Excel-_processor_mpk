from __future__ import annotations

import pytest

from core.matcher_codes import (
    _build_code_variants,
    _code_key,
    _code_stem_for_suffix_match,
    _is_usable_variant,
    _split_canonical_base_suffix,
)


def test_code_key_normalizes_and_strips():
    assert _code_key("РСМ-10.01.15.102В") == "100115102"
    assert _code_key(None) == ""
    assert _code_key("") == ""


@pytest.mark.parametrize(
    "code_key, expected",
    [
        ("", ("", "")),
        ("10101010", ("10101010", "")),
        ("10101010Б", ("10101010", "Б")),
        ("10101010ТР", ("10101010", "ТР")),
        ("123", ("123", "")),  # base too short -> no split
    ],
)
def test_split_canonical_base_suffix(code_key, expected):
    assert _split_canonical_base_suffix(code_key) == expected


def test_code_stem_for_suffix_match_returns_whole_for_alnum_keys():
    # Регэкстр слева от начала покрывает весь ключ, поэтому стержень = весь ключ
    # (срез суффикса здесь фактически не срабатывает).
    assert _code_stem_for_suffix_match("") == ("", "")
    assert _code_stem_for_suffix_match("10101010") == ("10101010", "")
    assert _code_stem_for_suffix_match("10101010Б") == ("10101010Б", "")


@pytest.mark.parametrize(
    "key, exact, expected",
    [
        ("12345", "10101010", True),
        ("1234", "10101010", False),  # too short
        ("12345", "12345", False),  # equals exact
        ("ABC", "10101010", False),  # no digit
        ("ABC12", "10101010", True),
        ("", "10101010", False),
    ],
)
def test_is_usable_variant(key, exact, expected):
    assert _is_usable_variant(key, exact) is expected


def test_build_variants_empty_returns_empty():
    assert _build_code_variants("") == []


def test_build_variants_pure_numeric_returns_no_extra():
    # чистые цифры не имеют буквенных блоков; все кандидаты схлопываются в exact key
    assert _build_code_variants("102702404") == []


def test_build_variants_canonical_base_from_suffix():
    variants = _build_code_variants("10101010Б")
    assert "10101010" in variants
    assert "10101010Б" not in variants  # exact key не включается


def test_build_variants_canonical_base_from_prefix():
    # leading letters removed -> digits-only core variants
    variants = _build_code_variants("AB12CD34")
    assert "12CD34" in variants  # removed AB
    assert "AB1234" in variants  # removed CD
    # 1234 исключён как короткий чистый набор цифр (min pure digits >= 5)
    assert "1234" not in variants


def test_build_variants_explicit_base():
    variants = _build_code_variants("10101010Б", explicit_base="10101010")
    assert "10101010" in variants


def test_build_variants_real_price_code():
    # Реальный код из прайса: префикс КЗК и суффикс А отбрасываются в canonical key.
    assert _code_key("КЗК 0207608А") == "0207608"
    # чисто цифровой ключ: буквенных блоков нет, дополнительные варианты не нужны
    assert _build_code_variants("0207608") == []
    # если суффикс остался в ключе, добавляется вариант без него
    assert set(_build_code_variants("0207608А")) == {"0207608"}
