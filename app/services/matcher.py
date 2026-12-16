from __future__ import annotations

import re
from collections import Counter
from typing import Optional

from rapidfuzz import fuzz

from app.models import (
    STORE_LABELS,
    BrandFacet,
    ComparisonGroup,
    NormalizedProduct,
    StoreId,
)
from app.services.brands import BRAND_ALIAS_LOOKUP, is_private_label
from app.services.normalizer import fix_mixed_cyrillic

# Map RU / UA stems -> (DB search stems, preferred Ukrainian query token for live store search)
_SYNONYMS: dict[str, tuple[list[str], str]] = {
    "кофе": (["кава", "каво", "кофе"], "кава"),
    "кава": (["кава", "каво", "кофе"], "кава"),
    "сливочное": (["вершков", "селянськ", "екстра", "масло"], "масло вершкове"),
    "сливочн": (["вершков", "селянськ", "екстра"], "вершкове"),
    "вершкове": (["вершков", "селянськ", "екстра"], "вершкове"),
    "подсолнечное": (["олія", "соняшник"], "олія соняшникова"),
    "подсолнечн": (["олія", "соняшник"], "олія соняшникова"),
    "растительное": (["олія", "соняшник"], "олія"),
    "олія": (["олія", "олия"], "олія"),
    "масло": (["масло"], "масло"),
    "молоко": (["молоко"], "молоко"),
    "кефир": (["кефір", "кефир"], "кефір"),
    "кефір": (["кефір", "кефир"], "кефір"),
    "сметана": (["сметан"], "сметана"),
    "творог": (["кисломолоч", "творог"], "сир кисломолочний"),
    "сыр": (["сир", "сыр"], "сир"),
    "сир": (["сир", "сыр"], "сир"),
    "яйца": (["яйц", "яєц"], "яйця"),
    "яйцо": (["яйц", "яєц"], "яйця"),
    "яйця": (["яйц", "яєц"], "яйця"),
    "курица": (["курк", "куряч", "куриц"], "куряче"),
    "куриное": (["куряч", "курк"], "куряче"),
    "куриный": (["куряч", "курк"], "куряче"),
    "куриная": (["куряч", "курк"], "куряче"),
    "филе": (["філе", "филе"], "філе"),
    "філе": (["філе", "филе"], "філе"),
    "свинина": (["свинин", "свин"], "свинина"),
    "говядина": (["ялович", "говядин"], "яловичина"),
    "рыба": (["риб", "рыб"], "риба"),
    "лосось": (["лосос", "сьомг", "семг"], "лосось"),
    "семга": (["сьомг", "лосос", "семг"], "сьомга"),
    "сахар": (["цукор", "сахар"], "цукор"),
    "цукор": (["цукор", "сахар"], "цукор"),
    "соль": (["сіль", "соль"], "сіль"),
    "мука": (["борошн", "мука"], "борошно"),
    "гречка": (["гречан", "гречк"], "крупа гречана"),
    "рис": (["рис"], "рис"),
    "макароны": (["макарон", "спагет"], "макарони"),
    "хлеб": (["хліб", "хлеб"], "хліб"),
    "чай": (["чай"], "чай"),
    "шоколад": (["шоколад"], "шоколад"),
    "сок": (["сік", "нектар", "сок"], "сік"),
    "вода": (["вода", "мінеральн"], "вода"),
    "пиво": (["пиво"], "пиво"),
    "картошка": (["картопл"], "картопля"),
    "картофель": (["картопл"], "картопля"),
    "лук": (["цибул"], "цибуля"),
    "морковь": (["моркв"], "морква"),
    "помидоры": (["томат", "помідор"], "томат"),
    "огурцы": (["огір"], "огірок"),
    "яблоки": (["яблук"], "яблука"),
    "бананы": (["банан"], "банани"),
    "колбаса": (["ковбас"], "ковбаса"),
    "сосиски": (["сосиск"], "сосиски"),
    "порошок": (["порошок", "пральн"], "пральний порошок"),
    "стиральный": (["пральн"], "пральний"),
    "бумага": (["папір", "бумаг"], "папір"),
    "шампунь": (["шампун"], "шампунь"),
    "печенье": (["печив"], "печиво"),
    "конфеты": (["цукерк"], "цукерки"),
    "пельмени": (["пельмен"], "пельмені"),
    "мороженое": (["морозив"], "морозиво"),
    "майонез": (["майонез"], "майонез"),
    "кетчуп": (["кетчуп"], "кетчуп"),
}

_STOP_WORDS = {
    "тм", "акція", "акция", "ваговий", "вагова", "ваг", "уп", "упаковка",
    "пакет", "пляшка", "банка", "стакан", "брикет", "еколін", "еколин",
    "т/б", "тб", "з", "та", "і", "в", "на", "для", "від", "до", "без", "у",
    "зі", "із", "по", "охолоджене", "охолоджений", "свіже", "свіжий",
    "ультрапастеризоване", "пастеризоване", "стерилізоване", "солодковершкове",
    "вершкове", "класичний", "класична", "класичне", "натуральна", "натуральний",
    "відбірні", "відбірне", "вищого", "гатунку", "сорт",
}

_HEAD_NOUN_STEMS: list[tuple[str, tuple[str, ...]]] = [
    ("молоко", ("молок",)),
    ("масло", ("масл",)),
    ("олія", ("олі",)),
    ("кава", ("кава", "каво", "кофе")),
    ("чай", ("чай", "чаю")),
    ("сир", ("сир",)),
    ("сметана", ("сметан",)),
    ("кефір", ("кефір",)),
    ("йогурт", ("йогурт",)),
    ("вершки", ("вершк",)),
    ("філе", ("філе",)),
    ("курка", ("курк", "куряч")),
    ("свинина", ("свинин", "свин")),
    ("яловичина", ("ялович",)),
    ("ковбаса", ("ковбас",)),
    ("сосиски", ("сосиск",)),
    ("риба", ("риб", "лосос", "сьомг", "форел", "оселед", "скумбр", "тунец")),
    ("яйця", ("яйц", "яєц")),
    ("цукор", ("цукор",)),
    ("борошно", ("борошн",)),
    ("гречка", ("греч",)),
    ("рис", ("рис",)),
    ("макарони", ("макарон", "спагет")),
    ("хліб", ("хліб", "батон")),
    ("шоколад", ("шоколад",)),
    ("печиво", ("печив",)),
    ("пиво", ("пиво",)),
    ("вода", ("вода",)),
    ("сік", ("сік", "нектар")),
    ("порошок", ("порошок", "гель для пран", "капсул")),
    ("папір", ("папір",)),
    ("шампунь", ("шампун",)),
    ("томат", ("томат", "помідор")),
    ("огірок", ("огір",)),
    ("картопля", ("картопл",)),
    ("яблука", ("яблук",)),
    ("банани", ("банан",)),
]

_LIQUID_KEYWORDS = (
    "молоко", "кефір", "ряжанк", "вершк", "йогурт", "олія",
    "вода", "сік", "нектар", "пиво", "напій", "кола", "пепсі",
)

_NON_FOOD_NOISE = ("конструктор", "lego", "іграшк", "іграшка", "пазл", "книг")
_INGREDIENT_SPLIT_RE = re.compile(r"\s+(?:з|із|зі|на|у|в)\s+", re.IGNORECASE)
_FAT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
_CLEAN_QTY_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:кг|kg|гр|г|g|мл|ml|л|l|шт|pcs|%)\b",
    re.IGNORECASE,
)


def extract_fat_pct(text: str) -> Optional[float]:
    m = _FAT_RE.search(text)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", "."))
    except ValueError:
        return None


def build_query_plan(query: str) -> tuple[list[list[str]], list[str], list[str]]:
    """
    Converts a Russian/Ukrainian/English query (product or brand) into:
      - term_groups: AND-of-ORs stems for SQLite search_text matching
      - exclude_terms: negative stems to avoid false friends (butter vs sunflower oil)
      - uk_queries: canonical search string(s) for live store API search
    """
    raw = fix_mixed_cyrillic(query.strip()).lower()
    if not raw:
        return [], [], []

    tokens = re.findall(r"[а-яіїєґa-z0-9%.,'’-]+", raw)
    term_groups: list[list[str]] = []
    exclude_terms: list[str] = []
    uk_tokens: list[str] = []

    has_butter_hint = any(
        k in raw for k in ("сливоч", "вершков", "селянськ", "82", "73", "72")
    )
    has_oil_hint = any(
        k in raw for k in ("подсолнеч", "раститель", "соняшник", "олія", "оливк")
    )

    if has_butter_hint and not has_oil_hint:
        exclude_terms.extend(["олія", "соняшник", "оливков"])
    elif has_oil_hint and not has_butter_hint:
        exclude_terms.extend(["вершков", "селянськ", "екстра 82"])

    i = 0
    while i < len(tokens):
        # Check 2-word brand alias first (e.g. "наша ряба", "щедрый дар", "своя линия")
        if i + 1 < len(tokens):
            bigram = f"{tokens[i]} {tokens[i + 1]}"
            if bigram in BRAND_ALIAS_LOOKUP:
                canonical, aliases = BRAND_ALIAS_LOOKUP[bigram]
                term_groups.append(aliases)
                if canonical not in uk_tokens:
                    uk_tokens.append(canonical)
                i += 2
                continue

        tok = tokens[i]
        i += 1
        if len(tok) <= 1 and not tok.isdigit():
            continue

        if tok == "масло" and has_oil_hint:
            continue

        # Single-word brand alias (e.g. "якобс" -> "Jacobs", "яготинское" -> "Яготинське")
        if tok in BRAND_ALIAS_LOOKUP:
            canonical, aliases = BRAND_ALIAS_LOOKUP[tok]
            term_groups.append(aliases)
            if canonical not in uk_tokens:
                uk_tokens.append(canonical)
            continue

        if tok in _SYNONYMS:
            stems, uk_word = _SYNONYMS[tok]
            term_groups.append(stems)
            if uk_word not in uk_tokens:
                uk_tokens.append(uk_word)
            continue

        matched = False
        for key, (stems, uk_word) in _SYNONYMS.items():
            if len(key) >= 4 and len(tok) >= 4 and tok[:5] == key[:5]:
                term_groups.append(stems)
                if uk_word not in uk_tokens:
                    uk_tokens.append(uk_word)
                matched = True
                break
        if matched:
            continue

        if tok.endswith("%"):
            num = tok.rstrip("%")
            term_groups.append([tok, num, num.replace(".", ",")])
            uk_tokens.append(tok)
        elif re.fullmatch(r"\d+[.,]\d+", tok):
            alt = tok.replace(".", ",") if "." in tok else tok.replace(",", ".")
            term_groups.append([tok, alt])
            uk_tokens.append(tok)
        else:
            term_groups.append([tok])
            uk_tokens.append(tok)

    uk_query = " ".join(uk_tokens).strip() or raw
    uk_queries = [uk_query]
    if raw != uk_query.lower():
        uk_queries.append(raw)

    return term_groups, exclude_terms, uk_queries


def _detect_head_nouns(text: str) -> list[tuple[str, tuple[str, ...]]]:
    low = text.lower()
    found = []
    for name, stems in _HEAD_NOUN_STEMS:
        if any(s in low for s in stems):
            found.append((name, stems))
    return found


def filter_relevant_items(
    items: list[NormalizedProduct], query: str
) -> list[NormalizedProduct]:
    """
    Removes peripheral ingredient mentions (e.g. 'Сир з коров'ячого молока' when searching 'молоко',
    'Круасан на вершковому маслі' when searching 'масло') and obvious non-food noise.
    """
    if not items or not query.strip():
        return items

    _, _, uk_queries = build_query_plan(query)
    q_combined = f"{query} {' '.join(uk_queries)}".lower()
    query_nouns = _detect_head_nouns(q_combined)
    query_wants_nonfood = any(n in q_combined for n in _NON_FOOD_NOISE)

    filtered: list[NormalizedProduct] = []
    for item in items:
        t_low = item.title.lower()
        if not query_wants_nonfood and any(n in t_low for n in _NON_FOOD_NOISE):
            continue

        if query_nouns:
            # Primary subject is the part before ingredient clauses ("з", "на", "зі смаком")
            primary_subject = _INGREDIENT_SPLIT_RE.split(t_low, maxsplit=1)[0]
            # Check that at least one queried head noun appears in the primary subject
            ok = False
            for _, stems in query_nouns:
                if any(s in primary_subject for s in stems):
                    ok = True
                    break
            if not ok:
                continue

        filtered.append(item)

    return filtered


def _unit_dimension(item: NormalizedProduct) -> tuple[str, str]:
    """
    Returns (dimension_key, display_base_unit).
    For liquid dairy/oils/drinks, '1 кг' (900 г / 0.9 кг) and '1 л' (900 мл / 0.9 л)
    are treated as comparable 1:1 ('1 кг/л').
    """
    if item.base_unit == "1 шт":
        return "pcs", "1 шт"
    t_low = item.title.lower()
    if any(kw in t_low for kw in _LIQUID_KEYWORDS):
        return "liquid", "1 кг/л"
    if item.base_unit == "1 л":
        return "vol", "1 л"
    return "mass", "1 кг"


def _extract_subtype(title: str) -> str:
    t = title.lower()
    # Milk subtypes
    if "молок" in t:
        if "згущен" in t:
            return "згущене"
        if any(k in t for k in ("кокосов", "мигдал", "вівсян", "соєв", "бананов", "рослин")):
            return "рослинне"
        if "безлактоз" in t:
            return "безлактозне"
        if "пряжен" in t or "топлен" in t:
            return "пряжене"
        if "малюк" in t or "дитяч" in t:
            return "дитяче"
        return "молоко"

    # Butter subtypes
    if "масл" in t and "олія" not in t:
        if "шоколад" in t or "какао" in t:
            return "шоколадне"
        if "топлен" in t or "гхі" in t:
            return "топлене"
        if "бутерброд" in t:
            return "бутербродне"
        if "знижен" in t:
            return "знижена жирність"
        return "вершкове"

    # Coffee subtypes
    if "кава" in t or "кавов" in t or "кофе" in t:
        if "3в1" in t or "3 в 1" in t or "напій кавовий" in t:
            return "3в1"
        if "капсул" in t:
            return "капсули"
        if "дріп" in t:
            return "дріп"
        if "зерн" in t:
            return "в зернах"
        if "мелен" in t:
            return "мелена"
        if "розчин" in t or "сублім" in t:
            return "розчинна"
        return "кава"

    # Poultry / meat cuts
    if any(k in t for k in ("куряч", "курк", "індич", "свинин", "ялович")):
        for cut, label in (
            ("філе", "філе"),
            ("гомілк", "гомілка"),
            ("стегн", "стегно"),
            ("крил", "крило"),
            ("фарш", "фарш"),
            ("печінк", "печінка"),
            ("тушк", "тушка"),
            ("гуляш", "гуляш"),
            ("стейк", "стейк"),
        ):
            if cut in t:
                return label

    # Cheese subtypes
    if "сир" in t:
        if "кисломолоч" in t:
            return "кисломолочний"
        if "сирок" in t or "глазуров" in t:
            return "сирок"
        if "плавлен" in t:
            return "плавлений"
        if "моцарел" in t:
            return "моцарела"
        if "сулугун" in t:
            return "сулугуні"
        if "фета" in t or "бринз" in t:
            return "фета/бринза"
        return "твердий"

    # Oil subtypes
    if "олія" in t:
        if "оливк" in t:
            return "оливкова"
        if "нерафін" in t:
            return "нерафінована"
        return "рафінована"

    return "general"


def _fat_compatible(fat_a: Optional[float], fat_b: Optional[float]) -> bool:
    if fat_a is None or fat_b is None:
        return True
    avg = (fat_a + fat_b) / 2.0
    if avg < 10.0:
        return abs(fat_a - fat_b) <= 0.6
    if avg < 40.0:
        return abs(fat_a - fat_b) <= 2.5
    return abs(fat_a - fat_b) <= 2.0


def _core_title_signature(title: str, brand: Optional[str] = None) -> str:
    s = title.lower()
    if brand:
        s = s.replace(brand.lower(), " ")
    s = _CLEAN_QTY_RE.sub(" ", s)
    s = re.sub(r"[«»\"'()\[\],.;:/\\\-+]", " ", s)
    words = [w for w in s.split() if len(w) > 1 and w not in _STOP_WORDS]
    return " ".join(words)


def _finalize_group(
    offers: list[NormalizedProduct],
    group_title: str,
    base_unit_display: str,
    brand: Optional[str],
    subtype_label: str,
    match_kind: str,
) -> Optional[ComparisonGroup]:
    # Deduplicate (store, external_id) and group by store
    by_store: dict[str, list[NormalizedProduct]] = {}
    seen: set[tuple[str, str]] = set()
    for off in sorted(offers, key=lambda o: (o.unit_price, o.price)):
        key = (off.store, off.external_id)
        if key in seen:
            continue
        seen.add(key)
        by_store.setdefault(off.store, []).append(off)

    # STRICT INVARIANT: never build a comparison card with fewer than 2 distinct stores!
    if len(by_store) < 2:
        return None

    per_store_best: dict[str, NormalizedProduct] = {}
    extra_counts: dict[str, int] = {}
    for store_id, store_offers in by_store.items():
        store_offers.sort(key=lambda o: (o.unit_price, o.price))
        per_store_best[store_id] = store_offers[0]
        extra_counts[store_id] = max(0, len(store_offers) - 1)

    ranked_best = sorted(per_store_best.values(), key=lambda o: (o.unit_price, o.price))
    best = ranked_best[0]
    worst = ranked_best[-1]
    savings = round(max(0.0, worst.unit_price - best.unit_price), 2)
    spread = (
        int(round((worst.unit_price - best.unit_price) / worst.unit_price * 100))
        if worst.unit_price > best.unit_price > 0
        else 0
    )

    all_sorted = sorted(
        [o for lst in by_store.values() for o in lst],
        key=lambda o: (o.unit_price, o.price),
    )

    # Use clean base unit if all offers share the exact same unit
    distinct_units = {o.base_unit for o in ranked_best}
    resolved_unit = next(iter(distinct_units)) if len(distinct_units) == 1 else base_unit_display

    return ComparisonGroup(
        group_title=group_title,
        brand=brand,
        subtype_label=subtype_label,
        match_kind=match_kind,  # type: ignore[arg-type]
        base_unit=resolved_unit,
        best_store=best.store,
        best_store_label=STORE_LABELS.get(best.store, best.store),
        best_unit_price=best.unit_price,
        worst_unit_price=worst.unit_price,
        savings_per_unit=savings,
        max_spread_pct=spread,
        stores_count=len(by_store),
        per_store_best=per_store_best,
        extra_counts=extra_counts,
        offers=all_sorted,
    )


def build_comparison_view(
    items: list[NormalizedProduct],
    query: str = "",
    selected_brand: Optional[str] = None,
) -> tuple[
    list[NormalizedProduct],
    dict[str, NormalizedProduct],
    list[BrandFacet],
    list[ComparisonGroup],
]:
    """
    Returns (active_items, store_leaders, brand_facets, cross_store_groups).
    Every group in cross_store_groups strictly compares >= 2 DIFFERENT supermarkets.
    """
    relevant = filter_relevant_items(items, query) if query else list(items)
    if not relevant:
        return [], {}, [], []

    # 1. Build brand facets across all relevant items (before selected_brand filter)
    brand_buckets: dict[str, list[NormalizedProduct]] = {}
    for item in relevant:
        if item.brand:
            brand_buckets.setdefault(item.brand, []).append(item)

    brand_facets: list[BrandFacet] = []
    for b_name, b_items in brand_buckets.items():
        b_items_sorted = sorted(b_items, key=lambda x: (x.unit_price, x.price))
        stores_set: list[StoreId] = sorted({x.store for x in b_items})  # type: ignore[assignment]
        brand_facets.append(
            BrandFacet(
                brand=b_name,
                stores=stores_set,
                stores_count=len(stores_set),
                items_count=len(b_items),
                best_unit_price=b_items_sorted[0].unit_price,
                base_unit=b_items_sorted[0].base_unit,
                is_private_label=is_private_label(b_name),
            )
        )
    brand_facets.sort(
        key=lambda f: (-f.stores_count, f.is_private_label, -f.items_count, f.best_unit_price)
    )

    # 2. Apply optional brand filter
    if selected_brand and selected_brand.strip():
        target_b = selected_brand.strip().lower()
        active_items = [
            x for x in relevant if x.brand and x.brand.lower() == target_b
        ]
    else:
        active_items = relevant

    active_items.sort(key=lambda x: (x.unit_price, x.price))

    # 3. Compute store_leaders (best overall price per unit in each of the 3 stores)
    # Prefer the dominant unit dimension so we don't compare '1 шт' against '1 кг'
    dim_counts = Counter(_unit_dimension(x)[0] for x in active_items)
    dominant_dim = dim_counts.most_common(1)[0][0] if dim_counts else None
    leader_pool = (
        [x for x in active_items if _unit_dimension(x)[0] == dominant_dim]
        if dominant_dim
        else active_items
    )
    store_leaders: dict[str, NormalizedProduct] = {}
    for item in sorted(leader_pool, key=lambda x: (x.unit_price, x.price)):
        if item.store not in store_leaders:
            store_leaders[item.store] = item

    # 4. Pass 1: Brand-matched cross-store groups (strictly same canonical brand across >= 2 stores)
    brand_clusters: list[dict] = []
    for item in active_items:
        if not item.brand or is_private_label(item.brand):
            continue
        dim, unit_disp = _unit_dimension(item)
        subtype = _extract_subtype(item.title)
        fat = extract_fat_pct(item.title)
        sig = _core_title_signature(item.title, item.brand)

        best_cl = None
        best_score = 0.0
        for cl in brand_clusters:
            if cl["brand"] != item.brand or cl["dim"] != dim or cl["subtype"] != subtype:
                continue
            if not _fat_compatible(fat, cl["fat"]):
                continue
            # Require product-line similarity so e.g. Jacobs Monarch doesn't merge with Jacobs Velvet
            if not sig and not cl["sig"]:
                score = 100.0
            else:
                score = max(
                    fuzz.token_sort_ratio(sig, cl["sig"]),
                    fuzz.partial_ratio(sig, cl["sig"]) if min(len(sig), len(cl["sig"])) >= 5 else 0.0,
                )
            if score >= 55 and score > best_score:
                best_score = score
                best_cl = cl

        if best_cl is not None:
            best_cl["offers"].append(item)
            if best_cl["fat"] is None and fat is not None:
                best_cl["fat"] = fat
        else:
            brand_clusters.append(
                {
                    "brand": item.brand,
                    "dim": dim,
                    "unit_disp": unit_disp,
                    "subtype": subtype,
                    "fat": fat,
                    "sig": sig,
                    "offers": [item],
                }
            )

    groups: list[ComparisonGroup] = []
    for cl in brand_clusters:
        offers: list[NormalizedProduct] = cl["offers"]
        fat_str = f" {cl['fat']:g}%" if cl["fat"] is not None else ""
        sub_str = f" ({cl['subtype']})" if cl["subtype"] not in ("general", "") else ""
        # Pick shortest clear title among offers as readable card title
        rep_title = min((o.title for o in offers), key=len)
        grp = _finalize_group(
            offers=offers,
            group_title=f"{cl['brand']} — {rep_title}",
            base_unit_display=cl["unit_disp"],
            brand=cl["brand"],
            subtype_label=f"{cl['subtype']}{fat_str}".strip() if sub_str or fat_str else "",
            match_kind="brand",
        )
        if grp is not None:
            groups.append(grp)

    # 5. Pass 2: Unbranded / Category-type cross-store groups (only when they add new cross-store offers not already identical to Pass 1)
    existing_offer_sets = [
        frozenset((o.store, o.external_id) for o in g.per_store_best.values())
        for g in groups
    ]
    if not selected_brand and len(groups) < 4:
        type_clusters: list[dict] = []
        for item in active_items:
            dim, unit_disp = _unit_dimension(item)
            subtype = _extract_subtype(item.title)
            fat = extract_fat_pct(item.title)
            head_nouns = _detect_head_nouns(item.title)
            head = head_nouns[0][0] if head_nouns else item.category_unified
            fat_bucket = round(fat) if fat is not None else None
            key = (head, dim, subtype, fat_bucket)

            matched_cl = None
            for cl in type_clusters:
                if cl["key"] == key:
                    matched_cl = cl
                    break
            if matched_cl is not None:
                matched_cl["offers"].append(item)
            else:
                type_clusters.append(
                    {
                        "key": key,
                        "head": head,
                        "unit_disp": unit_disp,
                        "subtype": subtype,
                        "fat": fat_bucket,
                        "offers": [item],
                    }
                )

        type_groups: list[ComparisonGroup] = []
        for cl in type_clusters:
            fat_str = f" {cl['fat']}%" if cl["fat"] is not None else ""
            sub_str = f" {cl['subtype']}" if cl["subtype"] not in ("general", cl["head"]) else ""
            label = f"{cl['head'].capitalize()}{sub_str}{fat_str} — лучшие цены всех брендов"
            grp = _finalize_group(
                offers=cl["offers"],
                group_title=label,
                base_unit_display=cl["unit_disp"],
                brand=None,
                subtype_label=f"{cl['subtype']}{fat_str}".strip(),
                match_kind="product_type",
            )
            if grp is not None:
                best_set = frozenset(
                    (o.store, o.external_id) for o in grp.per_store_best.values()
                )
                if best_set not in existing_offer_sets:
                    type_groups.append(grp)

        type_groups.sort(key=lambda g: (-g.stores_count, -g.max_spread_pct, g.best_unit_price))
        groups.extend(type_groups[:3])

    groups.sort(
        key=lambda g: (
            0 if g.match_kind == "brand" else 1,
            -g.stores_count,
            -g.max_spread_pct,
            g.best_unit_price,
        )
    )
    return active_items, store_leaders, brand_facets, groups


def group_for_comparison(
    items: list[NormalizedProduct], query: str = ""
) -> list[ComparisonGroup]:
    _, _, _, groups = build_comparison_view(items, query=query)
    return groups
