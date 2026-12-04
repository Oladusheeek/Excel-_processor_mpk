from __future__ import annotations

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pandas as pd

from core.matcher import MAX_PARTNERS, match_order
from loaders.partner_price_loader import load_partner_price
from loaders.base import ReferenceItem
from loaders.order_loader import load_order
from loaders.price_loader import load_price_list
from loaders.stock_loader import load_stock
from exporters.excel_exporter import ExportSettings, export_matches_to_excel


def _load_optional_partner(path_val: str | None, slot: int) -> list[ReferenceItem] | None:
    if not path_val or not str(path_val).strip():
        return None
    res = load_partner_price(path_val, partner_slot=slot)
    return res.items


def run_matcher_check(
    order_path: str = "МПК - запрос железо 30.11.26.xlsx",
    price_path: str = "price.xlsx",
    stock_path: str = "СКЛАД МПК 01.11.26.xlsx",
    partner_1_path: str | None = None,
    partner_2_path: str | None = None,
    partner_3_path: str | None = None,
    target_date: str | None = None,
    out_path: str = "matched_preview.xlsx",
) -> None:
    order_res = load_order(order_path)
    price_res = load_price_list(price_path)
    stock_res = load_stock(stock_path, target_date=target_date, include_tooling=False)

    partner_paths = [partner_1_path, partner_2_path, partner_3_path][:MAX_PARTNERS]
    partner_prices: dict[str, list[ReferenceItem]] = {}
    for idx, p_path in enumerate(partner_paths, start=1):
        loaded_items = _load_optional_partner(p_path, idx)
        if loaded_items is not None:
            partner_prices[f"partner_{idx}"] = loaded_items

    results = match_order(
        order_res.items,
        price_items=price_res.items,
        stock_items=stock_res.items,
        partner_prices=partner_prices or None,
    )
    export_matches_to_excel(
        results,
        out_path,
        settings=ExportSettings(include_summary_sheet=True),
    )

    partner_keys = [f"partner_{i}" for i in range(1, MAX_PARTNERS + 1)]

    rows_out = []
    for r in results:
        oi = r.order_item
        row_dict: dict[str, object] = {
            "order_row": oi.source_row,
            "raw_code": oi.raw_code or "—",
            "raw_text": oi.raw_text or "—",
            "order_qty": oi.qty,
            "unit": oi.raw_unit or "—",
            "price": r.price,
            "stock_qty": r.stock_qty,
            "price_row": r.price_row,
            "stock_row": r.stock_row,
        }

        for p_key in partner_keys:
            pm = r.partner_matches.get(p_key)
            row_dict[f"{p_key}_found"] = pm.found if pm else False
            row_dict[f"{p_key}_price"] = pm.price if pm else None
            row_dict[f"{p_key}_row"] = pm.row if pm else None

        row_dict["status"] = r.status.value
        row_dict["comment"] = r.comment
        rows_out.append(row_dict)

    df_out = pd.DataFrame(rows_out)

    print(f"Позиций проверено: {len(df_out)}")
    if not df_out.empty:
        print("Статусы:", df_out["status"].value_counts().to_dict())
        print("С ценой из прайса:", int(df_out["price"].notna().sum()))
        print("С остатком со склада:", int(df_out["stock_qty"].notna().sum()))
        for p_key in partner_keys:
            if p_key in partner_prices:
                print(f"Найдено ({p_key}):", int(df_out[f"{p_key}_found"].sum()))
                print(f"С ценой ({p_key}):", int(df_out[f"{p_key}_price"].notna().sum()))
    print(f"Результат сохранён в: {out_path}")


if __name__ == "__main__":
    run_matcher_check(
        partner_1_path="агросеть.xls",
        partner_2_path="прайс ростов.xls",
        partner_3_path="",
    )