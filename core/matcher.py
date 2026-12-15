from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher
import re
from typing import Iterable

from config import (
    CommentTemplates,
    DEFAULT_SETTINGS,
    MatcherSettings,
    RowStatus,
    find_conflicting_directions,
)
from core.normalizer import canonical_code_key, normalize_text
from loaders.base import ReferenceItem
from loaders.order_loader import OrderItem

try:
    from rapidfuzz import fuzz  # type: ignore

    _HAS_RAPIDFUZZ = True
except ImportError:  # pragma: no cover
    fuzz = None
    _HAS_RAPIDFUZZ = False


_EXCLUSION_TITLES: dict[str, str] = {
    "литье": "Литьё",
    "поковка": "Поковка",
    "заготовка": "Заготовка",
    "полуфабрикат": "Полуфабрикат",
    "оснастка": "Оснастка",
}

_SUFFIX_TAIL_RE = re.compile(r"(?:-\d{1,3}|[А-ЯЁA-Z]{1,2})$", re.IGNORECASE)
_TRAILING_MOD_RE = re.compile(r"(?:[А-ЯЁA-Z]{1,3}|\d{1,2})+$", re.IGNORECASE)
_LEADING_LETTERS_RE = re.compile(r"^[А-ЯЁA-Z]+", re.IGNORECASE)
_LETTER_BLOCKS_RE = re.compile(r"[А-ЯЁA-Z]+", re.IGNORECASE)
_DIGITS_ONLY_RE = re.compile(r"^\d+$")
_MIN_PURE_DIGITS_LEN = 5

MAX_PARTNERS = 3


@dataclass
class MatchCandidate:
    item: ReferenceItem
    matched_code: str | None
    match_kind: str  # "exact" | "variant" | "fuzzy"
    score: float
    is_alternative_code: bool = False
    matched_variant_key: str | None = None


@dataclass
class PartnerMatchResult:
    """Результат проверки позиции по одному прайсу партнёра."""

    partner_key: str
    partner_slot: int | None = None
    partner_name: str | None = None
    found: bool = False
    price: float | int | None = None
    row: int | None = None
    sheet: str | None = None
    match_kind: str | None = None
    candidates: list[MatchCandidate] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    comment_hints: list[str] = field(default_factory=list)
    comment: str = ""
    per_code_prices: dict[str, float | int | None] = field(default_factory=dict)
    per_code_rows: dict[str, int | None] = field(default_factory=dict)


@dataclass
class MatchResult:
    """Итог проверки одной позиции заявки по прайсу, складу, партнёрам (до 3) и (опционально) плану производства."""

    order_item: OrderItem
    status: RowStatus
    comment: str

    price: float | int | None = None
    price_row: int | None = None
    price_sheet: str | None = None
    price_match_kind: str | None = None

    stock_qty: float | int | None = None
    stock_row: int | None = None
    stock_sheet: str | None = None
    stock_match_kind: str | None = None

    partner_matches: dict[str, PartnerMatchResult] = field(default_factory=dict)

    prod_plan_qty: float | int | None = None
    prod_plan_row: int | None = None

    price_candidates: list[MatchCandidate] = field(default_factory=list)
    stock_candidates: list[MatchCandidate] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    per_code_prices: dict[str, float | int | None] = field(default_factory=dict)
    per_code_stock: dict[str, float | int | None] = field(default_factory=dict)
    per_code_price_rows: dict[str, int | None] = field(default_factory=dict)
    per_code_stock_rows: dict[str, int | None] = field(default_factory=dict)


def _clamp_pct(score: float) -> float:
    return float(max(0, min(100, int(round(score)))))


def _format_pct(score: float) -> int:
    return int(max(0, min(100, round(score))))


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


def _ordered_unique_order_codes(
    order_item: OrderItem,
    ctx: _RunMatchContext,
) -> list[tuple[str, object]]:
    """Возвращает упорядоченный список (метка_кода, объект_кода) без дублей по ключу."""
    seen_keys: set[str] = set()
    unique_items: list[tuple[str, object]] = []
    for oc, ok, _ in ctx.get_order_code_entries(order_item):
        if ok in seen_keys:
            continue
        label = str(getattr(oc, "display", None) or getattr(oc, "normalized", None) or ok).strip()
        if not label:
            continue
        seen_keys.add(ok)
        unique_items.append((label, oc))
    return unique_items


def _single_code_order_view(order_item: OrderItem, single_code: object) -> OrderItem:
    """Лёгкий объект позиции заявки с одним конкретным кодом для независимого поиска."""
    solo = OrderItem(
        sheet_name=order_item.sheet_name,
        source_row=order_item.source_row,
        raw_text=order_item.raw_text,
        raw_code=order_item.raw_code,
        raw_qty=order_item.raw_qty,
        raw_unit=order_item.raw_unit,
        raw_note=order_item.raw_note,
        norm_text=order_item.norm_text,
        qty=order_item.qty,
        section_name=order_item.section_name,
        codes=[single_code],  # type: ignore[list-item]
        exclusion_flags=list(order_item.exclusion_flags),
        direction_flags=list(order_item.direction_flags),
        note_flags=list(order_item.note_flags),
        warnings=list(order_item.warnings),
        headers=list(order_item.headers),
        raw_cells=list(order_item.raw_cells),
    )
    object.__setattr__(solo, "_is_solo_view", True)
    return solo


def _compute_per_code_values(
    order_item: OrderItem,
    *,
    price_items: list[ReferenceItem],
    stock_items: list[ReferenceItem],
    partner_prices: dict[str, list[ReferenceItem]] | None,
    settings: MatcherSettings,
    ctx: _RunMatchContext,
) -> tuple[
    dict[str, float | int | None],
    dict[str, float | int | None],
    dict[str, dict[str, float | int | None]],
    dict[str, int | None],
    dict[str, int | None],
    dict[str, dict[str, int | None]],
]:
    """Считает цену, остаток, цены партнёров и номера строк отдельно по каждому уникальному коду."""
    unique_codes = _ordered_unique_order_codes(order_item, ctx)
    per_code_prices: dict[str, float | int | None] = {}
    per_code_stock: dict[str, float | int | None] = {}
    per_code_partners: dict[str, dict[str, float | int | None]] = {}
    per_code_price_rows: dict[str, int | None] = {}
    per_code_stock_rows: dict[str, int | None] = {}
    per_code_partner_rows: dict[str, dict[str, int | None]] = {}

    if len(unique_codes) <= 1:
        return (
            per_code_prices,
            per_code_stock,
            per_code_partners,
            per_code_price_rows,
            per_code_stock_rows,
            per_code_partner_rows,
        )

    active_partners = list(partner_prices.items())[:MAX_PARTNERS] if partner_prices else []
    for p_key, _ in active_partners:
        per_code_partners[p_key] = {}
        per_code_partner_rows[p_key] = {}

    for label, oc in unique_codes:
        solo_item = _single_code_order_view(order_item, oc)

        _, solo_price, solo_p_row, _, _, _, _ = _select_price_match(
            solo_item, price_items, settings, ctx
        )
        _, solo_stock, solo_s_row, _, _, _, _ = _select_stock_match(
            solo_item, stock_items, settings, ctx
        )

        per_code_prices[label] = solo_price
        per_code_stock[label] = solo_stock
        per_code_price_rows[label] = solo_p_row
        per_code_stock_rows[label] = solo_s_row

        for idx, (p_key, p_items) in enumerate(active_partners, start=1):
            pm_solo = _select_partner_match(
                solo_item,
                p_items,
                partner_key=p_key,
                partner_slot=idx,
                partner_name=None,
                settings=settings,
                ctx=ctx,
            )
            per_code_partners[p_key][label] = pm_solo.price
            per_code_partner_rows[p_key][label] = pm_solo.row

    return (
        per_code_prices,
        per_code_stock,
        per_code_partners,
        per_code_price_rows,
        per_code_stock_rows,
        per_code_partner_rows,
    )

@dataclass
class _IndexedRefList:
    exact_map: dict[str, list[tuple[ReferenceItem, str]]]
    variant_map: dict[str, list[tuple[ReferenceItem, str, str]]]


class _RunMatchContext:
    """Кэш производных кодов и индексов справочников на один запуск сверки."""

    def __init__(self) -> None:
        self._code_variants_cache: dict[tuple[str, str, str], list[str]] = {}
        self._order_codes_cache: dict[int, list[tuple[object, str, list[str]]]] = {}
        self._ref_index_cache: dict[int, _IndexedRefList] = {}

    def get_variants(
        self,
        exact_key: str,
        explicit_base: str | None = None,
        explicit_suffix: str | None = None,
    ) -> list[str]:
        cache_key = (exact_key, explicit_base or "", explicit_suffix or "")
        cached = self._code_variants_cache.get(cache_key)
        if cached is not None:
            return cached
        built = _build_code_variants(
            exact_key,
            explicit_base=explicit_base,
            explicit_suffix=explicit_suffix,
        )
        self._code_variants_cache[cache_key] = built
        return built

    def get_order_code_entries(self, order_item: OrderItem, *, use_cache: bool = True, ) -> list[tuple[object, str, list[str]]]:
        effective_cache = use_cache and not getattr(order_item, "_is_solo_view", False)
        oid = id(order_item)
        if effective_cache:
            cached = self._order_codes_cache.get(oid)
            if cached is not None:
                return cached

        ordered_codes = sorted(
            order_item.codes,
            key=lambda c: (1 if c.is_alternative else 0),
        )
        entries: list[tuple[object, str, list[str]]] = []
        for oc in ordered_codes:
            ok = _code_key(oc.normalized or oc.display)
            if not ok:
                continue
            variants = self.get_variants(ok, oc.base, oc.suffix)
            entries.append((oc, ok, variants))

        if effective_cache:
            self._order_codes_cache[oid] = entries
        return entries

    def get_ref_index(self, ref_items: list[ReferenceItem]) -> _IndexedRefList:
            rid = id(ref_items)
            cached = self._ref_index_cache.get(rid)
            if cached is not None:
                return cached

            exact_map: dict[str, list[tuple[ReferenceItem, str]]] = {}
            variant_map: dict[str, list[tuple[ReferenceItem, str, str]]] = {}

            for ref in ref_items:
                for c in ref.codes:
                    rk = _code_key(c.normalized or c.display)
                    if not rk:
                        continue
                    exact_map.setdefault(rk, []).append((ref, c.display))

                    for v_key in self.get_variants(rk, c.base, c.suffix):
                        variant_map.setdefault(v_key, []).append((ref, c.display, v_key))

            indexed = _IndexedRefList(exact_map=exact_map, variant_map=variant_map)
            self._ref_index_cache[rid] = indexed
            return indexed


def _similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if _HAS_RAPIDFUZZ and fuzz is not None:
        return _clamp_pct(float(fuzz.token_set_ratio(a, b)))
    return _clamp_pct(float(SequenceMatcher(None, a, b).ratio() * 100.0))


def _code_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    ka, kb = _code_key(a), _code_key(b)
    if not ka or not kb:
        return 0.0
    if _HAS_RAPIDFUZZ and fuzz is not None:
        return _clamp_pct(float(fuzz.ratio(ka, kb)))
    return _clamp_pct(float(SequenceMatcher(None, ka, kb).ratio() * 100.0))


def _has_exclusion(item: ReferenceItem) -> bool:
    return bool(item.exclusion_flags)


def _format_rows(items: Iterable[ReferenceItem]) -> str:
    rows = sorted({str(it.source_row) for it in items if it.source_row is not None})
    return ", ".join(rows)


def _format_fuzzy_candidates(candidates: list[MatchCandidate]) -> str:
    labels = [
        f"{c.matched_code or (c.item.raw_text or '')[:35]} (стр. {c.item.source_row}, {_format_pct(c.score)}%)"
        for c in candidates
    ]
    return "; ".join(labels)


def _find_exact_matches(
    order_item: OrderItem,
    ref_items: list[ReferenceItem],
    ctx: _RunMatchContext,
) -> list[MatchCandidate]:
    """Ищет точные совпадения по полному каноничному ключу кода: сначала основные, затем альтернативные."""
    if not order_item.codes or not ref_items:
        return []

    ref_idx = ctx.get_ref_index(ref_items)
    found: list[MatchCandidate] = []
    seen_ref_ids: set[int] = set()

    for oc, ok, _ in ctx.get_order_code_entries(order_item):
        hits = ref_idx.exact_map.get(ok, [])
        for ref, disp in hits:
            if id(ref) in seen_ref_ids:
                continue
            seen_ref_ids.add(id(ref))
            found.append(
                MatchCandidate(
                    item=ref,
                    matched_code=disp,
                    match_kind="exact",
                    score=100.0,
                    is_alternative_code=bool(getattr(oc, "is_alternative", False)),
                    matched_variant_key=ok,
                )
            )
        if found and not getattr(oc, "is_alternative", False):
            break

    return found


def _find_variant_matches(
    order_item: OrderItem,
    ref_items: list[ReferenceItem],
    ctx: _RunMatchContext,
) -> list[MatchCandidate]:
    """
    Ищет совпадения по производным ключам (снятие префиксов, суффиксов, буквенных блоков и цифр),
    когда точного совпадения по полному каноничному коду нет.
    """
    if not order_item.codes or not ref_items:
        return []

    ref_idx = ctx.get_ref_index(ref_items)
    found: list[MatchCandidate] = []
    seen_ref_ids: set[int] = set()

    for oc, ok, order_variants in ctx.get_order_code_entries(order_item):
        # Сначала пробуем производные коды заявки против производных ключей справочника
        for v_key in order_variants:
            for ref, disp, _ in ref_idx.variant_map.get(v_key, []):
                if id(ref) in seen_ref_ids:
                    continue
                seen_ref_ids.add(id(ref))
                found.append(
                    MatchCandidate(
                        item=ref,
                        matched_code=disp,
                        match_kind="variant",
                        score=92.0,
                        is_alternative_code=bool(getattr(oc, "is_alternative", False)),
                        matched_variant_key=v_key,
                    )
                )

            # И против точного ключа справочника (если в справочнике код уже без префикса/суффикса)
            for ref, disp in ref_idx.exact_map.get(v_key, []):
                if id(ref) in seen_ref_ids:
                    continue
                seen_ref_ids.add(id(ref))
                found.append(
                    MatchCandidate(
                        item=ref,
                        matched_code=disp,
                        match_kind="variant",
                        score=92.0,
                        is_alternative_code=bool(getattr(oc, "is_alternative", False)),
                        matched_variant_key=v_key,
                    )
                )

        # Также проверяем исходный ключ заявки против производных ключей справочника
        for ref, disp, ref_v_key in ref_idx.variant_map.get(ok, []):
            if id(ref) in seen_ref_ids:
                continue
            seen_ref_ids.add(id(ref))
            found.append(
                MatchCandidate(
                    item=ref,
                    matched_code=disp,
                    match_kind="variant",
                    score=92.0,
                    is_alternative_code=bool(getattr(oc, "is_alternative", False)),
                    matched_variant_key=ref_v_key,
                )
            )

        if found and not getattr(oc, "is_alternative", False):
            break

    return found


def _find_fuzzy_matches(
    order_item: OrderItem,
    ref_items: list[ReferenceItem],
    settings: MatcherSettings,
) -> list[MatchCandidate]:
    """Нечёткий поиск по каноничным ключам кодов и наименованиям."""
    if not ref_items:
        return []

    order_codes_keys = [_code_key(c.normalized or c.display) for c in order_item.codes]
    order_codes_keys = [k for k in order_codes_keys if k]
    order_norm_text = order_item.norm_text or normalize_text(order_item.raw_text, lower=True)

    scored: list[tuple[float, MatchCandidate]] = []
    for ref in ref_items:
        best_score = 0.0
        best_code: str | None = None

        if order_codes_keys and ref.codes:
            for ok in order_codes_keys:
                for rc in ref.codes:
                    rk = _code_key(rc.normalized or rc.display)
                    if not rk:
                        continue
                    s = _code_similarity(ok, rk)
                    if s > best_score:
                        best_score = s
                        best_code = rc.display

        if best_score < settings.fuzzy_code_min_score and order_norm_text and ref.norm_text:
            name_score = _similarity(order_norm_text, ref.norm_text)
            if name_score >= settings.fuzzy_name_min_score and name_score > best_score:
                best_score = name_score
                best_code = ref.codes[0].display if ref.codes else None

        threshold = (
            settings.fuzzy_code_min_score if best_code else settings.fuzzy_name_min_score
        )
        if best_score >= threshold:
            clamped = _clamp_pct(best_score)
            scored.append(
                (
                    clamped,
                    MatchCandidate(
                        item=ref,
                        matched_code=best_code,
                        match_kind="fuzzy",
                        score=clamped,
                        is_alternative_code=False,
                    ),
                )
            )

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [cand for _, cand in scored[: settings.max_fuzzy_candidates]]


def _select_price_match(
    order_item: OrderItem,
    price_items: list[ReferenceItem],
    settings: MatcherSettings,
    ctx: _RunMatchContext,
) -> tuple[
    list[MatchCandidate],
    float | int | None,
    int | None,
    str | None,
    str | None,
    list[str],
    list[str],
]:
    messages: list[str] = []
    flags: list[str] = []

    main_items = [it for it in price_items if not it.is_made_to_order and not it.is_novelty]
    novelty_items = [it for it in price_items if it.is_novelty]
    made_to_order_items = [it for it in price_items if it.is_made_to_order]
    other_items = [
        it
        for it in price_items
        if it not in main_items and it not in novelty_items and it not in made_to_order_items
    ]

    exact = _find_exact_matches(order_item, main_items, ctx)
    if exact:
        candidates = exact
        match_kind = "exact"
    else:
        fallback_exact_pool = novelty_items + other_items + made_to_order_items
        exact_secondary = _find_exact_matches(order_item, fallback_exact_pool, ctx)
        if exact_secondary:
            candidates = exact_secondary
            match_kind = "exact"
        else:
            non_mto_items = main_items + novelty_items + other_items
            var_hits = _find_variant_matches(order_item, non_mto_items, ctx)
            if not var_hits and made_to_order_items:
                var_hits = _find_variant_matches(order_item, made_to_order_items, ctx)

            if var_hits:
                candidates = var_hits
                match_kind = "variant"
            else:
                fuzzy_hits = _find_fuzzy_matches(order_item, non_mto_items, settings)
                if not fuzzy_hits and made_to_order_items:
                    fuzzy_hits = _find_fuzzy_matches(order_item, made_to_order_items, settings)

                messages.append(CommentTemplates.NO_PRICE_MATCH)
                if fuzzy_hits:
                    messages.append(
                        CommentTemplates.FUZZY_CANDIDATES_PRICE.format(
                            candidates=_format_fuzzy_candidates(fuzzy_hits)
                        )
                    )
                    flags.append("price_fuzzy_only")
                    return fuzzy_hits, None, None, None, "fuzzy", messages, flags

                flags.append("price_not_found")
                return [], None, None, None, None, messages, flags

    primary = candidates[0].item
    price_row = primary.source_row
    price_sheet = primary.sheet_name
    matched_code_str = candidates[0].matched_code or (primary.raw_code or primary.raw_text or "")

    if match_kind != "exact":
        flags.append("price_variant_mismatch")
        price_hint = (
            f"цена {primary.price}"
            if primary.price is not None and primary.price != 0
            else "цена не указана или равна 0"
        )
        messages.append(
            f"Прайс: неточное совпадение (по префиксу/суффиксу), найден код {matched_code_str} (стр. {price_row}, {price_hint})."
        )

    for cand in candidates:
        conflicts = find_conflicting_directions(order_item.direction_flags, cand.item.direction_flags)
        for ord_d, ref_d in conflicts:
            flags.append("price_direction_conflict")
            messages.append(
                CommentTemplates.DIRECTION_CONFLICT_PRICE.format(
                    ord_dir=ord_d,
                    ref_dir=ref_d,
                    row=cand.item.source_row,
                )
            )

    for cand in candidates:
        if _has_exclusion(cand.item):
            ex_key = cand.item.exclusion_flags[0]
            flags.append(f"price_exclusion_{ex_key}")
            messages.append(
                CommentTemplates.EXCLUDED_PRICE_ITEM.format(
                    kind_title=_EXCLUSION_TITLES.get(ex_key, ex_key),
                    row=cand.item.source_row,
                )
            )

    if len(candidates) > 1:
        rows_str = _format_rows(c.item for c in candidates)
        prices = {c.item.price for c in candidates if c.item.price is not None}
        if len(prices) == 1:
            flags.append("price_dup_same_price")
            messages.append(CommentTemplates.DUPLICATE_PRICE_SAME_PRICE.format(rows=rows_str))
        elif len(prices) > 1:
            flags.append("price_dup_diff_price")
            messages.append(CommentTemplates.DUPLICATE_PRICE_DIFF_PRICE.format(rows=rows_str))

    # Неточное совпадение не пишем в колонку цены
    if match_kind != "exact":
        return candidates, None, price_row, price_sheet, match_kind, messages, flags

    if primary.is_made_to_order or not primary.has_price_column:
        flags.append("price_made_to_order")
        messages.append(CommentTemplates.MADE_TO_ORDER_SHEET)
        return candidates, None, price_row, price_sheet, match_kind, messages, flags

    if primary.is_novelty:
        flags.append("price_novelty")
        messages.append(CommentTemplates.NOVELTY_SHEET)

    if primary.price is None or primary.price == 0:
        if settings.treat_zero_price_as_unconfirmed:
            flags.append("price_zero_or_missing")
            messages.append(CommentTemplates.ZERO_OR_MISSING_PRICE)
            return candidates, None, price_row, price_sheet, match_kind, messages, flags

    return candidates, primary.price, price_row, price_sheet, match_kind, messages, flags


def _format_partner_fuzzy_candidates(candidates: list[MatchCandidate]) -> str:
    labels = [
        f"{c.matched_code or (c.item.raw_text or '')[:35]} (стр. {c.item.source_row}, {_format_pct(c.score)}%)"
        for c in candidates
    ]
    return "; ".join(labels)

def _select_partner_match(
    order_item: OrderItem,
    partner_items: list[ReferenceItem] | None,
    *,
    partner_key: str,
    partner_slot: int | None = None,
    partner_name: str | None = None,
    settings: MatcherSettings = DEFAULT_SETTINGS,
    ctx: _RunMatchContext,
) -> PartnerMatchResult:
    """
    Ищет позицию в прайсе партнёра.
    Порядок: exact -> variant -> (только при пустом результате) fuzzy.
    При fuzzy-фолбеке: found=False, price=None, row=None, но в comment добавляется
    подсказка с кандидатами, строкой и процентом схожести.
    """
    if not partner_items:
        return PartnerMatchResult(
            partner_key=partner_key,
            partner_slot=partner_slot,
            partner_name=partner_name,
            found=False,
        )

    messages: list[str] = []
    flags: list[str] = []
    label = partner_name or partner_key

    exact = _find_exact_matches(order_item, partner_items, ctx)
    if exact:
        candidates = exact
        match_kind = "exact"
    else:
        var_hits = _find_variant_matches(order_item, partner_items, ctx)
        if var_hits:
            candidates = var_hits
            match_kind = "variant"
        else:
            fuzzy_min_score = getattr(settings, "fuzzy_code_min_score", 90.0)
            fuzzy_hits = _find_fuzzy_matches(order_item, partner_items, settings)
            strong_fuzzy = [c for c in fuzzy_hits if c.score >= fuzzy_min_score]
            if not strong_fuzzy:
                return PartnerMatchResult(
                    partner_key=partner_key,
                    partner_slot=partner_slot,
                    partner_name=partner_name,
                    found=False,
                )

            formatted = _format_partner_fuzzy_candidates(strong_fuzzy)
            return PartnerMatchResult(
                partner_key=partner_key,
                partner_slot=partner_slot,
                partner_name=partner_name,
                found=False,
                price=None,
                row=None,
                sheet=None,
                match_kind="fuzzy",
                candidates=strong_fuzzy,
                flags=[f"{partner_key}_fuzzy_only"],
                comment_hints=[],
                comment=CommentTemplates.FUZZY_CANDIDATES_PARTNER.format(
                    partner=label,
                    candidates=formatted,
                ),
            )

    primary = candidates[0].item
    p_row = primary.source_row
    p_sheet = primary.sheet_name
    is_non_exact = match_kind != "exact"
    matched_disp = candidates[0].matched_code or (primary.raw_code or primary.raw_text or "")

    if is_non_exact:
        flags.append(f"{partner_key}_variant_mismatch")
        price_hint = (
            f"цена {primary.price}"
            if primary.price is not None and primary.price != 0
            else "цена не указана или равна 0"
        )
        messages.append(
            f"{label}: неточное совпадение (по префиксу/суффиксу), найден код {matched_disp} (стр. {p_row}, {price_hint})."
        )

    for cand in candidates:
        conflicts = find_conflicting_directions(order_item.direction_flags, cand.item.direction_flags)
        for ord_d, ref_d in conflicts:
            flags.append(f"{partner_key}_direction_conflict")
            messages.append(
                f"{label}: конфликт характеристик (заявка: {ord_d}, прайс: {ref_d}, стр. {cand.item.source_row})."
            )

    for cand in candidates:
        if _has_exclusion(cand.item):
            ex_key = cand.item.exclusion_flags[0]
            flags.append(f"{partner_key}_exclusion_{ex_key}")
            messages.append(
                f"{label}: {_EXCLUSION_TITLES.get(ex_key, ex_key)} (стр. {cand.item.source_row})."
            )

    if len(candidates) > 1:
        rows_str = _format_rows(c.item for c in candidates)
        prices = {c.item.price for c in candidates if c.item.price is not None}
        if len(prices) > 1:
            flags.append(f"{partner_key}_dup_diff_price")
            messages.append(f"{label}: несколько записей с разными ценами (стр. {rows_str}).")

    p_price: float | int | None = None if is_non_exact else primary.price

    if not is_non_exact:
        if p_price is not None and p_price != 0:
            messages.append(f"{label}: в прайсе, цена {p_price} (стр. {p_row}).")
        else:
            messages.append(f"{label}: позиция найдена (стр. {p_row}), цена не указана или равна 0.")

    unique_messages = list(dict.fromkeys(m.strip() for m in messages if m and m.strip()))

    return PartnerMatchResult(
        partner_key=partner_key,
        partner_slot=partner_slot,
        partner_name=partner_name,
        found=True,
        price=p_price,
        row=p_row,
        sheet=p_sheet,
        match_kind=match_kind,
        candidates=candidates,
        flags=list(dict.fromkeys(flags)),
        comment_hints=[],
        comment=" ".join(unique_messages),
    )


def _select_stock_match(
    order_item: OrderItem,
    stock_items: list[ReferenceItem],
    settings: MatcherSettings,
    ctx: _RunMatchContext,
) -> tuple[
    list[MatchCandidate],
    float | int | None,
    int | None,
    str | None,
    str | None,
    list[str],
    list[str],
]:
    messages: list[str] = []
    flags: list[str] = []

    exact = _find_exact_matches(order_item, stock_items, ctx)
    if exact:
        candidates = exact
        match_kind = "exact"
    else:
        var_hits = _find_variant_matches(order_item, stock_items, ctx)
        if var_hits:
            candidates = var_hits
            match_kind = "variant"
        else:
            fuzzy_hits = _find_fuzzy_matches(order_item, stock_items, settings)
            messages.append(CommentTemplates.NO_STOCK_MATCH)
            if fuzzy_hits:
                messages.append(
                    CommentTemplates.FUZZY_CANDIDATES_STOCK.format(
                        candidates=_format_fuzzy_candidates(fuzzy_hits)
                    )
                )
                flags.append("stock_fuzzy_only")
                return fuzzy_hits, None, None, None, "fuzzy", messages, flags

            flags.append("stock_not_found")
            return [], None, None, None, None, messages, flags

    excluded_cands = [c for c in candidates if _has_exclusion(c.item)]
    ready_cands = [c for c in candidates if not _has_exclusion(c.item)]

    for ec in excluded_cands:
        ex_key = ec.item.exclusion_flags[0]
        flags.append(f"stock_excluded_{ex_key}")
        messages.append(
            CommentTemplates.EXCLUDED_STOCK_ITEM.format(
                kind_title=_EXCLUSION_TITLES.get(ex_key, ex_key),
                row=ec.item.source_row,
            )
        )

    if not ready_cands:
        first_ex = excluded_cands[0].item
        return (
            candidates,
            None,
            first_ex.source_row,
            first_ex.sheet_name,
            match_kind,
            messages,
            flags,
        )

    primary_ready = ready_cands[0].item
    stock_row = primary_ready.source_row
    stock_sheet = primary_ready.sheet_name
    matched_code_str = ready_cands[0].matched_code or (
        primary_ready.raw_code or primary_ready.raw_text or ""
    )

    if match_kind != "exact":
        flags.append("stock_variant_mismatch")
        qty_hint = (
            f"остаток {primary_ready.qty}"
            if primary_ready.qty is not None
            else "остаток не указан"
        )
        messages.append(
            f"Склад: неточное совпадение (по префиксу/суффиксу), найден код {matched_code_str} (стр. {stock_row}, {qty_hint})."
        )

    has_dir_conflict = False
    for rc in ready_cands:
        conflicts = find_conflicting_directions(order_item.direction_flags, rc.item.direction_flags)
        for ord_d, ref_d in conflicts:
            has_dir_conflict = True
            flags.append("stock_direction_conflict")
            messages.append(
                CommentTemplates.DIRECTION_CONFLICT_STOCK.format(
                    ord_dir=ord_d,
                    ref_dir=ref_d,
                    row=rc.item.source_row,
                )
            )

    if len(ready_cands) > 1:
        rows_str = _format_rows(c.item for c in ready_cands)
        flags.append("stock_duplicates")
        messages.append(CommentTemplates.DUPLICATE_STOCK_ROWS.format(rows=rows_str))

    # Неточное совпадение не пишем в колонку остатка
    if match_kind != "exact":
        return candidates, None, stock_row, stock_sheet, match_kind, messages, flags

    if has_dir_conflict:
        return candidates, None, stock_row, stock_sheet, match_kind, messages, flags

    if len(ready_cands) > 1 and not settings.sum_duplicate_stock_by_default:
        return candidates, None, stock_row, stock_sheet, match_kind, messages, flags

    qty_values = [c.item.qty for c in ready_cands if c.item.qty is not None]
    if not qty_values:
        total_qty: float | int | None = None
    else:
        s = sum(qty_values)
        total_qty = int(s) if float(s).is_integer() else round(float(s), 6)

    if total_qty == 0:
        flags.append("stock_zero")
        messages.append(CommentTemplates.ZERO_STOCK)

    return candidates, total_qty, stock_row, stock_sheet, match_kind, messages, flags


def _compute_row_status(
    *,
    order_item: OrderItem,
    price: float | int | None,
    stock_qty: float | int | None,
    flags: list[str],
    partner_flags: list[str] | None = None,
) -> RowStatus:
    """
    Определяет итоговый статус строки по приоритетам:
    Критично -> Внимание -> Предупреждение -> Подсказка -> ОК.
    """
    flag_set = set(flags)
    p_flags = set(partner_flags or ())
    has_own_confirmed_data = price is not None or stock_qty is not None

    # 1. Критично: конфликты направлений и исключения (свои и партнёрские при отсутствии своих подтверждённых данных)
    own_critical_exact = {
        "price_direction_conflict",
        "stock_direction_conflict",
    }
    if any(
        f in own_critical_exact
        or f.startswith("price_exclusion_")
        or f.startswith("stock_excluded_")
        for f in flag_set
    ):
        return RowStatus.CRITICAL

    if not has_own_confirmed_data and any(
        f.endswith("_direction_conflict") or "_exclusion_" in f for f in p_flags
    ):
        return RowStatus.CRITICAL

    # 2. Внимание: разные цены при дублях, нулевой остаток, «только для сборки»
    attention_flags = {
        "price_dup_diff_price",
        "stock_zero",
        "order_only_for_assembly",
    }
    if any(f in attention_flags for f in flag_set):
        return RowStatus.ATTENTION

    if not has_own_confirmed_data and any(f.endswith("_dup_diff_price") for f in p_flags):
        return RowStatus.ATTENTION

    # 3. Предупреждение: дубли с одинаковой ценой/остатком, неточные совпадения, не найдено, цена 0/нет, под заказ
    warning_flags = {
        "price_dup_same_price",
        "stock_duplicates",
        "price_variant_mismatch",
        "stock_variant_mismatch",
        "price_zero_or_missing",
        "price_made_to_order",
    }
    if any(f in warning_flags for f in flag_set):
        return RowStatus.WARNING

    if not has_own_confirmed_data and any(f.endswith("_variant_mismatch") for f in p_flags):
        return RowStatus.WARNING

    # 4. Подсказка: только нечёткие кандидаты и новинки
    hint_flags = {
        "price_fuzzy_only",
        "stock_fuzzy_only",
        "price_novelty",
        "price_not_found",
        "stock_not_found",
    }
    if any(f in hint_flags for f in flag_set) or (
        not has_own_confirmed_data and any(f.endswith("_fuzzy_only") for f in p_flags)
    ):
        return RowStatus.HINT

    return RowStatus.OK


def _match_order_item_with_ctx(
    order_item: OrderItem,
    *,
    price_items: list[ReferenceItem],
    stock_items: list[ReferenceItem],
    partner_prices: dict[str, list[ReferenceItem]] | None = None,
    prod_plan_items: list[ReferenceItem] | None = None,
    settings: MatcherSettings = DEFAULT_SETTINGS,
    ctx: _RunMatchContext,
) -> MatchResult:
    messages: list[str] = []
    flags: list[str] = []

    if "только_для_сборки" in order_item.note_flags:
        flags.append("order_only_for_assembly")
        messages.append(CommentTemplates.ONLY_FOR_ASSEMBLY)

    p_cands, price, p_row, p_sheet, p_kind, p_msgs, p_flags = _select_price_match(
        order_item, price_items, settings, ctx
    )
    s_cands, stock_qty, s_row, s_sheet, s_kind, s_msgs, s_flags = _select_stock_match(
        order_item, stock_items, settings, ctx
    )

    messages.extend(p_msgs)
    messages.extend(s_msgs)
    flags.extend(p_flags)
    flags.extend(s_flags)

    partner_matches: dict[str, PartnerMatchResult] = {}
    partner_flags: list[str] = []
    if partner_prices:
        for idx, (p_key, p_items) in enumerate(list(partner_prices.items())[:MAX_PARTNERS], start=1):
            pm = _select_partner_match(
                order_item,
                p_items,
                partner_key=p_key,
                partner_slot=idx,
                partner_name=None,
                settings=settings,
                ctx=ctx,
            )
            partner_matches[p_key] = pm
            partner_flags.extend(pm.flags)
            if pm.comment:
                messages.append(pm.comment)

    plan_qty: float | int | None = None
    plan_row: int | None = None
    if prod_plan_items:
        plan_hits = _find_exact_matches(order_item, prod_plan_items, ctx)
        if plan_hits:
            top_plan = plan_hits[0].item
            plan_qty = top_plan.qty
            plan_row = top_plan.source_row
            if plan_qty is not None and top_plan.source_row is not None:
                messages.append(
                    CommentTemplates.PROD_PLAN_INFO.format(
                        qty=plan_qty,
                        unit=order_item.raw_unit or "шт.",
                        row=top_plan.source_row,
                    )
                )

    status = _compute_row_status(
        order_item=order_item,
        price=price,
        stock_qty=stock_qty,
        flags=flags,
        partner_flags=partner_flags,
    )

    unique_messages = list(dict.fromkeys(m.strip() for m in messages if m and m.strip()))
    comment = " ".join(unique_messages)

    (
        per_code_prices,
        per_code_stock,
        per_code_partners,
        per_code_price_rows,
        per_code_stock_rows,
        per_code_partner_rows,
    ) = _compute_per_code_values(
        order_item,
        price_items=price_items,
        stock_items=stock_items,
        partner_prices=partner_prices,
        settings=settings,
        ctx=ctx,
    )
    for p_key, pm in partner_matches.items():
        pm.per_code_prices = per_code_partners.get(p_key, {})
        pm.per_code_rows = per_code_partner_rows.get(p_key, {})

    return MatchResult(
        order_item=order_item,
        status=status,
        comment=comment,
        price=price,
        price_row=p_row,
        price_sheet=p_sheet,
        price_match_kind=p_kind,
        stock_qty=stock_qty,
        stock_row=s_row,
        stock_sheet=s_sheet,
        stock_match_kind=s_kind,
        partner_matches=partner_matches,
        prod_plan_qty=plan_qty,
        prod_plan_row=plan_row,
        price_candidates=p_cands,
        stock_candidates=s_cands,
        flags=list(dict.fromkeys(flags)),
        per_code_prices=per_code_prices,
        per_code_stock=per_code_stock,
        per_code_price_rows=per_code_price_rows,
        per_code_stock_rows=per_code_stock_rows,
    )


def match_order_item(
    order_item: OrderItem,
    *,
    price_items: list[ReferenceItem],
    stock_items: list[ReferenceItem],
    partner_prices: dict[str, list[ReferenceItem]] | None = None,
    prod_plan_items: list[ReferenceItem] | None = None,
    settings: MatcherSettings = DEFAULT_SETTINGS,
) -> MatchResult:
    ctx = _RunMatchContext()
    return _match_order_item_with_ctx(
        order_item,
        price_items=price_items,
        stock_items=stock_items,
        partner_prices=partner_prices,
        prod_plan_items=prod_plan_items,
        settings=settings,
        ctx=ctx,
    )


def match_order(
    order_items: list[OrderItem],
    *,
    price_items: list[ReferenceItem],
    stock_items: list[ReferenceItem],
    partner_prices: dict[str, list[ReferenceItem]] | None = None,
    prod_plan_items: list[ReferenceItem] | None = None,
    settings: MatcherSettings = DEFAULT_SETTINGS,
) -> list[MatchResult]:
    ctx = _RunMatchContext()
    return [
        _match_order_item_with_ctx(
            item,
            price_items=price_items,
            stock_items=stock_items,
            partner_prices=partner_prices,
            prod_plan_items=prod_plan_items,
            settings=settings,
            ctx=ctx,
        )
        for item in order_items
    ]