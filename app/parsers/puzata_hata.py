from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

DEFAULT_URL = "https://puzatahata43-delivery.choiceqr.com/takeaway/section:osnovne-menyu/"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "uk-UA,uk;q=0.9,en-US;q=0.8,en;q=0.7",
}

_NEXT_DATA_RE = re.compile(
    r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S
)
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")


def parse_weight_amount(
    weight_raw: Any, weight_type: Optional[str] = "g"
) -> tuple[Optional[float], str, str]:
    """
    Parse ChoiceQR weight strings such as '200', '50/10', '115/4/2', '0.5' (kg/l).
    Returns (amount_in_g_or_ml, unit_100_label, display_text).
    """
    if weight_raw is None:
        return None, "", ""
    text = str(weight_raw).strip()
    if not text:
        return None, "", ""

    parts = [p.strip() for p in text.split("/") if p.strip()]
    total = 0.0
    parsed_any = False
    for part in parts:
        m = _NUMBER_RE.search(part)
        if not m:
            continue
        try:
            total += float(m.group(0).replace(",", "."))
            parsed_any = True
        except ValueError:
            continue

    if not parsed_any or total <= 0:
        return None, "", text

    wt = (weight_type or "g").lower().strip()
    if wt in ("kg", "кг"):
        amount = round(total * 1000.0, 2)
        unit_100 = "100 г"
        display = f"{text} кг"
    elif wt in ("l", "л"):
        amount = round(total * 1000.0, 2)
        unit_100 = "100 мл"
        display = f"{text} л"
    elif wt in ("ml", "мл"):
        amount = round(total, 2)
        unit_100 = "100 мл"
        display = f"{text} мл"
    elif wt in ("pcs", "шт"):
        return None, "", f"{text} шт"
    else:
        amount = round(total, 2)
        unit_100 = "100 г"
        display = f"{text} г"

    return amount, unit_100, display


def _extract_image_url(media: Any) -> Optional[str]:
    if not isinstance(media, list) or not media:
        return None
    first = media[0]
    if not isinstance(first, dict):
        return None
    webp = first.get("webp") if isinstance(first.get("webp"), dict) else {}
    for cand in (webp.get("medium"), first.get("medium"), webp.get("url"), first.get("url")):
        if isinstance(cand, str) and cand.startswith("http"):
            return cand
    return None


def parse_choiceqr_html(html: str, source_url: str = DEFAULT_URL) -> dict[str, Any]:
    """Parse ChoiceQR Next.js __NEXT_DATA__ into structured menu categories & items."""
    m = _NEXT_DATA_RE.search(html)
    if not m:
        raise ValueError("Could not find __NEXT_DATA__ in ChoiceQR HTML")

    data = json.loads(m.group(1))
    app_data = data.get("props", {}).get("app") or {}
    place = app_data.get("place") or {}
    place_name = str(place.get("name") or "Пузата Хата").strip()

    raw_categories = app_data.get("categories") or []
    cat_order: list[str] = []
    cat_names: dict[str, str] = {}
    for cat in raw_categories:
        if not isinstance(cat, dict):
            continue
        cid = str(cat.get("_id") or "")
        cname = str(cat.get("name") or "").strip()
        if cid and cname:
            cat_order.append(cid)
            cat_names[cid] = cname

    cat_rank = {cid: idx for idx, cid in enumerate(cat_order)}
    raw_menu = app_data.get("menu") or []

    items: list[dict[str, Any]] = []
    cat_counts: dict[str, int] = {}
    clean_url = source_url.rstrip("/")

    for it in raw_menu:
        if not isinstance(it, dict):
            continue
        if not it.get("available", True):
            continue
        name = str(it.get("name") or "").strip()
        raw_price = it.get("price")
        if not name or not isinstance(raw_price, (int, float)):
            continue

        price = round(float(raw_price) / 100.0, 2)
        cid = str(it.get("category") or "")
        cat_name = cat_names.get(cid, "Інше")
        amount, unit_100, weight_display = parse_weight_amount(
            it.get("weight"), it.get("weightType")
        )
        price_per_100 = (
            round((price / amount) * 100.0, 2)
            if amount and amount > 0 and unit_100
            else None
        )
        kcal_raw = it.get("kcal")
        kcal_100g = (
            round(float(kcal_raw), 1)
            if isinstance(kcal_raw, (int, float)) and kcal_raw > 0
            else None
        )
        desc = str(it.get("description") or "").strip()
        img_url = _extract_image_url(it.get("media"))

        entry: dict[str, Any] = {
            "id": str(it.get("_id") or it.get("hurl") or name),
            "name": name,
            "category": cat_name,
            "category_order": cat_rank.get(cid, 999),
            "price": price,
            "url": clean_url,
        }
        if desc:
            entry["description"] = desc
        if weight_display:
            entry["weight_display"] = weight_display
        if amount is not None:
            entry["weight_grams"] = amount
        if price_per_100 is not None:
            entry["price_per_100"] = price_per_100
            entry["unit_100_label"] = unit_100
        if kcal_100g is not None:
            entry["kcal_100g"] = kcal_100g
        if img_url:
            entry["image_url"] = img_url

        items.append(entry)
        cat_counts[cat_name] = cat_counts.get(cat_name, 0) + 1

    items.sort(key=lambda x: (x["category_order"], x["name"]))
    for it in items:
        it.pop("category_order", None)

    categories: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for cid in cat_order:
        cname = cat_names[cid]
        cnt = cat_counts.get(cname, 0)
        if cnt > 0 and cname not in seen_names:
            seen_names.add(cname)
            categories.append({"name": cname, "count": cnt})
    for cname, cnt in cat_counts.items():
        if cname not in seen_names and cnt > 0:
            categories.append({"name": cname, "count": cnt})

    return {
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "source": "puzata_hata",
        "place_name": place_name,
        "source_url": source_url,
        "total_items": len(items),
        "categories": categories,
        "items": items,
    }


class PuzataHataParser:
    def __init__(self, timeout: float = 20.0) -> None:
        self.timeout = timeout

    async def fetch_menu(self, url: str = DEFAULT_URL) -> dict[str, Any]:
        async with httpx.AsyncClient(
            headers=DEFAULT_HEADERS, follow_redirects=True, timeout=self.timeout
        ) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return parse_choiceqr_html(resp.text, source_url=url)
