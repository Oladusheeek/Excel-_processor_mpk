"""Pure helpers for catalog-code keys and variant generation.

These functions operate only on code strings/keys (via core.normalizer) and do not
depend on OrderItem, matching context, or the selection flow.
"""

from __future__ import annotations

import re

from core.normalizer import canonical_code_key

_SUFFIX_TAIL_RE = re.compile(r"(?:-\d{1,3}|[А-ЯЁA-Z]{1,2})$", re.IGNORECASE)
_TRAILING_MOD_RE = re.compile(r"(?:[А-ЯЁA-Z]{1,3}|\d{1,2})+$", re.IGNORECASE)
_LEADING_LETTERS_RE = re.compile(r"^[А-ЯЁA-Z]+", re.IGNORECASE)
_LETTER_BLOCKS_RE = re.compile(r"[А-ЯЁA-Z]+", re.IGNORECASE)
_DIGITS_ONLY_RE = re.compile(r"^\d+$")
_MIN_PURE_DIGITS_LEN = 5


def _code_key(raw_or_norm: str | None) -> str:
    return canonical_code_key(raw_or_norm)


def _split_canonical_base_suffix(code_key: str) -> tuple[str, str]:
    """Разделяет каноничный ключ кода на базовую часть и хвостовой суффикс (если он выделяется)."""
    if not code_key:
        return "", ""
    m = _SUFFIX_TAIL_RE.search(code_key)
    if not m:
        return code_key, ""
    base = code_key[: m.start()]
    suffix = m.group(0)
    if len(base) < 4:
        return code_key, ""
    return base, suffix


def _code_stem_for_suffix_match(code_key: str) -> tuple[str, str]:
    """Выделяет стержень кода и хвостовой суффикс."""
    if not code_key:
        return "", ""
    m = _TRAILING_MOD_RE.search(code_key)
    if not m:
        return code_key, ""
    stem = code_key[: m.start()]
    suffix = m.group(0)
    if len(stem) < 4 or not re.search(r"\d", stem):
        return code_key, ""
    return stem, suffix


def _is_usable_variant(key: str, exact_key: str) -> bool:
    if not key or key == exact_key:
        return False
    if not re.search(r"\d", key):
        return False
    if _DIGITS_ONLY_RE.fullmatch(key) and len(key) < _MIN_PURE_DIGITS_LEN:
        return False
    return len(key) >= 4


def _build_code_variants(
    code_key: str,
    *,
    explicit_base: str | None = None,
    explicit_suffix: str | None = None,
) -> list[str]:
    """
    Строит упорядоченный список производных ключей от каноничного кода.
    Например, для 'РСМ10101010Б' вернёт варианты с обрезкой суффикса,
    буквенных префиксов / комбинаций букв и цифровой части ('10101010').
    """
    if not code_key:
        return []

    raw_variants: list[str] = []

    # 1. Явная база / суффикс и стандартные хвосты
    if explicit_base:
        eb = _code_key(explicit_base)
        if eb:
            raw_variants.append(eb)
    if explicit_suffix:
        es = _code_key(explicit_suffix)
        if es and code_key.endswith(es):
            raw_variants.append(code_key[: -len(es)])

    c_base, _ = _split_canonical_base_suffix(code_key)
    if c_base:
        raw_variants.append(c_base)

    c_stem, _ = _code_stem_for_suffix_match(code_key)
    if c_stem:
        raw_variants.append(c_stem)

    # 2. Снятие ведущих буквенных префиксов (в т.ч. покомпонентно при нескольких буквенных блоках)
    lead_m = _LEADING_LETTERS_RE.match(code_key)
    if lead_m and lead_m.end() < len(code_key):
        without_lead = code_key[lead_m.end() :]
        raw_variants.append(without_lead)

        w_base, _ = _split_canonical_base_suffix(without_lead)
        if w_base:
            raw_variants.append(w_base)

        w_stem, _ = _code_stem_for_suffix_match(without_lead)
        if w_stem:
            raw_variants.append(w_stem)

    # 3. Комбинации удаления буквенных блоков (сначала префиксные, затем суффиксные/все буквы)
    letter_spans = [(m.start(), m.end()) for m in _LETTER_BLOCKS_RE.finditer(code_key)]
    if letter_spans:
        # Удаляем каждый буквенный блок по отдельности
        for s_idx, e_idx in letter_spans:
            removed_one = code_key[:s_idx] + code_key[e_idx:]
            raw_variants.append(removed_one)

        # Накопительное удаление буквенных блоков слева направо
        accum_left = code_key
        offset = 0
        for s_idx, e_idx in letter_spans:
            adj_s = s_idx - offset
            adj_e = e_idx - offset
            accum_left = accum_left[:adj_s] + accum_left[adj_e:]
            offset += e_idx - s_idx
            raw_variants.append(accum_left)

        # Полное удаление всех букв (остаются только цифры и разделители)
        all_letters_stripped = _LETTER_BLOCKS_RE.sub("", code_key)
        raw_variants.append(all_letters_stripped)

        # Строго только цифры
        digits_only = re.sub(r"\D+", "", code_key)
        raw_variants.append(digits_only)

    seen: set[str] = set()
    result: list[str] = []
    for cand in raw_variants:
        ck = _code_key(cand)
        if ck in seen or not _is_usable_variant(ck, code_key):
            continue
        seen.add(ck)
        result.append(ck)

    return result
