from __future__ import annotations

from pathlib import Path

import pytest

from config import RowStatus
from core.matcher import MatchResult, PartnerMatchResult
from loaders.order_loader import OrderItem
from loaders.base import ReferenceItem
from core.parser import ParsedCode
from exporters.excel_exporter import export_matches_to_excel, ExportSettings


def _make_order_item() -> OrderItem:
    return OrderItem(
        sheet_name="Лист1",
        source_row=5,
        raw_text="Втулка 10.01.39.601",
        raw_code="10.01.39.601",
        raw_qty=2,
        raw_unit="шт.",
        raw_note=None,
        norm_text="втулка 10.01.39.601",
        qty=2,
        headers=["Наименование", "Артикул", "Количество"],
        raw_cells=["Втулка 10.01.39.601", "10.01.39.601", 2],
        codes=[ParsedCode(raw="10.01.39.601", display="10.01.39.601", normalized="100139601", base="100139601", suffix=None, source_field="raw_code")],
    )


def _make_result(price_kind: str | None, stock_kind: str | None, partner_kinds: dict[str, str | None]) -> MatchResult:
    oi = _make_order_item()
    pm: dict[str, PartnerMatchResult] = {}
    for p_key, kind in partner_kinds.items():
        pm[p_key] = PartnerMatchResult(
            partner_key=p_key,
            partner_slot=int(p_key.split("_")[1]),
            partner_name=f"Партнёр {p_key.split('_')[1]}",
            found=kind is not None,
            price=100 if kind else None,
            row=10 if kind else None,
            sheet="Лист1",
            match_kind=kind,
        )
    return MatchResult(
        order_item=oi,
        status=RowStatus.OK,
        comment="",
        price=100,
        price_row=10,
        price_sheet="Лист1",
        price_match_kind=price_kind,
        stock_qty=5,
        stock_row=20,
        stock_sheet="Лист1",
        stock_match_kind=stock_kind,
        partner_matches=pm,
    )


def _read_first_row_values(path: Path) -> dict[str, object]:
    import openpyxl

    wb = openpyxl.load_workbook(path)
    ws = wb.active
    headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    values = [ws.cell(2, c).value for c in range(1, ws.max_column + 1)]
    return dict(zip(headers, values))


def test_match_kind_columns_when_enabled(tmp_path: Path):
    out = tmp_path / "out.xlsx"
    results = [
        _make_result("exact", "variant", {"partner_1": "fuzzy", "partner_2": None}),
        _make_result(None, None, {}),
    ]
    export_matches_to_excel(
        results,
        out,
        settings=ExportSettings(
            include_summary_sheet=False,
            include_row_refs=True,
            include_canonical_code_col=False,
            include_source_row_col=False,
            include_section_col=False,
            include_match_kind_col=True,
        ),
    )
    row = _read_first_row_values(out)
    assert row["Способ совпадения прайса"] == "Точное"
    assert row["Способ совпадения склада"] == "Вариант по суффиксу"
    assert row["Партнёр 1: Способ совпадения"] == "Нечёткое"
    assert row["Партнёр 2: Способ совпадения"] == "—"


def test_match_kind_columns_absent_when_disabled(tmp_path: Path):
    out = tmp_path / "out.xlsx"
    results = [_make_result("exact", "exact", {"partner_1": "exact"})]
    export_matches_to_excel(
        results,
        out,
        settings=ExportSettings(
            include_summary_sheet=False,
            include_row_refs=False,
            include_canonical_code_col=False,
            include_source_row_col=False,
            include_section_col=False,
            include_match_kind_col=False,
        ),
    )
    row = _read_first_row_values(out)
    assert "Способ совпадения прайса" not in row
    assert "Способ совпадения склада" not in row
    assert "Партнёр 1: Способ совпадения" not in row
