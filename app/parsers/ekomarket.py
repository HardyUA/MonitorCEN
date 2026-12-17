from __future__ import annotations

from typing import Any, Optional

from app.models import RawProduct, StoreId
from app.parsers.base import BaseStoreParser

ZAKAZ_API_BASE = "https://stores-api.zakaz.ua"
DEFAULT_EKO_STORE_ID = "482800030"


class EkoMarketParser(BaseStoreParser):
    store_id: StoreId = "ekomarket"

    def __init__(self, cfg=None) -> None:
        super().__init__(cfg)
        self._resolved_store_id: Optional[str] = self.cfg.eko_store_id or None

    async def _get_store_id(self, client) -> str:
        if self._resolved_store_id:
            return self._resolved_store_id
        try:
            resp = await client.get(f"{ZAKAZ_API_BASE}/stores/")
            if resp.status_code == 200:
                stores = resp.json()
                eko_stores = [
                    s
                    for s in stores
                    if "eko" in str(s.get("retail_chain", "")).lower()
                    or "еко" in str(s.get("name", "")).lower()
                ]
                city_lower = self.cfg.city.lower()
                city_aliases = {city_lower}
                if city_lower in ("київ", "киев", "kyiv", "kiev"):
                    city_aliases.update({"київ", "киев", "kyiv", "kiev"})
                matched = [
                    s
                    for s in eko_stores
                    if str(s.get("city", "")).lower() in city_aliases
                ]
                chosen = matched[0] if matched else (eko_stores[0] if eko_stores else None)
                if chosen and chosen.get("id"):
                    self._resolved_store_id = str(chosen["id"])
                    return self._resolved_store_id
        except Exception:
            pass
        self._resolved_store_id = DEFAULT_EKO_STORE_ID
        return self._resolved_store_id

    @staticmethod
    def parse_item(item: dict[str, Any], force_promo: bool = False) -> Optional[RawProduct]:
        title = (item.get("title") or "").strip()
        price_kop = item.get("price")
        if not title or price_kop is None:
            return None

        try:
            price = round(float(price_kop) / 100.0, 2)
        except (TypeError, ValueError):
            return None
        if price <= 0:
            return None

        discount = item.get("discount") or {}
        old_price: Optional[float] = None
        discount_pct: Optional[int] = None
        promo_until: Optional[str] = None
        if isinstance(discount, dict) and discount.get("status"):
            old_kop = discount.get("old_price")
            if old_kop:
                val = round(float(old_kop) / 100.0, 2)
                if val > price:
                    old_price = val
            if discount.get("value"):
                try:
                    discount_pct = int(discount["value"])
                except (TypeError, ValueError):
                    discount_pct = None
            promo_until = discount.get("due_date") or None

        ext_id = str(item.get("ean") or item.get("sku") or item.get("slug") or "")
        if not ext_id:
            return None

        producer = item.get("producer") or {}
        brand: Optional[str] = None
        if isinstance(producer, dict):
            tm = (producer.get("trademark") or "").strip()
            if tm and tm.lower() not in ("без тм", "without-brand", "без марки"):
                brand = tm

        weight = item.get("weight")
        volume = item.get("volume")
        unit = str(item.get("unit") or "").lower()
        ratio_hint: Optional[str] = None
        if weight and float(weight) > 0:
            ratio_hint = f"{int(weight)} г" if float(weight).is_integer() else f"{weight} г"
        elif volume and float(volume) > 0:
            ratio_hint = f"{int(volume)} мл" if float(volume).is_integer() else f"{volume} мл"
        elif unit in ("kg", "кг"):
            ratio_hint = "1 кг"
        elif unit in ("l", "л"):
            ratio_hint = "1 л"
        elif unit in ("pcs", "шт"):
            ratio_hint = "1 шт"

        img = item.get("img") or {}
        image_url = None
        if isinstance(img, dict):
            image_url = img.get("s350x350") or img.get("s200x200") or img.get("s150x150")

        is_promo = bool(force_promo or (old_price is not None and old_price > price) or (discount_pct or 0) > 0)

        return RawProduct(
            store="ekomarket",
            external_id=ext_id,
            title=title,
            brand=brand,
            category_raw=item.get("parent_category_id") or item.get("category_id") or None,
            price=price,
            old_price=old_price,
            discount_pct=discount_pct,
            ratio_hint=ratio_hint,
            promo_until=promo_until,
            image_url=image_url,
            product_url=item.get("web_url") or None,
            in_stock=bool(item.get("in_stock", True)),
            is_promo=is_promo,
        )

    async def fetch_discounts(self, max_pages: Optional[int] = None) -> list[RawProduct]:
        pages = max_pages if max_pages is not None else self.cfg.max_pages_per_store
        results: list[RawProduct] = []
        seen_ids: set[str] = set()

        async with self._make_client({"Accept-Language": "uk"}) as client:
            store_id = await self._get_store_id(client)
            for page in range(1, pages + 1):
                resp = await client.get(
                    f"{ZAKAZ_API_BASE}/stores/{store_id}/products/promotion/",
                    params={"page": page, "per_page": 100},
                )
                self.check_antibot(resp, "ЕКО-маркет")
                if resp.status_code == 404:
                    break
                resp.raise_for_status()
                payload = resp.json()
                raw_items = payload.get("results") or []
                if not raw_items:
                    break

                for raw in raw_items:
                    parsed = self.parse_item(raw, force_promo=True)
                    if parsed and parsed.external_id not in seen_ids:
                        seen_ids.add(parsed.external_id)
                        results.append(parsed)

                if len(results) >= int(payload.get("count") or 0):
                    break
                await self._polite_delay()

        return results

    async def search_products(self, query: str, limit: int = 60) -> list[RawProduct]:
        if not query.strip():
            return []
        results: list[RawProduct] = []
        seen_ids: set[str] = set()
        max_pages = 2 if limit > 30 else 1
        async with self._make_client({"Accept-Language": "uk"}) as client:
            store_id = await self._get_store_id(client)
            for page in range(1, max_pages + 1):
                resp = await client.get(
                    f"{ZAKAZ_API_BASE}/stores/{store_id}/products/search/",
                    params={"q": query.strip(), "page": page, "per_page": min(limit, 100)},
                )
                self.check_antibot(resp, "ЕКО-маркет")
                if resp.status_code == 404:
                    break
                resp.raise_for_status()
                payload = resp.json()
                raw_items = payload.get("results") or []
                if not raw_items:
                    break
                for raw in raw_items:
                    parsed = self.parse_item(raw, force_promo=False)
                    if parsed and parsed.external_id not in seen_ids:
                        seen_ids.add(parsed.external_id)
                        results.append(parsed)
                        if len(results) >= limit:
                            return results
                if len(results) >= int(payload.get("count") or 0):
                    break
        return results
