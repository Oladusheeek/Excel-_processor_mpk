from __future__ import annotations

from pathlib import Path
import sys
import tempfile

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pandas as pd
import streamlit as st
import time
import os
import threading
from types import SimpleNamespace
from typing import Any

from config import DEFAULT_SETTINGS, RowStatus
from core.matcher import MAX_PARTNERS, MatchResult, match_order
from exporters.excel_exporter import (
    ExportSettings,
    _extract_order_canonical_code,
    _match_kind_label,
    export_matches_to_excel,
    format_code_matrix_or_value,
)
from loaders.partner_price_loader import load_partner_price
from loaders.base import ReferenceItem
from loaders.order_loader import load_order
from loaders.price_loader import load_price_list
from loaders.stock_loader import load_stock

#debug 
target_keys = {"H027103", "A5443758"}

def _shutdown_server(delay: float = 0.5) -> None:
    time.sleep(delay)
    os._exit(0)

def _save_uploaded_to_temp(uploaded_file, tmp_dir: Path, fallback_name: str) -> Path:
    raw_name = uploaded_file.name if getattr(uploaded_file, "name", None) else fallback_name
    safe_name = Path(raw_name).name
    target = tmp_dir / safe_name
    target.write_bytes(uploaded_file.getvalue())
    return target


def _track_partner_upload_order(slot_keys: list[str]) -> list[str]:
    """
    Отслеживает порядок загрузки файлов партнёров в сессии (задел под будущую
    идентификацию партнёров по порядку/слоту загрузки).
    """
    upload_order: list[str] = st.session_state.setdefault("partner_upload_order", [])
    current_present = {
        k for k in slot_keys if st.session_state.get(f"uploader_{k}") is not None
    }
    upload_order[:] = [k for k in upload_order if k in current_present]
    for k in slot_keys:
        if k in current_present and k not in upload_order:
            upload_order.append(k)
    return list(upload_order)


def _cell_for_preview(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, str) and "\n" in val:
        return val
    return val


def _empty_load_result() -> Any:
    """Пустой результат загрузки (когда файл прайса/склада не предоставлен)."""
    return SimpleNamespace(items=[])


def _build_preview_df(results: list[MatchResult], active_partner_keys: list[str], include_match_kind: bool = False) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for r in results:
        oi = r.order_item
        price_val = format_code_matrix_or_value(r.per_code_prices, r.price)
        stock_val = format_code_matrix_or_value(r.per_code_stock, r.stock_qty)

        row: dict[str, object] = {
            "Строка заявки": oi.source_row,
            "Раздел": oi.section_name or "",
            "Артикул / Код": oi.raw_code or "—",
            "Каноничный код": _extract_order_canonical_code(oi) or "",
            "Наименование": oi.raw_text or "—",
            "Кол-во": oi.qty,
            "Цена (Прайс)": _cell_for_preview(price_val),
            "Остаток (Склад)": _cell_for_preview(stock_val),
        }
        for idx, p_key in enumerate(active_partner_keys, start=1):
            pm = r.partner_matches.get(p_key)
            label = pm.partner_name if pm and pm.partner_name else f"Партнёр {idx}"
            p_val = format_code_matrix_or_value(
                pm.per_code_prices if pm else None,
                pm.price if pm else None,
            )
            row[f"{label}: Цена"] = _cell_for_preview(p_val)

        row["Статус"] = r.status.value
        row["Комментарий"] = r.comment

        price_row_val = format_code_matrix_or_value(r.per_code_price_rows, r.price_row)
        stock_row_val = format_code_matrix_or_value(r.per_code_stock_rows, r.stock_row)
        row["Стр. прайса"] = _cell_for_preview(price_row_val)
        row["Стр. склада"] = _cell_for_preview(stock_row_val)
        for idx, p_key in enumerate(active_partner_keys, start=1):
            pm = r.partner_matches.get(p_key)
            label = pm.partner_name if pm and pm.partner_name else f"Партнёр {idx}"
            p_row_val = format_code_matrix_or_value(
                pm.per_code_rows if pm else None,
                pm.row if pm else None,
            )
            row[f"{label}: Стр."] = _cell_for_preview(p_row_val)

        if include_match_kind:
            row["Способ совпадения прайса"] = _cell_for_preview(_match_kind_label(r.price_match_kind))
            row["Способ совпадения склада"] = _cell_for_preview(_match_kind_label(r.stock_match_kind))
            for idx, p_key in enumerate(active_partner_keys, start=1):
                pm = r.partner_matches.get(p_key)
                label = pm.partner_name if pm and pm.partner_name else f"Партнёр {idx}"
                row[f"{label}: Способ совпадения"] = _cell_for_preview(
                    _match_kind_label(pm.match_kind if pm else None)
                )

        rows.append(row)

    return pd.DataFrame(rows)


def _render_run_output(run_state: dict[str, object]) -> None:
    results: list[MatchResult] = run_state["results"]  # type: ignore[assignment]
    excel_bytes: bytes = run_state["excel_bytes"]  # type: ignore[assignment]
    clean_out_name: str = run_state["clean_out_name"]  # type: ignore[assignment]
    partner_counts: dict[str, int] = run_state["partner_counts"]  # type: ignore[assignment]
    partner_found: dict[str, int] = run_state["partner_found"]  # type: ignore[assignment]
    partner_filenames: dict[str, str] = run_state["partner_filenames"]  # type: ignore[assignment]
    preview_df: pd.DataFrame = run_state["preview_df"]  # type: ignore[assignment]

    st.success(f"Готово! Проверено позиций: {len(results)}.")

    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("Всего позиций", len(results))
    m2.metric("OK", sum(1 for r in results if r.status == RowStatus.OK))
    m3.metric("Подсказка", sum(1 for r in results if r.status == RowStatus.HINT))
    m4.metric("Предупреждение", sum(1 for r in results if r.status == RowStatus.WARNING))
    m5.metric("ВНИМАНИЕ", sum(1 for r in results if r.status == RowStatus.ATTENTION))
    m6.metric("КРИТИЧНО", sum(1 for r in results if r.status == RowStatus.CRITICAL))

    if partner_counts:
        p_cols = st.columns(len(partner_counts))
        for idx, (p_key, item_cnt) in enumerate(partner_counts.items()):
            found_cnt = partner_found.get(p_key, 0)
            fname = partner_filenames.get(p_key, p_key)
            p_cols[idx].metric(
                label=f"{p_key} ({fname})",
                value=f"{found_cnt} / {len(results)}",
                help=f"Строк в прайсе партнёра: {item_cnt}",
            )

    st.download_button(
        label="Скачать итоговый Excel (.xlsx)",
        data=excel_bytes,
        file_name=clean_out_name,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        key="download_result_xlsx",
    )

    st.subheader("Предпросмотр результатов")
    st.dataframe(preview_df, use_container_width=True, hide_index=True)


def main() -> None:
    st.set_page_config(
        page_title="Сверка заявки — МПК",
        layout="wide",
    )
    st.title("Сверка заявки заказчика")
    st.caption(
        "Перетащите файлы мышкой (Drag&Drop) или выберите их на диске. "
        "Обязательна только заявка заказчика; прайс предприятия, склад и "
        "прайсы партнёров (до 3) подключаются по необходимости."
    )

    partner_slots = [f"partner_{i}" for i in range(1, MAX_PARTNERS + 1)]

    col_req, col_partners = st.columns(2, gap="large")

    with col_req:
        st.subheader("1. Обязательные таблицы")
        order_file = st.file_uploader(
            "Заявка заказчика (.xlsx)",
            type=["xlsx"],
            key="uploader_order",
        )
        price_file = st.file_uploader(
            "Прайс предприятия (.xlsx / .xls)",
            type=["xlsx", "xls"],
            key="uploader_price",
        )
        stock_file = st.file_uploader(
            "Склад предприятия (.xlsx)",
            type=["xlsx"],
            key="uploader_stock",
        )

    with col_partners:
        st.subheader("2. Прайсы партнёров (необязательно, до 3)")
        p1_file = st.file_uploader(
            "Прайс_Партнёра1 (.xlsx / .xls)",
            type=["xlsx", "xls"],
            key="uploader_partner_1",
        )
        p2_file = st.file_uploader(
            "Прайс_Партнёра2 (.xlsx / .xls)",
            type=["xlsx", "xls"],
            key="uploader_partner_2",
        )
        p3_file = st.file_uploader(
            "Прайс_Партнёра3 (.xlsx / .xls)",
            type=["xlsx", "xls"],
            key="uploader_partner_3",
        )

    upload_order = _track_partner_upload_order(partner_slots)
    partner_files_by_key = {
        "partner_1": p1_file,
        "partner_2": p2_file,
        "partner_3": p3_file,
    }

    with st.sidebar:
        st.divider()
        if st.button("Завершить работу", width='stretch'):
            st.info("Приложение останавливается. Вкладку браузера можно закрыть.")
            threading.Thread(target=_shutdown_server, args=(0.5,), daemon=True).start()

    st.divider()
    st.subheader("3. Параметры отчёта")
    opt_col1, opt_col2, opt_col3 = st.columns([1, 1, 2])
    with opt_col1:
        include_summary = st.checkbox("Добавить лист «Сводка»", value=True)
        include_match_kind = st.checkbox("Способ совпадения", value=True)
    with opt_col2:
        include_row_refs = st.checkbox("Номера строк в конце таблицы", value=True)
    with opt_col3:
        out_filename = st.text_input("Имя итогового файла", value="сверка_заявки.xlsx")

    missing_required: list[str] = []
    if order_file is None:
        missing_required.append("Заявка заказчика")

    if missing_required:
        st.info("Для запуска загрузите обязательные таблицы: " + ", ".join(missing_required) + ".")

    run_clicked = st.button(
        "Запустить сверку",
        type="primary",
        disabled=bool(missing_required),
    )

    if run_clicked and order_file:
        with st.status("Выполняется сверка...", expanded=True) as status:
            with tempfile.TemporaryDirectory() as tmp_str:
                tmp_dir = Path(tmp_str)
                status.write("Загрузка заявки...")
                order_path = _save_uploaded_to_temp(order_file, tmp_dir, "order.xlsx")
                order_res = load_order(order_path)

                if price_file is not None:
                    status.write("Загрузка прайса предприятия...")
                    price_path = _save_uploaded_to_temp(price_file, tmp_dir, "price.xlsx")
                    price_res = load_price_list(price_path)
                else:
                    price_res = _empty_load_result()

                if stock_file is not None:
                    status.write("Загрузка склада...")
                    stock_path = _save_uploaded_to_temp(stock_file, tmp_dir, "stock.xlsx")
                    stock_res = load_stock(stock_path, include_tooling=False)
                else:
                    stock_res = _empty_load_result()

                # st.write("Прайс по коду:", [ # for debug purposes
                #     (it.sheet_name, it.source_row, it.price, it.is_made_to_order, it.has_price_column, [c.normalized for c in it.codes])
                #     for it in price_res.items
                #     if any(c.normalized in target_keys for c in it.codes)
                # ])

                # st.write("Склад (стр. 507 или код):", [ # for debug purposes
                #     (it.sheet_name, it.source_row, it.qty, it.direction_flags, it.exclusion_flags, [c.normalized for c in it.codes])
                #     for it in stock_res.items
                #     if it.source_row == 507 or any(c.normalized in target_keys for c in it.codes)
                # ])

                partner_prices: dict[str, list[ReferenceItem]] = {}
                partner_counts: dict[str, int] = {}
                partner_filenames: dict[str, str] = {}

                status.write("Загрузка прайсов партнёров...")
                ordered_keys = upload_order or [
                    k for k, f in partner_files_by_key.items() if f is not None
                ]
                for p_key in ordered_keys[:MAX_PARTNERS]:
                    up_f = partner_files_by_key.get(p_key)
                    if up_f is None:
                        continue
                    slot_num = int(p_key.split("_")[1])
                    p_path = _save_uploaded_to_temp(up_f, tmp_dir, f"{p_key}.xlsx")
                    p_res = load_partner_price(
                        p_path,
                        partner_slot=slot_num,
                        partner_name=Path(up_f.name).stem,
                    )
                    partner_prices[p_key] = p_res.items
                    partner_counts[p_key] = len(p_res.items)
                    partner_filenames[p_key] = up_f.name

                status.write("Сопоставление позиций...")
                results = match_order(
                    order_res.items,
                    price_items=price_res.items,
                    stock_items=stock_res.items,
                    partner_prices=partner_prices or None,
                    settings=DEFAULT_SETTINGS,
                )
                # for r in results: # for debug purposes
                #     if any(c.normalized == "H027103" for c in r.order_item.codes):
                #         st.write("per_code_prices:", r.per_code_prices, "price:", r.price)
                #         st.write("per_code_stock:", r.per_code_stock, "stock_qty:", r.stock_qty)

                clean_out_name = Path(out_filename.strip() or "сверка_заявки.xlsx").name
                if not clean_out_name.lower().endswith(".xlsx"):
                    clean_out_name += ".xlsx"
                out_file_path = tmp_dir / clean_out_name

                status.write("Формирование отчёта...")
                export_matches_to_excel(
                    results,
                    out_file_path,
                    settings=ExportSettings(
                        include_summary_sheet=include_summary,
                        include_row_refs=include_row_refs,
                        include_match_kind_col=include_match_kind,
                    ),
                )
                excel_bytes = out_file_path.read_bytes()

        status.write("Подготовка предпросмотра...")
        active_keys = list(partner_prices.keys())
        partner_found = {
            p_key: sum(
                1 for r in results if (r.partner_matches.get(p_key) and r.partner_matches[p_key].found)
            )
            for p_key in active_keys
        }
        preview_df = _build_preview_df(results, active_keys, include_match_kind=include_match_kind)

        st.session_state["last_run"] = {
            "results": results,
            "excel_bytes": excel_bytes,
            "clean_out_name": clean_out_name,
            "partner_counts": partner_counts,
            "partner_found": partner_found,
            "partner_filenames": partner_filenames,
            "preview_df": preview_df,
        }
        status.update(label="Готово", state="complete")

    if "last_run" in st.session_state:
        _render_run_output(st.session_state["last_run"])


if __name__ == "__main__":
    main()