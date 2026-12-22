from __future__ import annotations

from core.parser import extract_codes_from_string, parse_row, _prepare_text_for_code_scan


CASES: list[tuple[str, str | None]] = [
    ("Втулка Д30-1007399А", None),
    ("Втулка направляющая Д30-1007399А", None),
    ("Д30-1007399А", "Д30-1007399А"),
    ("Болт карданный Т-150(СМД-60) короткий L-40mm 125.36.113-1А", None),
    ("Болт карданный СМД-18 L-50mm 125.36.113-1А", None),
    ("втулка 1502004", None),
    ("втулка 1507001", None),
    ("глазок 1502003", None),
    ("глазок 3518050-10004", None),
    ("Глазок пальца шнека 86632613", None),
    ("вал 3518050-18310(агросеть)", None),
    ("Редуктор конический РМПК-2.127.1-3.4.000 БАНДИОЛИ", None),
    ("Шкив 2-х ручейный чугун", "ПУН 10.014"),
    ("Диск РСМ-10.01.15.102В/ 10.01.15.102Г", None),
    ("вариатор кзк 0123000/10.01.18.060б", None),
    ("Шкив заднего контрпривода 4-х руч. в сборе Вектор, Дон 10.14.00.130А", None),
    ("Шкив натяжной 1-руч. для ремня 5НВ в сборе Акрос, РСМ-1401,РСМ-161, Вектор 101.01.10.210", None),
    ("Решето верхнее Вектор 101.01.06.030", None),
    ("Крюк наклонной камеры ДОН, Вектор 3518060-16426 (до 2006 года выпуска)", None),
    ("Блок пружин (на 9м. жатку) Акрос, Вектор, Дон 142.03.00.340", None),
    ("3518050-18460Б-01", None),
    ("3518050-18460-01ТР", None),
    ("ТА 087.016.100.000", None),
    ("РСМ-10.27.02.404", None),
    ("10.27.02.404ТР", None),
    ("артикул - 10.27.02.404ТР для комбайна", None),
    ("Шкив ПУН 00.460", None),
    ("КЗК-10-0107070-01 абоба КЗК-0290417 жесть КЗК-0219604", None),
    ("Крышка А54-43758 корпуса подшипника Н.027.103 Нива, Енисей, Дон, Вектор, Акрос,", None),
    ("Н027.103", None),
    ("Корпус подшипника Н.027.103 / КЗР 0101105", None),
    ("КЗК 0216030Б", None),
]


def run_checks() -> None:
    for idx, (raw_text, raw_code) in enumerate(CASES):
        row = parse_row(
            row_index=idx,
            source_row=idx + 1,
            raw_text=raw_text,
            raw_code=raw_code,
        )
        print("=" * 72)
        print(f"TEXT : {raw_text}")
        if raw_code is not None:
            print(f"CODE : {raw_code}")
        print("short:", [(c.display, c.normalized, c.is_alternative) for c in row.codes])
        print("keys :", [c.normalized for c in row.codes])
        for c in row.codes:
            print(
                f"  detail -> raw={c.raw!r} | display={c.display!r} | "
                f"norm={c.normalized!r} | base={c.base!r} | suf={c.suffix!r} | "
                f"src={c.source_field} | alt={c.is_alternative}"
            )
        if row.warnings:
            print("WARN :", row.warnings)



if __name__ == "__main__":
    run_checks()