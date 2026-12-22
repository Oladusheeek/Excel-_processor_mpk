from core.parser import extract_codes_from_string, parse_row


REAL_CASES = [
    ("Вал 10.01.39.601 ротора домолачивающего устройства", "100139601"),
    ("Вал 10.01.54.602А верхний колосового элеватора", "100154602"),
    ("Вал 142.03.00.612 трансмисионный нижний ACROS L=2075мм", "1420300612"),
    ("Звездочка 54-1-2-30-1  (z=18, t=19,05) натяжная", None),
    ("Ось 90.140-02 181.21.00.609", "9014002"),
]


def test_extract_dotted():
    codes = extract_codes_from_string("Шкив ПУН 00.460", source_field="raw_text")
    assert len(codes) >= 1


def test_parse_row_basic():
    row = parse_row(row_index=0, source_row=1, raw_text="втулка 1502004", raw_code=None, raw_price=100)
    assert row.clean_price == 100
    assert any(c.normalized == "1502004" for c in row.codes)


def test_stop_code_excluded():
    row = parse_row(row_index=0, source_row=1, raw_text="СМД-60 болт", raw_code=None)
    assert not any(c.normalized.startswith("СМД60") for c in row.codes)


def test_real_cases_extract():
    for text, expected in REAL_CASES:
        row = parse_row(row_index=0, source_row=1, raw_text=text, raw_code=None)
        norms = [c.normalized for c in row.codes]
        if expected is not None:
            assert expected in norms, (text, norms)


def test_paren_alt():
    row = parse_row(row_index=0, source_row=1, raw_text="Вал 152.03.00.612 трансмисионный нижний ACROS 590 Plus (142.03.00.647)", raw_code=None)
    norms = [c.normalized for c in row.codes]
    assert "1520300612" in norms
    assert "1420300647" in norms
    alt = [c for c in row.codes if c.normalized == "1420300647"]
    assert alt and alt[0].is_alternative is True
