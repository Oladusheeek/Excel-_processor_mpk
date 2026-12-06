from __future__ import annotations

from core.parser import extract_codes_from_string, parse_row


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

    print("=" * 72)
    print("Прямой вызов extract_codes_from_string на Д30-1007399А:")
    print(extract_codes_from_string("Втулка Д30-1007399А", source_field="raw_text"))


if __name__ == "__main__":
    run_checks()