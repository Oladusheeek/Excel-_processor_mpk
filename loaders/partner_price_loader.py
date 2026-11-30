from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from core.normalizer import clean_number, clean_optional_str
from loaders.base import ReferenceItem, build_reference_item_from_parsed, load_workbook_sheets


@dataclass
class PartnerPriceLoadResult:
    """Результат загрузки типового прайс-листа партнёра."""

    items: list[ReferenceItem]
    sheets_processed: list[str]
    skipped_rows: list[tuple[str, int, str]]  # (sheet_name, row_num, reason)
    partner_slot: int | None = None
    partner_name: str | None = None


_CODE_COL_RE = re.compile(r"^(артикул|каталожн\w*\s*номер|код|шифр)\b", re.IGNORECASE)
_NAME_COL_RE = re.compile(r"^(номенклатура|наименование|товар\w*|позиция|деталь)\b", re.IGNORECASE)
_UNIT_COL_RE = re.compile(r"^(ед\.?\s*изм\.?|единица\s*измерения|единица)\b", re.IGNORECASE)
_PRICE_HEADER_RE = re.compile(r"цена", re.IGNORECASE)
_TOTAL_ROW_RE = re.compile(r"^(итого|всего|итого\s+по)\b", re.IGNORECASE)


def _load_sheets_any_excel(file_path: str | Path) -> dict[str, list[tuple[int, list[Any]]]]:
    """
    Читает листы .xlsx через openpyxl (load_workbook_sheets) или .xls через pandas
    с сохранением реальных номеров строк (1-based).
    """
    path = Path(file_path)
    if path.suffix.lower() != ".xls":
        return load_workbook_sheets(path)

    result: dict[str, list[tuple[int, list[Any]]]] = {}
    xls = pd.ExcelFile(path)
    try:
        for sheet_name in xls.sheet_names:
            df = pd.read_excel(xls, sheet_name=sheet_name, header=None)
            rows: list[tuple[int, list[Any]]] = []
            for r_idx, series in df.iterrows():
                excel_row = int(r_idx) + 1
                values = [
                    None if pd.isna(v) else (v.item() if hasattr(v, "item") else v)
                    for v in series.tolist()
                ]
                if any(
                    clean_optional_str(v) is not None or isinstance(v, (int, float))
                    for v in values
                ):
                    rows.append((excel_row, values))
            result[sheet_name] = rows
    finally:
        xls.close()

    return result


def _detect_partner_columns(
    rows: list[tuple[int, list[Any]]],
) -> tuple[int, int, int, int]:
    """
    Определяет индексы колонок типового прайса партнёра
    (колонка «Единица измерения» игнорируется; колонка цены ищется по наличию «цена»/«Цена»):
    возвращает (header_row_num, code_idx, name_idx, price_idx).
    """
    for row_num, vals in rows[:20]:
        code_idx: int | None = None
        name_idx: int | None = None
        price_idx: int | None = None

        for idx, val in enumerate(vals):
            s = clean_optional_str(val)
            if not s:
                continue
            if _UNIT_COL_RE.search(s):
                # Колонка «Единица измерения» полностью игнорируется
                continue
            if price_idx is None and _PRICE_HEADER_RE.search(s):
                price_idx = idx
            elif code_idx is None and _CODE_COL_RE.search(s):
                code_idx = idx
            elif name_idx is None and _NAME_COL_RE.search(s):
                name_idx = idx

        if code_idx is not None and name_idx is not None:
            resolved_price_idx = price_idx if price_idx is not None else 3
            return row_num, code_idx, name_idx, resolved_price_idx

    # Фолбэк для стандартного порядка: 0=Артикул, 1=Номенклатура, 2=Ед.изм.(игнорируется), 3=Цена
    return 0, 0, 1, 3


def _is_section_row(
    code_str: str | None,
    name_str: str | None,
    price_val: float | int | None,
) -> bool:
    """Проверяет, является ли строка заголовком раздела/группы."""
    if price_val is not None or code_str is not None or not name_str:
        return False
    low = name_str.lower().strip()
    if _TOTAL_ROW_RE.search(low) or _NAME_COL_RE.search(low) or _CODE_COL_RE.search(low):
        return False
    return len(name_str) <= 100


def load_partner_price(
    file_path: str | Path,
    *,
    partner_slot: int | None = None,
    partner_name: str | None = None,
    source_type: str = "partner_price",
) -> PartnerPriceLoadResult:
    """
    Загружает типовой прайс-лист партнёра (Артикул, Номенклатура, Единица измерения, Текущая цена - ОПТ1),
    полностью игнорируя колонку «Единица измерения».
    """
    sheets_data = _load_sheets_any_excel(file_path)

    items: list[ReferenceItem] = []
    sheets_processed: list[str] = []
    skipped_rows: list[tuple[str, int, str]] = []

    for sheet_name, rows in sheets_data.items():
        if not rows:
            skipped_rows.append((sheet_name, 0, "empty_sheet"))
            continue

        header_row_num, code_idx, name_idx, price_idx = _detect_partner_columns(rows)
        sheets_processed.append(sheet_name)
        current_section: str | None = None

        for seq_idx, (row_num, vals) in enumerate(rows):
            if row_num <= header_row_num:
                continue

            raw_code = vals[code_idx] if code_idx < len(vals) else None
            raw_name = vals[name_idx] if name_idx < len(vals) else None
            raw_price = vals[price_idx] if price_idx < len(vals) else None

            clean_code = clean_optional_str(raw_code)
            clean_name = clean_optional_str(raw_name)
            clean_price = clean_number(raw_price)

            if not clean_code and not clean_name and clean_price is None:
                skipped_rows.append((sheet_name, row_num, "empty_row"))
                continue

            if clean_name and _TOTAL_ROW_RE.search(clean_name.strip()):
                skipped_rows.append((sheet_name, row_num, "total_row"))
                continue

            if (
                clean_name
                and (
                    _NAME_COL_RE.search(clean_name.strip())
                    or (clean_code and _CODE_COL_RE.search(clean_code.strip()))
                )
                and clean_price is None
            ):
                skipped_rows.append((sheet_name, row_num, "repeated_header"))
                continue

            if _is_section_row(clean_code, clean_name, clean_price):
                current_section = clean_name
                skipped_rows.append((sheet_name, row_num, "section_header"))
                continue

            if not clean_code and not clean_name:
                skipped_rows.append((sheet_name, row_num, "missing_code_and_name"))
                continue

            item = build_reference_item_from_parsed(
                source_type=source_type,
                sheet_name=sheet_name,
                source_row=row_num,
                row_index=seq_idx,
                raw_text=clean_name,
                raw_code=clean_code,
                raw_price=raw_price,
                section_name=current_section,
                has_price_column=True,
                is_made_to_order=False,
                is_novelty=False,
            )
            items.append(item)

    return PartnerPriceLoadResult(
        items=items,
        sheets_processed=sheets_processed,
        skipped_rows=skipped_rows,
        partner_slot=partner_slot,
        partner_name=partner_name,
    )