from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from tests.helpers import make_xlsx
from loaders.order_loader import load_order
from loaders.price_loader import load_price_list
from loaders.stock_loader import load_stock


def test_price_loader_basic_and_sections():
    with tempfile.TemporaryDirectory() as td:
        path = make_xlsx(
            Path(td) / "price.xlsx",
            {
                "Прайс": [
                    ["Наименование", "Артикул", "Цена"],
                    ["Вал 10.01.39.601 ротора", "10.01.39.601", 100],
                    ["Итого", None, None],
                    ["ГРУППА А", None, None],
                    ["Вал 10.01.54.602А верхний", "10.01.54.602А", 200],
                ],
                "НОВИНКИ": [
                    ["Наименование", "Артикул", "Цена"],
                    ["Новинка 142.03.00.601", "142.03.00.601", 300],
                ],
                "ИЗГОТОВЛЕНИЕ НА ЗАКАЗ": [
                    ["Наименование", "Артикул", "Цена"],
                    ["Под заказ 142.03.00.612", "142.03.00.612", None],
                ],
            },
        )
        res = load_price_list(path)
        assert len(res.main_items) == 2
        assert len(res.novelty_items) == 1
        assert len(res.made_to_order_items) == 1
        assert res.main_items[1].section_name == "ГРУППА А"
        assert res.main_items[0].price == 100
        assert res.made_to_order_items[0].has_price_column is False
        assert any(c.normalized == "100139601" for c in res.main_items[0].codes)


def test_order_loader_sections_and_codes():
    with tempfile.TemporaryDirectory() as td:
        path = make_xlsx(
            Path(td) / "order.xlsx",
            {
                "Заявка": [
                    ["Наименование", "Артикул", "Количество"],
                    ["Болт карданный Т-150(СМД-60) 125.36.113-1А", None, 5],
                    ["РАЗДЕЛ 1", None, None],
                    ["Вал 152.03.00.612 ACROS 590 Plus (142.03.00.647)", None, 2],
                ],
            },
        )
        res = load_order(path)
        assert len(res.items) == 2
        assert res.items[1].section_name == "РАЗДЕЛ 1"
        assert any(c.normalized == "1520300612" for c in res.items[1].codes)
        # stop-code СМД-60 must not leak as a separate code
        norms = [c.normalized for c in res.items[0].codes]
        assert not any(n.startswith("СМД") for n in norms)


def test_stock_loader_balance_and_sections():
    with tempfile.TemporaryDirectory() as td:
        path = make_xlsx(
            Path(td) / "stock.xlsx",
            {
                "Склад": [
                    ["Наименование", "Артикул", "Количество"],
                    ["Вал 10.01.39.601", "10.01.39.601", 7],
                    ["ГРУППА", None, None],
                    ["Вал 142.03.00.601", "142.03.00.601", 3],
                ],
            },
        )
        res = load_stock(path)
        assert len(res.items) == 2
        assert res.items[1].section_name == "ГРУППА"
        assert res.items[0].qty == 7
        assert any(c.normalized == "100139601" for c in res.items[0].codes)


def test_stock_loader_skips_tooling_by_default():
    with tempfile.TemporaryDirectory() as td:
        path = make_xlsx(
            Path(td) / "stock.xlsx",
            {
                "Склад": [["Наименование", "Артикул", "Количество"], ["Вал 10.01.39.601", "10.01.39.601", 7]],
                "Оснастка": [["Наименование", "Артикул", "Количество"], ["Штамп X", None, 1]],
            },
        )
        res = load_stock(path, include_tooling=False)
        assert "Оснастка" in dict(res.skipped_sheets) or len(res.items) == 1
        assert len(res.items) == 1


def test_price_loader_made_to_order_no_price_column():
    with tempfile.TemporaryDirectory() as td:
        path = make_xlsx(
            Path(td) / "price.xlsx",
            {
                "ИЗГОТОВЛЕНИЕ НА ЗАКАЗ": [
                    ["Наименование", "Артикул"],
                    ["Под заказ 142.03.00.612", "142.03.00.612"],
                ],
            },
        )
        res = load_price_list(path)
        assert len(res.made_to_order_items) == 1
        assert res.made_to_order_items[0].has_price_column is False
        assert res.made_to_order_items[0].price is None
