from __future__ import annotations

from core.matcher import match_order, match_order_item
from config import RowStatus
from config.settings import DEFAULT_SETTINGS
from tests.helpers import make_order_item, make_ref_item, make_parsed_code


def _price_ref(code, price=100, source_row=3, **kw):
    return make_ref_item(f"Втулка {code}", code, price=price, source_row=source_row, **kw)


def _stock_ref(code, qty=5, source_row=4, **kw):
    return make_ref_item(f"Втулка {code}", code, qty=qty, source_type="stock", source_row=source_row, **kw)


def _oi(code="10.01.39.601", qty=1, codes=None, **kw):
    return make_order_item(f"Втулка {code}", code, qty=qty, codes=codes, **kw)


def test_match_order_item_exact_price_and_stock_ok():
    oi = _oi()
    res = match_order_item(oi, price_items=[_price_ref("10.01.39.601")], stock_items=[_stock_ref("10.01.39.601")])
    assert res.status == RowStatus.OK
    assert res.price == 100
    assert res.stock_qty == 5
    assert res.price_match_kind == "exact"
    assert res.stock_match_kind == "exact"
    assert len(res.price_candidates) == 1
    assert len(res.stock_candidates) == 1


def test_match_order_item_variant_price_warning():
    oi = _oi(codes=[make_parsed_code("AB-12CD34", "AB12CD34")])
    res = match_order_item(
        oi,
        price_items=[make_ref_item("X", "12CD34", price=100, codes=[make_parsed_code("12CD34", "12CD34")])],
        stock_items=[make_ref_item("X", "12CD34", qty=5, source_type="stock", codes=[make_parsed_code("12CD34", "12CD34")])],
    )
    assert res.status == RowStatus.WARNING
    assert res.price is None
    assert res.price_match_kind == "variant"
    assert "price_variant_mismatch" in res.flags
    # stock is a variant match too -> qty nulled
    assert res.stock_qty is None
    assert res.stock_match_kind == "variant"


def test_match_order_item_not_found_hint():
    oi = _oi(code="99.99.99.999")
    res = match_order_item(
        oi,
        price_items=[_price_ref("10.01.39.601")],
        stock_items=[_stock_ref("10.01.39.601")],
    )
    assert res.status == RowStatus.HINT
    assert res.price is None
    assert res.stock_qty is None
    assert res.price_match_kind is None
    assert res.stock_match_kind is None
    assert "price_not_found" in res.flags
    assert "stock_not_found" in res.flags


def test_match_order_item_zero_price_unconfirmed():
    oi = _oi()
    res = match_order_item(
        oi,
        price_items=[_price_ref("10.01.39.601", price=0)],
        stock_items=[_stock_ref("10.01.39.601")],
    )
    assert res.status == RowStatus.WARNING
    assert res.price is None
    assert "price_zero_or_missing" in res.flags


def test_match_order_item_made_to_order_warning():
    oi = _oi()
    res = match_order_item(
        oi,
        price_items=[_price_ref("10.01.39.601", price=100, is_made_to_order=True)],
        stock_items=[_stock_ref("10.01.39.601")],
    )
    assert res.status == RowStatus.WARNING
    assert res.price is None
    assert "price_made_to_order" in res.flags


def test_match_order_item_multi_code_per_code_values():
    oi = make_order_item(
        "X",
        "X",
        qty=1,
        codes=[
            make_parsed_code("10.01.39.601", "100139601"),
            make_parsed_code("20.02.02.404", "200202404"),
        ],
    )
    res = match_order_item(
        oi,
        price_items=[
            make_ref_item("A", "10.01.39.601", price=100),
            make_ref_item("B", "20.02.02.404", price=200),
        ],
        stock_items=[
            make_ref_item("A", "10.01.39.601", qty=2, source_type="stock"),
            make_ref_item("B", "20.02.02.404", qty=3, source_type="stock"),
        ],
    )
    assert res.status == RowStatus.OK
    assert res.per_code_prices["10.01.39.601"] == 100
    assert res.per_code_prices["20.02.02.404"] == 200
    assert res.per_code_stock["10.01.39.601"] == 2
    assert res.per_code_stock["20.02.02.404"] == 3


def test_match_order_item_partner_exact():
    oi = _oi()
    res = match_order_item(
        oi,
        price_items=[_price_ref("10.01.39.601")],
        stock_items=[_stock_ref("10.01.39.601")],
        partner_prices={"партнёр_1": [make_ref_item("Втулка 10.01.39.601", "10.01.39.601", price=110)]},
    )
    pm = res.partner_matches["партнёр_1"]
    assert pm.found is True
    assert pm.price == 110
    assert pm.match_kind == "exact"


def test_match_order_item_partner_not_found_hint():
    oi = _oi(code="99.99.99.999")
    res = match_order_item(
        oi,
        price_items=[_price_ref("10.01.39.601")],
        stock_items=[],
        partner_prices={"партнёр_1": [make_ref_item("Другое", "999", price=100)]},
    )
    pm = res.partner_matches["партнёр_1"]
    assert pm.found is False
    assert pm.match_kind is None


def test_match_order_multiple_items():
    items = [_oi(code="10.01.39.601"), _oi(code="20.02.02.404")]
    price_items = [_price_ref("10.01.39.601", price=100), _price_ref("20.02.02.404", price=200)]
    stock_items = [_stock_ref("10.01.39.601"), _stock_ref("20.02.02.404", qty=3)]
    results = match_order(items, price_items=price_items, stock_items=stock_items)
    assert len(results) == 2
    assert results[0].status == RowStatus.OK
    assert results[1].status == RowStatus.OK
    assert results[0].price == 100
    assert results[1].price == 200


def test_match_order_item_empty_lists_hint():
    # Empty price/stock -> both not found -> HINT
    oi = _oi()
    res = match_order_item(oi, price_items=[], stock_items=[])
    assert res.status == RowStatus.HINT
    assert "price_not_found" in res.flags
    assert "stock_not_found" in res.flags
