from __future__ import annotations

import pytest

from core.parser import extract_codes_from_string, parse_row


def norms(text: str, *, allow_pure_digits: bool = False) -> list[str]:
    return [c.normalized for c in extract_codes_from_string(text, source_field="raw_text", allow_pure_digits=allow_pure_digits)]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Вал 10.01.39.601 ротора", ["100139601"]),
        ("Вал 10.01.54.602А верхний", ["100154602"]),
        ("Вал 142.03.00.612 ACROS L=2075мм", ["1420300612"]),
        ("Ось 90.140-02 181.21.00.609", ["9014002", "1812100609"]),
        ("Вал 152.03.00.612 ACROS 590 Plus (142.03.00.647)", ["1520300612", "1420300647"]),
        ("ТА 087.016.100.000", ["TA087016100000"]),
        ("КЗК-10-0107070-01", ["10010707001"]),
    ],
)
def test_extract_codes_basic(text, expected):
    assert norms(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "СМД-60",  # stop
        "Т-150",  # stop
        "d-35",  # stop
        "L-2375мм",  # stop
        "t-19,5",  # stop
        "ЦС50",  # stop
        "Дон-1500",  # stop (model)
        "Вектор-41",  # stop
        "2-х",  # ordinal
        "3-го",  # ordinal
    ],
)
def test_stop_and_ordinal_codes_excluded(text):
    assert norms(text) == []


def test_alternatives_via_slash():
    codes = extract_codes_from_string("КЗК-10-0107070-01/10.01.18.060б", source_field="raw_text")
    assert any(c.is_alternative for c in codes)
    assert len(codes) == 2


def test_alternatives_in_parens():
    codes = extract_codes_from_string("Вал 152.03.00.612 (142.03.00.647)", source_field="raw_text")
    inner = [c for c in codes if c.normalized == "1420300647"]
    assert inner and inner[0].is_alternative is True


def test_pure_digits_allowed_only_in_code_field():
    # 5-6 digit pure number in text is not extracted; 7-8 digits are (by design).
    assert norms("12345") == []
    assert norms("1502004") == ["1502004"]
    codes = extract_codes_from_string("1502004", source_field="raw_code", allow_pure_digits=True)
    assert [c.normalized for c in codes] == ["1502004"]


@pytest.mark.parametrize("text", ["д-35", "л-40мм", "т-19", "з=17", "т-XX"])
def test_cyrillic_stop_code_excluded(text):
    assert norms(text) == []


def test_prefixed_numeric_code():
    assert "0123000" in norms("вариатор кзк 0123000/10.01.18.060б")


def test_prefix_kept_when_not_in_strip_list():
    # ПУН/ТА are not stripped by normalizer, so the key keeps the prefix.
    codes = extract_codes_from_string("Шкив ПУН 00.460", source_field="raw_text")
    assert len(codes) == 1
    assert codes[0].normalized.endswith("00460")


def test_base_suffix_preserved_for_suffixed_code():
    row = parse_row(row_index=0, source_row=1, raw_text="Вал 10.27.02.404ТР", raw_code=None)
    code = next(c for c in row.codes if c.normalized == "102702404")
    assert code.suffix == "TP"
    assert code.base == "102702404"


def test_pure_digits_in_code_field_fallback():
    row = parse_row(row_index=0, source_row=1, raw_text="Вал", raw_code="12345")
    assert any(c.normalized == "12345" for c in row.codes)


def test_no_digit_code_excluded():
    # name-only text with no digits should not produce codes
    assert norms("простая втулка без артикула") == []


def test_unbalanced_parens_warning():
    row = parse_row(row_index=0, source_row=1, raw_text="Вал 10.1 (незакрытый", raw_code=None)
    assert "unbalanced_parens_in_text" in row.warnings


def test_empty_inputs():
    row = parse_row(row_index=0, source_row=1, raw_text=None, raw_code=None, raw_price=None)
    assert row.codes == []
    assert row.clean_price is None
    assert row.norm_text == ""
