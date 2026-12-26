from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from config import RowStatus
from core.matcher import MAX_PARTNERS, MatchResult, PartnerMatchResult


@dataclass
class ExportSettings:
    """Настройки оформления и состава колонок итогового Excel-отчёта."""

    include_summary_sheet: bool = True
    include_source_row_col: bool = True
    include_section_col: bool = True
    include_row_refs: bool = True
    include_canonical_code_col: bool = True
    # Если False — выводятся колонки только для тех партнёров, которые реально участвовали в сверке
    always_show_all_three_partners: bool = False
    # Если True — добавляются колонки способа совпадения (Точное / Вариант по суффиксу / Нечёткое)
    include_match_kind_col: bool = False
    max_col_width: int = 55
    min_col_width: int = 10


_UNIT_HEADER_RE = re.compile(
    r"(?:ед\.?\s*изм\.?|единиц[аы]\s+измерения)",
    re.IGNORECASE,
)

_STATUS_FILLS: dict[RowStatus, PatternFill] = {
    RowStatus.OK: PatternFill(start_color="E8F5E9", end_color="E8F5E9", fill_type="solid"),         # мягкий зелёный
    RowStatus.HINT: PatternFill(start_color="EFF6FF", end_color="EFF6FF", fill_type="solid"),       # мягкий голубой (Подсказка)
    RowStatus.WARNING: PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid"),    # светло-серый (Предупреждение)
    RowStatus.ATTENTION: PatternFill(start_color="FFF8E1", end_color="FFF8E1", fill_type="solid"),  # тёплый янтарный/жёлтый (Внимание)
    RowStatus.CRITICAL: PatternFill(start_color="FFEBEE", end_color="FFEBEE", fill_type="solid"),   # светло-красный (Критично)
}

_HEADER_FILL = PatternFill(start_color="1F3A52", end_color="1F3A52", fill_type="solid")
_SUBHEADER_ORDER_FILL = PatternFill(start_color="2B4C6F", end_color="2B4C6F", fill_type="solid")
_SUBHEADER_CHECK_FILL = PatternFill(start_color="234E52", end_color="234E52", fill_type="solid")
_SUBHEADER_REFS_FILL = PatternFill(start_color="374151", end_color="374151", fill_type="solid")
_HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
_DATA_FONT = Font(name="Calibri", size=10, bold=False, color="111827")
_BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="111827")

_THIN_SIDE = Side(border_style="thin", color="D1D5DB")
_CELL_BORDER = Border(left=_THIN_SIDE, right=_THIN_SIDE, top=_THIN_SIDE, bottom=_THIN_SIDE)


def format_code_matrix_or_value(
    per_code_map: dict[str, Any] | None,
    single_value: Any,
) -> Any:
    """
    Если кодов больше одного (len(per_code_map) > 1) — возвращает строку матрицы вида
    'код1:значение\nкод2:не найдено'. Если код один или пусто — возвращает single_value.
    """
    if not per_code_map or len(per_code_map) <= 1:
        return single_value

    lines: list[str] = []
    for code, val in per_code_map.items():
        val_str = "не найдено" if val is None else str(val)
        lines.append(f"{code}:{val_str}")
    return "\n".join(lines)


def _extract_order_canonical_code(order_item: Any) -> str | None:
    codes = getattr(order_item, "codes", None) or []
    if not codes:
        return None

    ordered = sorted(
        codes,
        key=lambda c: (1 if getattr(c, "is_alternative", False) else 0),
    )

    unique_codes: list[str] = []
    seen: set[str] = set()
    for code in ordered:
        raw_val = getattr(code, "normalized", None) or getattr(code, "display", None)
        if raw_val is None:
            continue
        text = str(raw_val).strip()
        if not text:
            continue
        dedup_key = text.casefold()
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        unique_codes.append(text)

    if not unique_codes:
        return None
    return "\n".join(unique_codes)


def _is_unit_header(header: str) -> bool:
    cleaned = " ".join(header.strip().split())
    if not cleaned:
        return False
    low = cleaned.lower()
    if low in {"ед", "ед.", "единица", "единицы"}:
        return True
    return bool(_UNIT_HEADER_RE.search(cleaned))


def _active_partner_keys(
    results: list[MatchResult],
    settings: ExportSettings,
) -> list[str]:
    """Определяет ключи партнёров (1..3) для вывода в отчёт."""
    if settings.always_show_all_three_partners:
        return [f"partner_{i}" for i in range(1, MAX_PARTNERS + 1)]

    present: set[str] = set()
    for r in results:
        present.update(r.partner_matches.keys())

    ordered = [f"partner_{i}" for i in range(1, MAX_PARTNERS + 1) if f"partner_{i}" in present]
    extras = sorted(k for k in present if k not in set(ordered))
    return (ordered + extras)[:MAX_PARTNERS]


def _partner_label(partner_key: str, pm: PartnerMatchResult | None) -> str:
    if pm and pm.partner_name and pm.partner_name.strip():
        return pm.partner_name.strip()
    if pm and pm.partner_slot is not None:
        return f"Партнёр {pm.partner_slot}"
    if partner_key.startswith("partner_") and partner_key[8:].isdigit():
        return f"Партнёр {int(partner_key[8:])}"
    return partner_key


def _format_cell_for_excel(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, (int, float, bool)):
        return val
    return str(val)


def _match_kind_label(kind: str | None) -> str:
    """Человекочитаемая метка способа совпадения для ячейки отчёта."""
    if not kind:
        return "—"
    return {
        "exact": "Точное",
        "variant": "Вариант по суффиксу",
        "fuzzy": "Нечёткое",
    }.get(kind, kind)


def _auto_fit_columns(ws, settings: ExportSettings) -> None:
    for col_idx in range(1, ws.max_column + 1):
        col_letter = get_column_letter(col_idx)
        max_len = 0
        for row_idx in range(1, ws.max_row + 1):
            cell_val = ws.cell(row_idx, col_idx).value
            if cell_val is None:
                continue
            text = str(cell_val)
            longest_line = max((len(line) for line in text.splitlines()), default=0)
            if longest_line > max_len:
                max_len = longest_line
        fitted = max(settings.min_col_width, min(settings.max_col_width, max_len + 3))
        ws.column_dimensions[col_letter].width = fitted


def _write_summary_sheet(
    wb: Workbook,
    results: list[MatchResult],
    partner_keys: list[str],
) -> None:
    ws = wb.create_sheet(title="Сводка")
    ws.append(["Показатель", "Значение"])

    for cell in ws[1]:
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = _CELL_BORDER

    total = len(results)
    status_counts = {st: sum(1 for r in results if r.status == st) for st in RowStatus}
    with_price = sum(1 for r in results if r.price is not None)
    with_stock = sum(1 for r in results if r.stock_qty is not None)

    summary_rows: list[tuple[str, Any]] = [
        ("Всего позиций в заявке", total),
        ("Статус: ОК", status_counts[RowStatus.OK]),
        ("Статус: Подсказка", status_counts[RowStatus.HINT]),
        ("Статус: Предупреждение", status_counts[RowStatus.WARNING]),
        ("Статус: Внимание", status_counts[RowStatus.ATTENTION]),
        ("Статус: Критично", status_counts[RowStatus.CRITICAL]),
        ("Найдена цена в основном прайсе", with_price),
        ("Найден остаток на складе", with_stock),
    ]

    for p_key in partner_keys:
        sample_pm = next(
            (r.partner_matches.get(p_key) for r in results if r.partner_matches.get(p_key)),
            None,
        )
        p_title = _partner_label(p_key, sample_pm)
        found_cnt = sum(
            1 for r in results if (r.partner_matches.get(p_key) and r.partner_matches[p_key].found)
        )
        priced_cnt = sum(
            1
            for r in results
            if (r.partner_matches.get(p_key) and r.partner_matches[p_key].price is not None)
        )
        summary_rows.append((f"{p_title}: найдено позиций", found_cnt))
        summary_rows.append((f"{p_title}: указана цена", priced_cnt))

    for row_offset, (metric, value) in enumerate(summary_rows, start=2):
        c_metric = ws.cell(row_offset, 1, metric)
        c_val = ws.cell(row_offset, 2, value)
        c_metric.font = _DATA_FONT
        c_val.font = _BOLD_FONT
        c_metric.border = _CELL_BORDER
        c_val.border = _CELL_BORDER
        c_val.alignment = Alignment(horizontal="right", vertical="center")

    ws.freeze_panes = "A2"
    _auto_fit_columns(ws, ExportSettings(min_col_width=14, max_col_width=48))


def export_matches_to_excel(
    results: list[MatchResult],
    output_path: str | Path,
    *,
    settings: ExportSettings = ExportSettings(),
) -> Path:
    """
    Формирует итоговый Excel-отчёт по результатам сопоставления заявки с прайсом,
    складом и прайс-листами партнёров (до 3).
    Колонка единицы измерения исключается полностью, а номера найденных строк выносятся в конец таблицы.
    """
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "Сверка заявки"

    source_headers: list[str] = []
    if results:
        source_headers = list(results[0].order_item.headers)

    kept_source_col_indices: list[int] = [
        idx for idx, h in enumerate(source_headers) if not _is_unit_header(h)
    ]

    partner_keys = _active_partner_keys(results, settings)
    partner_labels: dict[str, str] = {}
    for p_key in partner_keys:
        sample_pm = next(
            (r.partner_matches.get(p_key) for r in results if r.partner_matches.get(p_key)),
            None,
        )
        partner_labels[p_key] = _partner_label(p_key, sample_pm)

    # Формируем список колонок: (заголовок, группа: "order" | "check" | "refs")
    columns_spec: list[tuple[str, str]] = []

    if settings.include_source_row_col:
        columns_spec.append(("Строка заявки", "order"))
    if settings.include_section_col:
        columns_spec.append(("Раздел", "order"))
    if settings.include_canonical_code_col:
        columns_spec.append(("Каноничный код", "order"))

    for idx in kept_source_col_indices:
        columns_spec.append((source_headers[idx], "order"))

    columns_spec.append(("Цена (Прайс)", "check"))
    columns_spec.append(("Остаток (Склад)", "check"))

    for p_key in partner_keys:
        columns_spec.append((f"{partner_labels[p_key]}: Цена", "check"))

    columns_spec.append(("Статус", "check"))
    columns_spec.append(("Комментарий", "check"))

    if settings.include_row_refs or settings.include_match_kind_col:
        columns_spec.append(("Стр. прайса", "refs"))
        if settings.include_match_kind_col:
            columns_spec.append(("Способ совпадения прайса", "check"))
        columns_spec.append(("Стр. склада", "refs"))
        if settings.include_match_kind_col:
            columns_spec.append(("Способ совпадения склада", "check"))
        for p_key in partner_keys:
            columns_spec.append((f"{partner_labels[p_key]}: Стр.", "refs"))
            if settings.include_match_kind_col:
                columns_spec.append((f"{partner_labels[p_key]}: Способ совпадения", "check"))

    # Записываем шапку
    for col_idx, (title, group) in enumerate(columns_spec, start=1):
        cell = ws.cell(1, col_idx, title)
        cell.font = _HEADER_FONT
        if group == "order":
            cell.fill = _SUBHEADER_ORDER_FILL
        elif group == "refs":
            cell.fill = _SUBHEADER_REFS_FILL
        else:
            cell.fill = _SUBHEADER_CHECK_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _CELL_BORDER
    ws.row_dimensions[1].height = 26

    # Записываем строки результатов
    for row_offset, r in enumerate(results, start=2):
        oi = r.order_item
        row_fill = _STATUS_FILLS.get(r.status)
        values: list[Any] = []

        if settings.include_source_row_col:
            values.append(oi.source_row)
        if settings.include_section_col:
            values.append(oi.section_name or "")
        if settings.include_canonical_code_col:
            values.append(_extract_order_canonical_code(oi))

        for idx in kept_source_col_indices:
            raw_val = oi.raw_cells[idx] if idx < len(oi.raw_cells) else None
            values.append(_format_cell_for_excel(raw_val))

        price_cell_val = format_code_matrix_or_value(r.per_code_prices, r.price)
        stock_cell_val = format_code_matrix_or_value(r.per_code_stock, r.stock_qty)

        values.append(_format_cell_for_excel(price_cell_val))
        values.append(_format_cell_for_excel(stock_cell_val))

        for p_key in partner_keys:
            pm = r.partner_matches.get(p_key)
            p_cell_val = format_code_matrix_or_value(
                pm.per_code_prices if pm else None,
                pm.price if pm else None,
            )
            values.append(_format_cell_for_excel(p_cell_val))

        values.append(r.status.value)
        values.append(r.comment or "")

        if settings.include_row_refs or settings.include_match_kind_col:
            values.append(_format_cell_for_excel(
                format_code_matrix_or_value(r.per_code_price_rows, r.price_row)
            ))
            if settings.include_match_kind_col:
                values.append(_match_kind_label(r.price_match_kind))
            values.append(_format_cell_for_excel(
                format_code_matrix_or_value(r.per_code_stock_rows, r.stock_row)
            ))
            if settings.include_match_kind_col:
                values.append(_match_kind_label(r.stock_match_kind))
            for p_key in partner_keys:
                pm = r.partner_matches.get(p_key)
                values.append(_format_cell_for_excel(
                    format_code_matrix_or_value(
                        pm.per_code_rows if pm else None,
                        pm.row if pm else None,
                    )
                ))
                if settings.include_match_kind_col:
                    values.append(_match_kind_label(pm.match_kind if pm else None))

        max_lines = 1
        for col_idx, val in enumerate(values, start=1):
            cell = ws.cell(row_offset, col_idx, val)
            title_lower = columns_spec[col_idx - 1][0].lower()
            is_status_col = title_lower == "статус"
            is_comment_col = title_lower == "комментарий"
            is_canonical_col = title_lower == "каноничный код"
            is_matrix_col = (
                title_lower in {"цена (прайс)", "остаток (склад)", "стр. прайса", "стр. склада"}
                or title_lower.endswith(": цена")
                or title_lower.endswith(": стр.")
            )

            if isinstance(val, str) and "\n" in val:
                max_lines = max(max_lines, val.count("\n") + 1)

            cell.font = _BOLD_FONT if is_status_col else _DATA_FONT
            if row_fill is not None:
                cell.fill = row_fill
            cell.border = _CELL_BORDER
            cell.alignment = Alignment(
                horizontal="center" if is_status_col else ("left" if is_comment_col else "general"),
                vertical="top",
                wrap_text=(
                    is_comment_col
                    or is_canonical_col
                    or is_matrix_col
                    or "наименование" in title_lower
                    or "номенклатура" in title_lower
                ),
            )

        if max_lines > 1:
            ws.row_dimensions[row_offset].height = max(18, max_lines * 15)

    last_col_letter = get_column_letter(len(columns_spec))
    ws.auto_filter.ref = f"A1:{last_col_letter}{max(1, ws.max_row)}"
    ws.freeze_panes = "A2"
    _auto_fit_columns(ws, settings)

    if settings.include_summary_sheet:
        _write_summary_sheet(wb, results, partner_keys)

    wb.save(out_file)
    return out_file