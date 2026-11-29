from __future__ import annotations

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pandas as pd

from loaders.agroset_price_loader import load_agroset_price


def run_agroset_check(
    agroset_path: str = "агросеть.xls",
    out_path: str = "agroset_loaded_preview.xlsx",
    sample_limit: int = 20,
) -> None:
    res = load_agroset_price(agroset_path)

    rows_out = []
    for it in res.items:
        codes_str = (
            "; ".join(
                f"{c.display} [key={c.normalized}, base={c.base}, suf={c.suffix or '-'}, alt={c.is_alternative}]"
                for c in it.codes
            )
            or "—"
        )
        rows_out.append({
            "sheet_name": it.sheet_name,
            "source_row": it.source_row,
            "section_name": it.section_name or "—",
            "raw_code": it.raw_code or "—",
            "raw_text": it.raw_text or "—",
            "price": it.price,
            "zero_or_missing_price": it.is_zero_or_missing_price,
            "codes": codes_str,
            "code_keys": ", ".join(it.all_code_keys) or "—",
            "exclusions": ", ".join(it.exclusion_flags) or "—",
            "directions": ", ".join(it.direction_flags) or "—",
            "warnings": ", ".join(it.warnings) or "—",
        })

    df_out = pd.DataFrame(rows_out)
    df_out.to_excel(out_path, index=False)

    print(f"Листов обработано: {res.sheets_processed}")
    print(f"Позиций загружено: {len(df_out)}, пропущено служебных строк: {len(res.skipped_rows)}")

    if not df_out.empty:
        no_code_df = df_out[df_out["codes"] == "—"]
        print(f"Строк с ценой (>0): {int((df_out['price'].fillna(0) > 0).sum())}")
        print(f"Строк без цены / с ценой 0: {int(df_out['zero_or_missing_price'].sum())}")
        print(f"Строк без извлечённого кода: {len(no_code_df)}")

        print(f"\n--- Первые {min(sample_limit, len(df_out))} загруженных позиций ---")
        preview_cols = ["source_row", "raw_code", "raw_text", "price", "codes"]
        print(df_out[preview_cols].head(sample_limit).to_string(index=False))

        if not no_code_df.empty:
            print(f"\n--- Строки без извлечённого кода (первые {min(15, len(no_code_df))}) ---")
            print(no_code_df[["source_row", "raw_code", "raw_text", "price"]].head(15).to_string(index=False))

    if res.skipped_rows:
        reasons = pd.Series([r[2] for r in res.skipped_rows]).value_counts().to_dict()
        print("\nПричины пропуска строк:", reasons)

    print(f"\nПолный предпросмотр сохранён в: {out_path}")


if __name__ == "__main__":
    run_agroset_check()