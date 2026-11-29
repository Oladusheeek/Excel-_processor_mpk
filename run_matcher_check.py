from __future__ import annotations

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pandas as pd

from core.matcher import match_order
from loaders.agroset_price_loader import load_agroset_price
from loaders.order_loader import load_order
from loaders.price_loader import load_price_list
from loaders.stock_loader import load_stock


def run_matcher_check(
    order_path: str = "ГСМ 2027 заявка.xlsx",
    price_path: str = "price.xlsx",
    stock_path: str = "СКЛАД МПК 01.11.26.xlsx",
    agroset_path: str = "агросеть.xls",
    target_date: str | None = None,
    out_path: str = "matched_with_agroset.xlsx",
) -> None:
    order_res = load_order(order_path)
    price_res = load_price_list(price_path)
    stock_res = load_stock(stock_path, target_date=target_date, include_tooling=False)

    agroset_items = None
    if agroset_path and str(agroset_path).strip():
        agroset_res = load_agroset_price(agroset_path)
        agroset_items = agroset_res.items

    results = match_order(
        order_res.items,
        price_items=price_res.items,
        stock_items=stock_res.items,
        agroset_items=agroset_items,
    )

    rows_out = []
    for r in results:
        oi = r.order_item
        rows_out.append({
            "order_row": oi.source_row,
            "raw_code": oi.raw_code or "—",
            "raw_text": oi.raw_text or "—",
            "order_qty": oi.qty,
            "unit": oi.raw_unit or "—",
            "price": r.price,
            "stock_qty": r.stock_qty,
            "price_row": r.price_row,
            "stock_row": r.stock_row,
            "agroset_found": r.agroset_found,
            "agroset_price": r.agroset_price,
            "agroset_row": r.agroset_row,
            "status": r.status.value,
            "comment": r.comment,
        })

    df_out = pd.DataFrame(rows_out)
    df_out.to_excel(out_path, index=False)

    print(f"Позиций проверено: {len(df_out)}")
    if not df_out.empty:
        print("Статусы:", df_out["status"].value_counts().to_dict())
        print("С ценой из прайса:", int(df_out["price"].notna().sum()))
        print("С остатком со склада:", int(df_out["stock_qty"].notna().sum()))
        if agroset_items is not None:
            print("Найдено в прайсе партнёра (Агросеть):", int(df_out["agroset_found"].sum()))
            print("С ценой из прайса партнёра:", int(df_out["agroset_price"].notna().sum()))
    print(f"Результат сохранён в: {out_path}")


if __name__ == "__main__":
    run_matcher_check(
    )