from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional
from urllib.parse import urljoin, urlparse

import httpx

BASE_URL = "https://glovoapp.com"
DEFAULT_CATEGORY_URL = "https://glovoapp.com/uk/ua/kyiv-right-bank/categories/yizha_1"
EXTRA_STORES_PATH = Path(__file__).resolve().parent.parent / "data" / "glovo_extra_stores.json"


def load_extra_stores(path: Path = EXTRA_STORES_PATH) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [x for x in data if isinstance(x, dict) and x.get("slug") and x.get("url")]
    except Exception:
        return []

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "uk-UA,uk;q=0.9,en-US;q=0.8,en;q=0.7",
}

_FLIGHT_CHUNK_RE = re.compile(r'self\.__next_f\.push\(\[1,"((?:\\.|[^"\\])*)"\]\)')
_SUBTYPE_HREF_RE = re.compile(r'href="([^"]*\?type=[^"&]+)"')


def extract_next_flight_text(html: str) -> str:
    """Decode and concatenate Next.js RSC flight chunks embedded in HTML."""
    chunks = _FLIGHT_CHUNK_RE.findall(html)
    out: list[str] = []
    for chunk in chunks:
        try:
            out.append(json.loads(f'"{chunk}"'))
        except Exception:
            continue
    return "".join(out)


def _find_enclosing_object_start(text: str, pos: int, max_lookback: int = 6000) -> Optional[int]:
    """Walk backward from pos to find the opening '{' of the enclosing JSON object."""
    limit = max(0, pos - max_lookback)
    depth = 0
    in_string = False
    i = pos - 1
    while i >= limit:
        ch = text[i]
        if ch == '"':
            # Count consecutive preceding backslashes to distinguish escaped quote
            bs = 0
            j = i - 1
            while j >= limit and text[j] == "\\":
                bs += 1
                j -= 1
            if bs % 2 == 0:
                in_string = not in_string
        elif not in_string:
            if ch == "}":
                depth += 1
            elif ch == "{":
                if depth == 0:
                    return i
                depth -= 1
        i -= 1
    return None


def _iter_enclosing_json_objects(
    text: str, marker: str, max_lookback: int = 6000
) -> Iterator[dict[str, Any]]:
    decoder = json.JSONDecoder()
    seen_starts: set[int] = set()
    idx = 0
    while True:
        pos = text.find(marker, idx)
        if pos == -1:
            break
        idx = pos + len(marker)
        start = _find_enclosing_object_start(text, pos, max_lookback=max_lookback)
        if start is None or start in seen_starts:
            continue
        seen_starts.add(start)
        try:
            obj, _ = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            yield obj


def _city_prefix_from_url(category_url: str) -> str:
    parsed = urlparse(category_url)
    parts = [p for p in parsed.path.split("/") if p]
    if "categories" in parts:
        cidx = parts.index("categories")
        return "/" + "/".join(parts[:cidx])
    return "/uk/ua/kyiv-right-bank"


def extract_subtype_urls(html: str, category_url: str = DEFAULT_CATEGORY_URL) -> list[str]:
    """Extract unique cuisine subtype filter URLs (?type=...) for the same category."""
    parsed_cat = urlparse(category_url)
    base_path = parsed_cat.path.rstrip("/")
    seen: set[str] = set()
    urls: list[str] = []
    for raw_href in _SUBTYPE_HREF_RE.findall(html):
        href = raw_href.replace("&amp;", "&")
        full = urljoin(BASE_URL, href)
        p = urlparse(full)
        if p.path.rstrip("/") != base_path:
            continue
        if full not in seen:
            seen.add(full)
            urls.append(full)
    return urls


def parse_restaurants_from_html(
    html: str, category_url: str = DEFAULT_CATEGORY_URL
) -> list[dict[str, Any]]:
    """Extract restaurant cards from a Glovo category page HTML."""
    flight = extract_next_flight_text(html)
    if not flight:
        return []

    city_prefix = _city_prefix_from_url(category_url)
    seen_slugs: set[str] = set()
    restaurants: list[dict[str, Any]] = []

    for obj in _iter_enclosing_json_objects(flight, '"slug":"'):
        slug = obj.get("slug")
        title = obj.get("title") or obj.get("name")
        if not slug or not title:
            continue
        if "deliveryFee" not in obj and "eta" not in obj:
            continue
        if slug in seen_slugs:
            continue
        seen_slugs.add(slug)

        ratings = obj.get("ratings") or {}
        delivery = obj.get("deliveryFee") or {}
        raw_promos = obj.get("promotions") or []
        promos: list[dict[str, Any]] = []
        for p in raw_promos:
            if not isinstance(p, dict):
                continue
            promos.append(
                {
                    "type": p.get("type"),
                    "benefit": p.get("benefit"),
                    "description": p.get("description"),
                    "is_prime": bool(p.get("isPrime", False)),
                }
            )

        restaurants.append(
            {
                "id": str(obj.get("id", "")),
                "slug": str(slug),
                "name": str(title).strip(),
                "url": f"{BASE_URL}{city_prefix}/stores/{slug}",
                "cuisine": obj.get("tag"),
                "rating": ratings.get("score"),
                "votes": ratings.get("votes"),
                "eta": obj.get("eta"),
                "delivery_fee": delivery.get("effectiveFee"),
                "base_delivery_fee": delivery.get("baseFee"),
                "free_delivery": bool(delivery.get("isFreeDeliveryFee", False)),
                "in_store_prices": bool(obj.get("inStorePrices", False)),
                "promotions": promos,
                "has_promo": bool(promos),
            }
        )

    return restaurants


def _pick_best_promo(promos: list[dict[str, Any]], base_price: float) -> Optional[dict[str, Any]]:
    if not promos:
        return None

    def _sort_key(p: dict[str, Any]) -> tuple[float, float]:
        p_price = p.get("price")
        p_pct = p.get("percentage") or 0
        eff = float(p_price) if isinstance(p_price, (int, float)) else base_price
        return (-float(p_pct), eff)

    return sorted(promos, key=_sort_key)[0]


def parse_menu_from_html(
    html: str,
    store_meta: Optional[dict[str, Any]] = None,
    promos_only: bool = False,
) -> list[dict[str, Any]]:
    """Extract menu items (and regular vs Prime promotions) from a Glovo store page HTML."""
    flight = extract_next_flight_text(html)
    if not flight:
        return []

    meta = store_meta or {}
    seen_keys: set[str] = set()
    items: list[dict[str, Any]] = []

    for obj in _iter_enclosing_json_objects(flight, '"storeProductId":"'):
        name = obj.get("name")
        price_raw = obj.get("price")
        if not name or not isinstance(price_raw, (int, float)):
            continue
        spid = str(obj.get("storeProductId") or "")
        dedup_key = spid if spid else f"{name}:{price_raw}"
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        base_price = round(float(price_raw), 2)
        raw_promos = [p for p in (obj.get("promotions") or []) if isinstance(p, dict)]
        is_promo = bool(raw_promos)
        if promos_only and not is_promo:
            continue

        regular_promos = [p for p in raw_promos if not p.get("isPrime")]
        prime_promos = [p for p in raw_promos if p.get("isPrime")]

        best_reg = _pick_best_promo(regular_promos, base_price)
        best_prime = _pick_best_promo(prime_promos, base_price)

        effective_price = base_price
        old_price: Optional[float] = None
        discount_pct: Optional[int] = None
        promo_label: Optional[str] = None
        promo_type: Optional[str] = None

        if best_reg is not None:
            promo_label = best_reg.get("title")
            promo_type = best_reg.get("type")
            if isinstance(best_reg.get("price"), (int, float)):
                cand = round(float(best_reg["price"]), 2)
                if cand < base_price:
                    effective_price = cand
                    old_price = base_price
            if isinstance(best_reg.get("percentage"), (int, float)):
                discount_pct = int(round(float(best_reg["percentage"])))

        entry: dict[str, Any] = {
            "id": str(obj.get("id") or spid),
            "name": str(name).strip(),
        }
        desc = (obj.get("description") or "").strip()
        if desc:
            entry["description"] = desc
        img = obj.get("imageUrl")
        if isinstance(img, str) and img.startswith("http"):
            entry["image_url"] = img

        entry["price"] = effective_price
        if old_price is not None:
            entry["old_price"] = old_price
        if discount_pct is not None:
            entry["discount_pct"] = discount_pct
        if promo_label:
            entry["promo_label"] = str(promo_label)
        if promo_type:
            entry["promo_type"] = str(promo_type)

        if best_prime is not None:
            if isinstance(best_prime.get("price"), (int, float)):
                entry["prime_price"] = round(float(best_prime["price"]), 2)
            if isinstance(best_prime.get("percentage"), (int, float)):
                entry["prime_discount_pct"] = int(round(float(best_prime["percentage"])))

        entry["is_promo"] = is_promo
        if meta.get("slug"):
            entry["store_slug"] = meta["slug"]
        if meta.get("name"):
            entry["store_name"] = meta["name"]
        if meta.get("url"):
            entry["store_url"] = meta["url"]
        if meta.get("cuisine"):
            entry["cuisine"] = meta["cuisine"]
        if meta.get("cuisines"):
            entry["cuisines"] = list(meta["cuisines"])

        items.append(entry)

    return items


class GlovoParser:
    def __init__(self, timeout: float = 20.0) -> None:
        self.timeout = timeout

    async def fetch_restaurants(
        self,
        category_url: str = DEFAULT_CATEGORY_URL,
        include_subtypes: bool = False,
        max_subtypes: int = 30,
        concurrency: int = 3,
    ) -> list[dict[str, Any]]:
        def _merge_store(by_slug: dict[str, dict[str, Any]], r: dict[str, Any]) -> None:
            slug = r["slug"]
            c_tag = r.get("cuisine")
            if slug not in by_slug:
                r["cuisines"] = [c_tag] if c_tag else []
                by_slug[slug] = r
                return
            existing = by_slug[slug]
            if c_tag and c_tag not in existing.setdefault("cuisines", []):
                existing["cuisines"].append(c_tag)
            if r.get("has_promo") and not existing.get("has_promo"):
                existing["has_promo"] = True
                existing["promotions"] = r.get("promotions") or []

        async with httpx.AsyncClient(
            headers=DEFAULT_HEADERS, follow_redirects=True, timeout=self.timeout
        ) as client:
            resp = await client.get(category_url)
            resp.raise_for_status()
            html = resp.text

            by_slug: dict[str, dict[str, Any]] = {}
            for r in parse_restaurants_from_html(html, category_url=category_url):
                _merge_store(by_slug, r)

            if include_subtypes and max_subtypes > 0:
                subtype_urls = extract_subtype_urls(html, category_url=category_url)[:max_subtypes]
                sem = asyncio.Semaphore(max(1, concurrency))

                async def _fetch_sub(sub_url: str) -> list[dict[str, Any]]:
                    async with sem:
                        try:
                            sub_resp = await client.get(sub_url)
                            sub_resp.raise_for_status()
                            return parse_restaurants_from_html(
                                sub_resp.text, category_url=category_url
                            )
                        except httpx.HTTPError:
                            return []

                batches = await asyncio.gather(*(_fetch_sub(u) for u in subtype_urls))
                for batch in batches:
                    for r in batch:
                        _merge_store(by_slug, r)

            for extra in load_extra_stores():
                slug = str(extra["slug"])
                c_tag = extra.get("cuisine")
                if slug not in by_slug:
                    by_slug[slug] = {
                        "id": str(extra.get("id", slug)),
                        "slug": slug,
                        "name": str(extra.get("name") or slug),
                        "url": str(extra["url"]),
                        "cuisine": c_tag,
                        "cuisines": [c_tag] if c_tag else [],
                        "rating": extra.get("rating"),
                        "votes": extra.get("votes"),
                        "eta": extra.get("eta"),
                        "delivery_fee": extra.get("delivery_fee"),
                        "base_delivery_fee": extra.get("base_delivery_fee"),
                        "free_delivery": bool(extra.get("free_delivery", False)),
                        "in_store_prices": bool(extra.get("in_store_prices", False)),
                        "promotions": extra.get("promotions") or [],
                        "has_promo": True,
                        "_is_extra": True,
                    }

            return list(by_slug.values())

    async def fetch_store_menu(
        self, store: dict[str, Any], promos_only: bool = False
    ) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(
            headers=DEFAULT_HEADERS, follow_redirects=True, timeout=self.timeout
        ) as client:
            resp = await client.get(store["url"])
            resp.raise_for_status()
            return parse_menu_from_html(resp.text, store_meta=store, promos_only=promos_only)

    async def parse_all(
        self,
        category_url: str = DEFAULT_CATEGORY_URL,
        max_stores: int = 250,
        only_promo_stores: bool = True,
        promos_only: bool = True,
        include_subtypes: bool = False,
        max_subtypes: int = 30,
        concurrency: int = 3,
    ) -> dict[str, Any]:
        restaurants = await self.fetch_restaurants(
            category_url=category_url,
            include_subtypes=include_subtypes,
            max_subtypes=max_subtypes,
            concurrency=concurrency,
        )
        promo_restaurants = [r for r in restaurants if r.get("has_promo")]

        targets = promo_restaurants if only_promo_stores else restaurants
        if max_stores <= 0:
            targets = []
        else:
            targets = targets[:max_stores]

        items: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        menus_fetched = 0

        if targets:
            sem = asyncio.Semaphore(max(1, concurrency))
            async with httpx.AsyncClient(
                headers=DEFAULT_HEADERS, follow_redirects=True, timeout=self.timeout
            ) as client:

                async def _fetch_one(store: dict[str, Any]) -> None:
                    nonlocal menus_fetched
                    max_attempts = 3 if store.get("_is_extra") else 2
                    async with sem:
                        try:
                            html = ""
                            for attempt in range(max_attempts):
                                resp = await client.get(store["url"])
                                resp.raise_for_status()
                                html = resp.text
                                if "storeProductId" in html:
                                    break
                                if attempt + 1 < max_attempts:
                                    await asyncio.sleep(0.8)
                            menu_items = parse_menu_from_html(
                                html, store_meta=store, promos_only=promos_only
                            )
                            if store.get("_is_extra"):
                                has_any_promo = any(x.get("is_promo") for x in menu_items)
                                store["has_promo"] = has_any_promo
                                if has_any_promo and not store.get("promotions"):
                                    pcts = [
                                        int(x.get("discount_pct") or x.get("prime_discount_pct") or 0)
                                        for x in menu_items
                                    ]
                                    best_pct = max(pcts) if pcts else 0
                                    if best_pct > 0:
                                        store["promotions"] = [
                                            {
                                                "type": "PERCENTAGE_DISCOUNT",
                                                "benefit": f"-{best_pct}%",
                                                "description": "на деякі продукти",
                                                "is_prime": False,
                                            }
                                        ]
                            items.extend(menu_items)
                            menus_fetched += 1
                        except Exception as exc:
                            errors.append({"store": store["slug"], "error": str(exc)})

                await asyncio.gather(*(_fetch_one(s) for s in targets))

        for r in restaurants:
            r.pop("_is_extra", None)
        promo_restaurants = [r for r in restaurants if r.get("has_promo")]

        items.sort(
            key=lambda x: (
                -(x.get("discount_pct") or x.get("prime_discount_pct") or 0),
                x.get("price") or 0.0,
            )
        )
        promo_items_count = sum(1 for x in items if x.get("is_promo"))

        return {
            "scraped_at": datetime.now(timezone.utc).isoformat(),
            "source": "glovo",
            "category_url": category_url,
            "total_restaurants": len(restaurants),
            "promo_restaurants": len(promo_restaurants),
            "menus_fetched": menus_fetched,
            "errors": errors,
            "total_items": len(items),
            "promo_items": promo_items_count,
            "restaurants": restaurants,
            "items": items,
        }
