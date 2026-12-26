from __future__ import annotations

from pathlib import Path

import openpyxl

from core.matcher_codes import _code_key
from core.parser import ParsedCode, parse_row
from loaders.base import ReferenceItem
from loaders.order_loader import OrderItem


def make_xlsx(path: Path, sheets: dict[str, list[list[object]]]) -> Path:
    """Создаёт .xlsx с заданными листами (списки строк значений)."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(title=name)
        for row in rows:
            ws.append(row)
    wb.save(path)
    return path


def _parsed(raw_text: str | None, raw_code: str | None = None):
    return parse_row(
        row_index=0,
        source_row=1,
        raw_text=raw_text or raw_code or "",
        raw_code=raw_code,
        raw_price=None,
    )


def make_code(raw: str, *, is_alternative: bool = False) -> ParsedCode:
    p = _parsed(raw, raw)
    codes = list(p.codes)
    if not codes:
        key = _code_key(raw)
        return ParsedCode(
            raw=raw,
            display=raw,
            normalized=key,
            base=key or raw,
            suffix=None,
            source_field="raw_code",
            is_alternative=is_alternative,
        )
    c = codes[0]
    return ParsedCode(
        raw=c.raw,
        display=c.display,
        normalized=c.normalized,
        base=c.base,
        suffix=c.suffix,
        source_field=c.source_field,
        is_alternative=is_alternative,
    )


def make_parsed_code(
    raw: str,
    normalized: str,
    base: str | None = None,
    suffix: str | None = None,
    *,
    is_alternative: bool = False,
) -> ParsedCode:
    return ParsedCode(
        raw=raw,
        display=raw,
        normalized=normalized,
        base=base if base is not None else normalized,
        suffix=suffix,
        source_field="raw_code",
        is_alternative=is_alternative,
    )


def make_order_item(
    raw_text: str | None = None,
    raw_code: str | None = None,
    *,
    qty: float | int = 1,
    raw_unit: str | None = "шт.",
    codes: list[ParsedCode] | None = None,
    exclusion_flags: list[str] | None = None,
    direction_flags: list[str] | None = None,
    note_flags: list[str] | None = None,
    sheet_name: str = "Заявка",
    source_row: int = 2,
    **overrides,
) -> OrderItem:
    p = _parsed(raw_text, raw_code)
    data: dict = dict(
        sheet_name=sheet_name,
        source_row=source_row,
        raw_text=raw_text if raw_text is not None else p.raw_text,
        raw_code=raw_code if raw_code is not None else p.raw_code,
        raw_qty=qty,
        raw_unit=raw_unit,
        raw_note=None,
        norm_text=p.norm_text,
        qty=qty,
        codes=codes if codes is not None else p.codes,
        exclusion_flags=list(exclusion_flags or []),
        direction_flags=list(direction_flags or []),
        note_flags=list(note_flags or []),
    )
    data.update(overrides)
    return OrderItem(**data)


def make_ref_item(
    raw_text: str | None = None,
    raw_code: str | None = None,
    *,
    price: float | int | None = None,
    qty: float | int | None = None,
    source_type: str = "price",
    sheet_name: str = "Прайс",
    source_row: int = 2,
    has_price_column: bool = True,
    is_made_to_order: bool = False,
    is_novelty: bool = False,
    exclusion_flags: list[str] | None = None,
    direction_flags: list[str] | None = None,
    codes: list[ParsedCode] | None = None,
    norm_text: str | None = None,
    **overrides,
) -> ReferenceItem:
    p = _parsed(raw_text, raw_code)
    data: dict = dict(
        source_type=source_type,
        sheet_name=sheet_name,
        source_row=source_row,
        raw_text=raw_text if raw_text is not None else p.raw_text,
        raw_code=raw_code if raw_code is not None else p.raw_code,
        norm_text=p.norm_text if norm_text is None else norm_text,
        price=price,
        qty=qty,
        has_price_column=has_price_column,
        is_made_to_order=is_made_to_order,
        is_novelty=is_novelty,
        exclusion_flags=list(exclusion_flags or []),
        direction_flags=list(direction_flags or []),
        codes=codes if codes is not None else p.codes,
    )
    data.update(overrides)
    return ReferenceItem(**data)
