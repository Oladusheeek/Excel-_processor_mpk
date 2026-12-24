from __future__ import annotations

from pathlib import Path

import openpyxl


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
