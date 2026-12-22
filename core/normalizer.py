from __future__ import annotations

import math
import re
from typing import Any

# Визуально одинаковые буквы (гомоглифы) приводятся к единому алфавиту для сопоставления ключей
_HOMOGLYPHS = str.maketrans(
    {
        "А": "A",
        "В": "B",
        "С": "C",
        "Е": "E",
        "Н": "H",
        "К": "K",
        "М": "M",
        "О": "O",
        "Р": "P",
        "Т": "T",
        "Х": "X",
        "а": "a",
        "в": "b",
        "с": "c",
        "е": "e",
        "к": "k",
        "м": "m",
        "о": "o",
        "р": "p",
        "т": "t",
        "х": "x",
        "Ё": "E",
        "ё": "e",
    }
)

_EMPTY_STRINGS = {"", "-", "—", "–", "н/д", "нет", "none", "null", "nan"}
_JUNK_CHARS_RE = re.compile(r"[\u00a0\ufeff█■□]+")
_MULTI_SPACE_RE = re.compile(r"\s+")
_KEY_SEPARATORS_RE = re.compile(r"[\s\-._/]+")

_STRIPPED_CODE_PREFIXES: tuple[str, ...] = (
    "PCM",  # РСМ (после _HOMOGLYPHS и удаления разделителей)
    "ГCM",  # ГСМ
    "KЗK",  # КЗК
)
_HAS_DIGIT_RE = re.compile(r"\d")

_STRIPPED_CODE_SUFFIXES: tuple[str, ...] = (
    "TP",  # ТР (после _HOMOGLYPHS и удаления разделителей)
    "A",   # А
    "Б",   # Б
    "B",   # В
    "M",   # М
)
_MIN_SUFFIX_STEM_LEN = 2
# Срезает суффиксы ТР/А/Б/В/М при достаточной основе с цифрой
def _strip_known_code_suffixes(
    key: str,
    *,
    min_stem_len: int = _MIN_SUFFIX_STEM_LEN,
) -> str:
    """
    Срезает хвостовые каноничные суффиксы ТР / А / Б / В / М, если после них
    остаётся основа достаточной длины с хотя бы одной цифрой.
    """
    if not key:
        return ""

    current = key
    for suffix in _STRIPPED_CODE_SUFFIXES:
        if current.endswith(suffix) and len(current) > len(suffix):
            stem = current[: -len(suffix)]
            if len(stem) >= min_stem_len and _HAS_DIGIT_RE.search(stem):
                return stem
    return current

# Срезает префиксы РСМ/ГСМ/КЗК при непустом остатке с цифрой
def _strip_known_code_prefixes(key: str) -> str:
    """
    Срезает ведущие каноничные префиксы РСМ / ГСМ / КЗК, если после них
    остаётся непустой код с хотя бы одной цифрой.
    """
    if not key:
        return ""

    current = key
    for prefix in _STRIPPED_CODE_PREFIXES:
        if current.startswith(prefix):
            remainder = current[len(prefix) :]
            if remainder and _HAS_DIGIT_RE.search(remainder):
                return remainder
    return current

# Очищает строку/возвращает None для пустых значений
def clean_optional_str(value: Any) -> str | None:
    """Приводит значение ячейки к очищенной строке или возвращает None для пустых/заглушечных значений."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None

    text = _JUNK_CHARS_RE.sub(" ", str(value))
    text = _MULTI_SPACE_RE.sub(" ", text).strip()
    if not text or text.lower() in _EMPTY_STRINGS:
        return None
    return text


# Нормализует текст для сравнения наименований
def normalize_text(value: Any, *, lower: bool = True) -> str:
    """Нормализует текст для поиска и сравнения наименований."""
    cleaned = clean_optional_str(value)
    if not cleaned:
        return ""
    cleaned = cleaned.replace("ё", "е").replace("Ё", "Е")
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()
    return cleaned.lower() if lower else cleaned


# Формирует каноничный ключ каталожного кода
def canonical_code_key(
    code: Any,
    *,
    strip_prefixes: bool = True,
    strip_suffixes: bool = True,
) -> str:
    """
    Формирует каноничный ключ каталожного кода для сопоставления:
    - приводит к верхнему регистру;
    - унифицирует визуально одинаковые символы (гомоглифы);
    - убирает разделители (пробелы, дефисы, точки, подчёркивания, слэши);
    - при включённых флагах убирает префиксы (РСМ, ГСМ, КЗК) и суффиксы (А, Б, В, ТР, М).
    """
    cleaned = clean_optional_str(code)
    if not cleaned:
        return ""
    upper_mapped = cleaned.upper().translate(_HOMOGLYPHS)
    key = _KEY_SEPARATORS_RE.sub("", upper_mapped)
    if strip_prefixes:
        key = _strip_known_code_prefixes(key)
    if strip_suffixes:
        key = _strip_known_code_suffixes(key)
    return key


# Алиас canonical_code_key
def normalize_code_token(
    code: Any,
    *,
    strip_prefixes: bool = True,
    strip_suffixes: bool = True,
) -> str:
    """Совместимый алиас для получения нормализованного ключа кода."""
    return canonical_code_key(
        code,
        strip_prefixes=strip_prefixes,
        strip_suffixes=strip_suffixes,
    )


# Парсит число из строки/значения
def clean_number(value: Any) -> float | int | None:
    """
    Преобразует число или строку с числом (включая пробелы, запятые и 'шт.')
    в int или аккуратно округлённый float. Возвращает None, если число распознать нельзя.
    """
    if value is None or isinstance(value, bool):
        return None

    if isinstance(value, int):
        return value

    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        if abs(value - round(value)) < 1e-9:
            return int(round(value))
        return round(value, 6)

    cleaned = clean_optional_str(value)
    if not cleaned:
        return None

    # Убираем частые текстовые хвосты единиц измерения, если число записано в одной ячейке
    num_str = re.sub(r"(?i)\b(шт\.?|штук|компл\.?|комплект|кг|г|л|м)\b", "", cleaned)
    num_str = num_str.replace("\u00a0", " ").replace(" ", "").replace(",", ".")
    num_str = re.sub(r"[^0-9.+\-]", "", num_str)

    if not num_str or num_str in {"+", "-", ".", "-.", "+."}:
        return None

    try:
        parsed = float(num_str)
    except ValueError:
        return None

    if math.isnan(parsed) or math.isinf(parsed):
        return None
    if abs(parsed - round(parsed)) < 1e-9:
        return int(round(parsed))
    return round(parsed, 6)