from __future__ import annotations

from loaders.order_loader import OrderItem
from core.matcher import _compute_row_status
from config import RowStatus


def _order_item(qty: float | int = 1) -> OrderItem:
    return OrderItem(
        sheet_name="Лист1",
        source_row=5,
        raw_text="Втулка 10.01.39.601",
        raw_code="10.01.39.601",
        raw_qty=qty,
        raw_unit="шт.",
        raw_note=None,
        norm_text="втулка 10.01.39.601",
        qty=qty,
    )


def _status(flags, price=None, stock=None, partner_flags=None):
    return _compute_row_status(
        order_item=_order_item(),
        price=price,
        stock_qty=stock,
        flags=flags,
        partner_flags=partner_flags,
    )


def test_ok_when_no_flags_and_has_data():
    assert _status([], price=100, stock=5) is RowStatus.OK
    assert _status(["price_variant_mismatch"], price=100, stock=5) is not RowStatus.OK


def test_critical_direction_conflict():
    assert _status(["price_direction_conflict"], price=100, stock=5) is RowStatus.CRITICAL
    assert _status(["stock_direction_conflict"], price=100, stock=5) is RowStatus.CRITICAL


def test_critical_exclusion_flags():
    assert _status(["price_exclusion_лит"], price=100, stock=5) is RowStatus.CRITICAL
    assert _status(["stock_excluded_оснастка"], price=100, stock=5) is RowStatus.CRITICAL


def test_critical_partner_conflict_without_own_data():
    assert _status([], price=None, stock=None, partner_flags=["stock_direction_conflict"]) is RowStatus.CRITICAL
    assert _status([], price=None, stock=None, partner_flags=["price_exclusion_лит"]) is RowStatus.CRITICAL


def test_attention():
    assert _status(["price_dup_diff_price"], price=100, stock=5) is RowStatus.ATTENTION
    assert _status(["stock_zero"], price=100, stock=5) is RowStatus.ATTENTION
    assert _status(["order_only_for_assembly"], price=100, stock=5) is RowStatus.ATTENTION
    # partner dup diff without own data
    assert _status([], price=None, stock=None, partner_flags=["price_dup_diff_price"]) is RowStatus.ATTENTION


def test_warning():
    assert _status(["stock_duplicates"], price=100, stock=5) is RowStatus.WARNING
    assert _status(["price_variant_mismatch"], price=100, stock=5) is RowStatus.WARNING
    assert _status(["price_zero_or_missing"], price=100, stock=5) is RowStatus.WARNING
    assert _status(["price_made_to_order"], price=100, stock=5) is RowStatus.WARNING
    # partner variant mismatch without own data
    assert _status([], price=None, stock=None, partner_flags=["price_variant_mismatch"]) is RowStatus.WARNING


def test_hint():
    assert _status(["price_fuzzy_only"], price=100, stock=5) is RowStatus.HINT
    assert _status(["stock_fuzzy_only"], price=100, stock=5) is RowStatus.HINT
    assert _status(["price_not_found"], price=None, stock=None) is RowStatus.HINT
    # partner fuzzy only without own data
    assert _status([], price=None, stock=None, partner_flags=["stock_fuzzy_only"]) is RowStatus.HINT


def test_priority_critical_beats_all():
    assert _status(["stock_zero", "price_direction_conflict"], price=100, stock=5) is RowStatus.CRITICAL
    assert _status(["price_dup_diff_price", "price_variant_mismatch"], price=100, stock=5) is RowStatus.ATTENTION


def test_no_data_no_flags_is_ok():
    # no own data but no partner flags either -> falls to OK in this simple helper
    assert _status([], price=None, stock=None) is RowStatus.OK
