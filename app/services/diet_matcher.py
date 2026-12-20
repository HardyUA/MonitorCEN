from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Optional

from app.models import NormalizedProduct

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CATALOG_PATH = DATA_DIR / "diet_catalog.json"
RECIPES_PATH = DATA_DIR / "recipes.json"

STORE_KEY_MAP: dict[str, str] = {
    "atb": "atb",
    "silpo": "silpo",
    "ekomarket": "eko",
    "eko": "eko",
}


def load_diet_catalog(path: Path = CATALOG_PATH) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_recipes(path: Path = RECIPES_PATH) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def _get_field(item: NormalizedProduct | dict[str, Any], name: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(name, default)
    return getattr(item, name, default)


def compute_gross_price_kg(
    unit_price: float,
    base_unit: str,
    expected_base_unit: str,
    density: float = 1.0,
    grams_per_pcs: Optional[float] = None,
) -> Optional[float]:
    if unit_price is None or unit_price <= 0:
        return None

    if base_unit == "1 кг":
        if expected_base_unit == "1 шт":
            # Weight-priced item for an egg-like staple is still valid per kg gross
            return float(unit_price)
        return float(unit_price)

    if base_unit == "1 л":
        if expected_base_unit == "1 шт":
            return None
        d = density if density and density > 0 else 1.0
        return float(unit_price) / d

    if base_unit == "1 шт":
        if grams_per_pcs and grams_per_pcs > 0:
            return float(unit_price) * (1000.0 / float(grams_per_pcs))
        return None

    return None


def compute_offer_metrics(
    item: NormalizedProduct | dict[str, Any], staple: dict[str, Any]
) -> Optional[dict[str, Any]]:
    unit_price = _get_field(item, "unit_price")
    base_unit = _get_field(item, "base_unit", "")
    density = float(staple.get("density") or 1.0)
    grams_per_pcs = staple.get("grams_per_pcs")
    expected_base_unit = str(staple.get("expected_base_unit") or "1 кг")

    gross_kg = compute_gross_price_kg(
        unit_price=unit_price,
        base_unit=base_unit,
        expected_base_unit=expected_base_unit,
        density=density,
        grams_per_pcs=grams_per_pcs,
    )
    if gross_kg is None:
        return None

    sanity = staple.get("sanity_price_kg") or [0, 100000]
    if not (float(sanity[0]) <= gross_kg <= float(sanity[1])):
        return None

    yield_factor = float(staple.get("yield_factor") or 1.0)
    if yield_factor <= 0:
        yield_factor = 1.0
    net_kg = round(gross_kg / yield_factor, 2)

    protein_100g = float(staple.get("protein_100g") or 0.0)
    kcal_100g = float(staple.get("kcal_100g") or 0.0)
    price_per_100g_protein = (
        round((net_kg * 10.0) / protein_100g, 2) if protein_100g > 0 else None
    )
    price_per_1000_kcal = (
        round((net_kg * 100.0) / kcal_100g, 2) if kcal_100g > 0 else None
    )

    store = str(_get_field(item, "store", ""))
    return {
        "store": store,
        "store_label": _get_field(item, "store_label", store),
        "external_id": str(_get_field(item, "external_id", "")),
        "title": str(_get_field(item, "title", "")),
        "brand": _get_field(item, "brand"),
        "price": round(float(_get_field(item, "price", 0.0)), 2),
        "old_price": _get_field(item, "old_price"),
        "discount_pct": int(_get_field(item, "discount_pct", 0) or 0),
        "savings_uah": float(_get_field(item, "savings_uah", 0.0) or 0.0),
        "quantity_display": str(_get_field(item, "quantity_display", "")),
        "base_unit": str(base_unit),
        "unit_price": round(float(unit_price), 2),
        "product_url": _get_field(item, "product_url"),
        "image_url": _get_field(item, "image_url"),
        "is_promo": bool(_get_field(item, "is_promo", False)),
        "gross_price_kg": round(gross_kg, 2),
        "net_price_kg": net_kg,
        "price_per_100g_protein": price_per_100g_protein,
        "price_per_1000_kcal": price_per_1000_kcal,
    }


def build_budget_cooking(
    items: Iterable[NormalizedProduct | dict[str, Any]],
    catalog: Optional[list[dict[str, Any]]] = None,
    recipes: Optional[list[dict[str, Any]]] = None,
    top_n: int = 3,
) -> dict[str, Any]:
    active_catalog = catalog if catalog is not None else load_diet_catalog()
    active_recipes = recipes if recipes is not None else load_recipes()
    item_list = list(items)

    # Pre-compile regexes per staple
    compiled: list[tuple[dict[str, Any], set[str], re.Pattern[str], Optional[re.Pattern[str]]]] = []
    for staple in active_catalog:
        allowed_cats = set(staple.get("allowed_categories") or [])
        inc_rx = re.compile(staple["include_regex"], re.IGNORECASE)
        exc_raw = staple.get("exclude_regex") or ""
        exc_rx = re.compile(exc_raw, re.IGNORECASE) if exc_raw else None
        compiled.append((staple, allowed_cats, inc_rx, exc_rx))

    best_offers: dict[str, dict[str, list[dict[str, Any]]]] = {
        staple["id"]: {"atb": [], "silpo": [], "eko": []} for staple in active_catalog
    }

    for staple, allowed_cats, inc_rx, exc_rx in compiled:
        sid = staple["id"]
        per_store: dict[str, list[dict[str, Any]]] = {"atb": [], "silpo": [], "eko": []}
        seen_per_store: dict[str, set[tuple[str, float]]] = {
            "atb": set(),
            "silpo": set(),
            "eko": set(),
        }

        for item in item_list:
            if not _get_field(item, "in_stock", True):
                continue
            store_raw = str(_get_field(item, "store", ""))
            store_key = STORE_KEY_MAP.get(store_raw)
            if not store_key:
                continue

            if allowed_cats:
                cat = _get_field(item, "category_unified", "")
                if cat not in allowed_cats:
                    continue

            title = str(_get_field(item, "title", ""))
            if not title or not inc_rx.search(title):
                continue
            if exc_rx and exc_rx.search(title):
                continue

            offer = compute_offer_metrics(item, staple)
            if offer is None:
                continue

            dedup_key = (title.strip().lower(), offer["price"])
            if dedup_key in seen_per_store[store_key]:
                continue
            seen_per_store[store_key].add(dedup_key)
            per_store[store_key].append(offer)

        for store_key in ("atb", "silpo", "eko"):
            per_store[store_key].sort(key=lambda o: (o["net_price_kg"], o["price"]))
            best_offers[sid][store_key] = per_store[store_key][:top_n]

    return {
        "catalog": active_catalog,
        "recipes": active_recipes,
        "best_offers": best_offers,
    }
