from __future__ import annotations

from core.matcher import (
    _RunMatchContext,
    _compute_per_code_values,
    _find_exact_matches,
    _find_fuzzy_matches,
    _find_variant_matches,
    _select_partner_match,
    _select_price_match,
    _select_stock_match,
)
from core.matcher import match_order_item  # noqa: F401  (kept for close proximity)
from config import RowStatus
from config.settings import DEFAULT_SETTINGS, MatcherSettings
from tests.helpers import make_order_item, make_ref_item, make_parsed_code


def _new_ctx() -> _RunMatchContext:
    return _RunMatchContext()


# ---------------------------------------------------------------------------
# _find_exact_matches
# ---------------------------------------------------------------------------

def test_find_exact_matches_exact():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Втулка 10.01.39.601", "10.01.39.601", price=100)
    cands = _find_exact_matches(oi, [ref], _new_ctx())
    assert len(cands) == 1
    assert cands[0].match_kind == "exact"
    assert cands[0].score == 100.0
    assert cands[0].matched_variant_key == "100139601"
    assert cands[0].matched_code == "10.01.39.601"
    assert cands[0].is_alternative_code is False


def test_find_exact_matches_alternative_only():
    oi = make_order_item("X", "X", codes=[make_parsed_code("AAA-999", "AAA999", is_alternative=True)])
    ref = make_ref_item("R", "X", price=100, codes=[make_parsed_code("AAA999", "AAA999")])
    cands = _find_exact_matches(oi, [ref], _new_ctx())
    assert len(cands) == 1
    assert cands[0].match_kind == "exact"
    assert cands[0].matched_variant_key == "AAA999"
    assert cands[0].is_alternative_code is True


def test_find_exact_matches_primary_breaks_alt_loop():
    oi = make_order_item(
        "X",
        "X",
        codes=[
            make_parsed_code("AAA-999", "AAA999", is_alternative=True),
            make_parsed_code("10.01.39.601", "100139601"),
        ],
    )
    ref_alt = make_ref_item("A", "AAA999", price=1)
    ref_primary = make_ref_item("B", "10.01.39.601", price=2)
    cands = _find_exact_matches(oi, [ref_alt, ref_primary], _new_ctx())
    # alt has a hit but loop continues to non-alt primary; primary breaks, so only primary remains
    assert len(cands) == 1
    assert cands[0].matched_variant_key == "100139601"


def test_find_exact_matches_empty():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    assert _find_exact_matches(oi, [], _new_ctx()) == []
    empty_oi = make_order_item("", "", codes=[])
    assert _find_exact_matches(empty_oi, [make_ref_item("X", "X", price=1)], _new_ctx()) == []


# ---------------------------------------------------------------------------
# _find_variant_matches
# ---------------------------------------------------------------------------

def test_find_variant_matches_letter_block_removal():
    oi = make_order_item("X", "X", codes=[make_parsed_code("AB-12CD34", "AB12CD34")])
    ref = make_ref_item("X", "12CD34", price=100, codes=[make_parsed_code("12CD34", "12CD34")])
    cands = _find_variant_matches(oi, [ref], _new_ctx())
    assert len(cands) == 1
    assert cands[0].match_kind == "variant"
    assert cands[0].score == 92.0
    assert cands[0].matched_variant_key == "12CD34"
    assert cands[0].matched_code == "12CD34"


def test_find_variant_matches_empty():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Другое 999", "999", price=1)
    assert _find_variant_matches(oi, [ref], _new_ctx()) == []


# ---------------------------------------------------------------------------
# _find_fuzzy_matches
# ---------------------------------------------------------------------------

def test_find_fuzzy_matches_code_one_digit_diff():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Втулка 10.01.39.602", "10.01.39.602", price=100)
    cands = _find_fuzzy_matches(oi, [ref], DEFAULT_SETTINGS)
    assert len(cands) == 1
    assert cands[0].match_kind == "fuzzy"
    assert cands[0].score >= DEFAULT_SETTINGS.fuzzy_code_min_score
    assert cands[0].matched_code == "10.01.39.602"


def test_find_fuzzy_matches_name_only():
    oi = make_order_item("Втулка", "AAA111", norm_text="Втулка", codes=[make_parsed_code("AAA111", "AAA111")])
    ref = make_ref_item("Втулка", "BBB222", price=100, norm_text="Втулка", codes=[])
    cands = _find_fuzzy_matches(oi, [ref], DEFAULT_SETTINGS)
    assert len(cands) == 1
    assert cands[0].match_kind == "fuzzy"
    assert cands[0].score >= DEFAULT_SETTINGS.fuzzy_name_min_score
    assert cands[0].matched_code is None


def test_find_fuzzy_matches_below_threshold_excluded():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Шайба 99.99.99.999", "99999999999", price=100)
    assert _find_fuzzy_matches(oi, [ref], DEFAULT_SETTINGS) == []


def test_find_fuzzy_matches_max_candidates_and_sorting():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    refs = [
        make_ref_item(f"Втулка 10.01.39.{i:03d}", f"100139{i:03d}", price=i)
        for i in (602, 603, 604, 605)
    ]
    cands = _find_fuzzy_matches(oi, refs, DEFAULT_SETTINGS)
    assert len(cands) <= DEFAULT_SETTINGS.max_fuzzy_candidates
    scores = [c.score for c in cands]
    assert scores == sorted(scores, reverse=True)


# ---------------------------------------------------------------------------
# _select_price_match
# ---------------------------------------------------------------------------

def _price(oi, refs, settings=DEFAULT_SETTINGS):
    return _select_price_match(oi, refs, settings, _new_ctx())


def test_select_price_exact_returns_price():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Втулка 10.01.39.601", "10.01.39.601", price=100)
    cands, price, row, sheet, kind, msgs, flags = _price(oi, [ref])
    assert price == 100
    assert row == 2
    assert sheet == "Прайс"
    assert kind == "exact"
    assert len(cands) == 1
    assert "price_variant_mismatch" not in flags


def test_select_price_variant_returns_none_price():
    oi = make_order_item("X", "X", codes=[make_parsed_code("AB-12CD34", "AB12CD34")])
    ref = make_ref_item("X", "12CD34", price=100, codes=[make_parsed_code("12CD34", "12CD34")])
    cands, price, row, sheet, kind, msgs, flags = _price(oi, [ref])
    assert price is None
    assert kind == "variant"
    assert "price_variant_mismatch" in flags
    assert len(cands) == 1


def test_select_price_zero_price_default_unconfirmed():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Втулка 10.01.39.601", "10.01.39.601", price=0)
    cands, price, row, sheet, kind, msgs, flags = _price(oi, [ref])
    assert price is None
    assert kind == "exact"
    assert "price_zero_or_missing" in flags


def test_select_price_zero_price_off_returns_zero():
    settings = MatcherSettings(treat_zero_price_as_unconfirmed=False)
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Втулка 10.01.39.601", "10.01.39.601", price=0)
    cands, price, row, sheet, kind, msgs, flags = _price(oi, [ref], settings=settings)
    assert price == 0
    assert kind == "exact"
    assert "price_zero_or_missing" not in flags


def test_select_price_made_to_order_nulls_price():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Втулка 10.01.39.601", "10.01.39.601", price=100, is_made_to_order=True)
    cands, price, row, sheet, kind, msgs, flags = _price(oi, [ref])
    assert price is None
    assert kind == "exact"
    assert "price_made_to_order" in flags


def test_select_price_novelty_fallback_keeps_price():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Втулка 10.01.39.601", "10.01.39.601", price=100, is_novelty=True)
    cands, price, row, sheet, kind, msgs, flags = _price(oi, [ref])
    assert price == 100
    assert kind == "exact"
    assert "price_novelty" in flags


def test_select_price_not_found():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Другое 999", "999", price=100)
    cands, price, row, sheet, kind, msgs, flags = _price(oi, [ref])
    assert cands == []
    assert price is None
    assert row is None
    assert sheet is None
    assert kind is None
    assert "price_not_found" in flags


def test_select_price_dup_same_price():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    r1 = make_ref_item("A", "10.01.39.601", price=100, source_row=3)
    r2 = make_ref_item("B", "10.01.39.601", price=100, source_row=4)
    cands, price, row, sheet, kind, msgs, flags = _price(oi, [r1, r2])
    assert price == 100
    assert kind == "exact"
    assert "price_dup_same_price" in flags


def test_select_price_dup_diff_price():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    r1 = make_ref_item("A", "10.01.39.601", price=100, source_row=3)
    r2 = make_ref_item("B", "10.01.39.601", price=200, source_row=4)
    cands, price, row, sheet, kind, msgs, flags = _price(oi, [r1, r2])
    assert price == 100
    assert "price_dup_diff_price" in flags


def test_select_price_exclusion_flag():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Втулка 10.01.39.601", "10.01.39.601", price=100, exclusion_flags=["литье"])
    cands, price, row, sheet, kind, msgs, flags = _price(oi, [ref])
    assert price == 100
    assert "price_exclusion_литье" in flags


def test_select_price_direction_conflict_flag():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601", direction_flags=["верхний"])
    ref = make_ref_item("Втулка 10.01.39.601", "10.01.39.601", price=100, direction_flags=["нижний"])
    cands, price, row, sheet, kind, msgs, flags = _price(oi, [ref])
    assert price == 100
    assert "price_direction_conflict" in flags


def test_select_price_fuzzy_only():
    oi = make_order_item("Втулка", "AAA111", norm_text="Втулка", codes=[make_parsed_code("AAA111", "AAA111")])
    ref = make_ref_item("Втулка", "BBB222", price=100, norm_text="Втулка", codes=[])
    cands, price, row, sheet, kind, msgs, flags = _price(oi, [ref])
    assert price is None
    assert kind == "fuzzy"
    assert "price_fuzzy_only" in flags
    assert len(cands) == 1


# ---------------------------------------------------------------------------
# _select_stock_match
# ---------------------------------------------------------------------------

def _stock(oi, refs, settings=DEFAULT_SETTINGS):
    return _select_stock_match(oi, refs, settings, _new_ctx())


def test_select_stock_exact_returns_qty():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Втулка 10.01.39.601", "10.01.39.601", qty=7, source_type="stock")
    cands, qty, row, sheet, kind, msgs, flags = _stock(oi, [ref])
    assert qty == 7
    assert row == 2
    assert kind == "exact"
    assert "stock_variant_mismatch" not in flags


def test_select_stock_variant_nulls_qty():
    oi = make_order_item("X", "X", codes=[make_parsed_code("AB-12CD34", "AB12CD34")])
    ref = make_ref_item("X", "12CD34", qty=7, source_type="stock", codes=[make_parsed_code("12CD34", "12CD34")])
    cands, qty, row, sheet, kind, msgs, flags = _stock(oi, [ref])
    assert qty is None
    assert kind == "variant"
    assert "stock_variant_mismatch" in flags


def test_select_stock_dup_default_no_sum():
    settings = DEFAULT_SETTINGS  # sum_duplicate_stock_by_default = False
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    r1 = make_ref_item("A", "10.01.39.601", qty=2, source_type="stock", source_row=3)
    r2 = make_ref_item("B", "10.01.39.601", qty=3, source_type="stock", source_row=4)
    cands, qty, row, sheet, kind, msgs, flags = _stock(oi, [r1, r2], settings=settings)
    assert qty is None
    assert kind == "exact"
    assert "stock_duplicates" in flags


def test_select_stock_dup_sum_when_configured():
    settings = MatcherSettings(sum_duplicate_stock_by_default=True)
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    r1 = make_ref_item("A", "10.01.39.601", qty=2, source_type="stock", source_row=3)
    r2 = make_ref_item("B", "10.01.39.601", qty=3, source_type="stock", source_row=4)
    cands, qty, row, sheet, kind, msgs, flags = _stock(oi, [r1, r2], settings=settings)
    assert qty == 5
    assert kind == "exact"


def test_select_stock_direction_conflict_nulls_qty():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601", direction_flags=["верхний"])
    ref = make_ref_item("Втулка 10.01.39.601", "10.01.39.601", qty=5, source_type="stock", direction_flags=["нижний"])
    cands, qty, row, sheet, kind, msgs, flags = _stock(oi, [ref])
    assert qty is None
    assert "stock_direction_conflict" in flags


def test_select_stock_all_excluded_returns_row_of_first_excluded():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    r1 = make_ref_item("A", "10.01.39.601", qty=5, source_type="stock", source_row=3, exclusion_flags=["лит"])
    r2 = make_ref_item("B", "10.01.39.601", qty=5, source_type="stock", source_row=4, exclusion_flags=["лит"])
    cands, qty, row, sheet, kind, msgs, flags = _stock(oi, [r1, r2])
    assert qty is None
    assert row == 3
    assert "stock_excluded_лит" in flags


def test_select_stock_zero_qty_flag():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Втулка 10.01.39.601", "10.01.39.601", qty=0, source_type="stock")
    cands, qty, row, sheet, kind, msgs, flags = _stock(oi, [ref])
    assert qty == 0
    assert "stock_zero" in flags


def test_select_stock_not_found():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Другое 999", "999", qty=5, source_type="stock")
    cands, qty, row, sheet, kind, msgs, flags = _stock(oi, [ref])
    assert cands == []
    assert qty is None
    assert kind is None
    assert "stock_not_found" in flags


# ---------------------------------------------------------------------------
# _select_partner_match
# ---------------------------------------------------------------------------

def _partner(oi, refs, partner_key="партнёр_1", settings=DEFAULT_SETTINGS):
    return _select_partner_match(oi, refs, partner_key=partner_key, settings=settings, ctx=_new_ctx())


def test_select_partner_empty_items_not_found():
    res = _partner(oi=make_order_item("Втулка 10.01.39.601", "10.01.39.601"), refs=[])
    assert res.found is False
    assert res.price is None


def test_select_partner_exact():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    ref = make_ref_item("Втулка 10.01.39.601", "10.01.39.601", price=100)
    res = _partner(oi, [ref])
    assert res.found is True
    assert res.price == 100
    assert res.row == 2
    assert res.match_kind == "exact"


def test_select_partner_variant_nulls_price():
    oi = make_order_item("X", "X", codes=[make_parsed_code("AB-12CD34", "AB12CD34")])
    ref = make_ref_item("X", "12CD34", price=100, codes=[make_parsed_code("12CD34", "12CD34")])
    res = _partner(oi, [ref])
    assert res.found is True
    assert res.price is None
    assert res.match_kind == "variant"
    assert "партнёр_1_variant_mismatch" in res.flags


def test_select_partner_fuzzy_only_not_found():
    oi = make_order_item("Втулка", "AAA111", norm_text="Втулка", codes=[make_parsed_code("AAA111", "AAA111")])
    ref = make_ref_item("Втулка", "BBB222", price=100, norm_text="Втулка", codes=[])
    res = _partner(oi, [ref])
    assert res.found is False
    assert res.match_kind == "fuzzy"
    assert "партнёр_1_fuzzy_only" in res.flags
    assert len(res.candidates) == 1


def test_select_partner_direction_and_exclusion_flags():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601", direction_flags=["верхний"])
    ref = make_ref_item(
        "Втулка 10.01.39.601", "10.01.39.601", price=100, direction_flags=["нижний"], exclusion_flags=["лит"]
    )
    res = _partner(oi, [ref])
    assert res.found is True
    assert "партнёр_1_direction_conflict" in res.flags
    assert "партнёр_1_exclusion_лит" in res.flags


# ---------------------------------------------------------------------------
# _compute_per_code_values
# ---------------------------------------------------------------------------

def test_compute_per_code_values_single_code_empty():
    oi = make_order_item("Втулка 10.01.39.601", "10.01.39.601")
    p, s, pp, pr, sr, ppr = _compute_per_code_values(
        oi, price_items=[], stock_items=[], partner_prices=None, settings=DEFAULT_SETTINGS, ctx=_new_ctx()
    )
    assert p == {} and s == {} and pp == {} and pr == {} and sr == {} and ppr == {}


def test_compute_per_code_values_multi_code():
    oi = make_order_item(
        "X",
        "X",
        codes=[
            make_parsed_code("10.01.39.601", "100139601"),
            make_parsed_code("20.02.02.404", "200202404"),
        ],
    )
    p_items = [
        make_ref_item("A", "10.01.39.601", price=100),
        make_ref_item("B", "20.02.02.404", price=200),
    ]
    p, s, pp, pr, sr, ppr = _compute_per_code_values(
        oi, price_items=p_items, stock_items=[], partner_prices=None, settings=DEFAULT_SETTINGS, ctx=_new_ctx()
    )
    assert p["10.01.39.601"] == 100
    assert p["20.02.02.404"] == 200


# ---------------------------------------------------------------------------
# _RunMatchContext
# ---------------------------------------------------------------------------

def test_context_get_variants_cached(monkeypatch):
    from core import matcher as matcher_mod

    calls = {"n": 0}
    real = matcher_mod._build_code_variants

    def counting(*args, **kwargs):
        calls["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(matcher_mod, "_build_code_variants", counting)
    ctx = _new_ctx()
    ctx.get_variants("AB12CD34")
    ctx.get_variants("AB12CD34")
    assert calls["n"] == 1
    assert calls["n"] == 1  # no second build


def test_context_order_code_entries_alternatives_first_and_cached():
    oi = make_order_item(
        "X",
        "X",
        codes=[
            make_parsed_code("10.01.39.601", "100139601"),
            make_parsed_code("AAA-999", "AAA999", is_alternative=True),
        ],
    )
    ctx = _new_ctx()
    e1 = ctx.get_order_code_entries(oi)
    e2 = ctx.get_order_code_entries(oi)
    assert e1 is e2  # same cached list
    assert e1[0][1] == "100139601"  # primary first, alternatives after
    assert e1[1][1] == "AAA999"


def test_context_ref_index_cached_and_populated():
    refs = [make_ref_item("A", "10.01.39.601", price=100)]
    ctx = _new_ctx()
    idx1 = ctx.get_ref_index(refs)
    idx2 = ctx.get_ref_index(refs)
    assert idx1 is idx2
    assert "100139601" in idx1.exact_map
    assert len(idx1.variant_map) == 0  # pure canonical, no extra variants


def test_context_ref_index_skips_empty_codes():
    refs = [make_ref_item("A", "X", codes=[])]
    ctx = _new_ctx()
    idx = ctx.get_ref_index(refs)
    assert idx.exact_map == {}
    assert idx.variant_map == {}
