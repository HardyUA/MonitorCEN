from __future__ import annotations

from typing import Any, Optional

from app.models import RawProduct, StoreId
from app.parsers.base import BaseStoreParser

SILPO_API_BASE = "https://sf-ecom-api.silpo.ua/v1/uk/branches"
SILPO_IMG_PREFIX = "https://images.silpo.ua/products/300x300/webp/"


class SilpoParser(BaseStoreParser):
    store_id: StoreId = "silpo"

    @property
    def branch_id(self) -> str:
        return self.cfg.silpo_branch_id or "00000000-0000-0000-0000-000000000000"

    @staticmethod
    def parse_item(item: dict[str, Any], force_promo: bool = False) -> Optional[RawProduct]:
        title = (item.get("title") or "").strip()
        price_raw = item.get("displayPrice")
        if price_raw is None:
            price_raw = item.get("price")
        if not title or price_raw is None:
            return None

        try:
            price = float(price_raw)
        except (TypeError, ValueError):
            return None
        if price <= 0:
            return None

        old_raw = item.get("displayOldPrice")
        if old_raw is None:
            old_raw = item.get("oldPrice")
        old_price: Optional[float] = None
        if old_raw is not None:
            try:
                val = float(old_raw)
                if val > price:
                    old_price = val
            except (TypeError, ValueError):
                old_price = None

        ext_id = str(item.get("externalProductId") or item.get("id") or "")
        if not ext_id:
            return None

        icon = item.get("icon") or ""
        if icon and not str(icon).startswith("http"):
            image_url = f"{SILPO_IMG_PREFIX}{icon}"
        else:
            image_url = icon or None

        slug = item.get("slug") or ""
        product_url = f"https://silpo.ua/product/{slug}" if slug else None

        ratio_hint = item.get("displayRatio") or item.get("ratio") or None
        stock_val = item.get("stock")
        in_stock = True if stock_val is None else float(stock_val) > 0

        is_promo = bool(force_promo or (old_price is not None and old_price > price) or item.get("promotions"))

        return RawProduct(
            store="silpo",
            external_id=ext_id,
            title=title,
            brand=item.get("brandTitle") or None,
            category_raw=item.get("sectionSlug") or None,
            price=price,
            old_price=old_price,
            ratio_hint=str(ratio_hint) if ratio_hint else None,
            image_url=image_url,
            product_url=product_url,
            in_stock=in_stock,
            is_promo=is_promo,
        )

    async def _discover_promo_set(self, client) -> str:
        try:
            resp = await client.get(f"{SILPO_API_BASE}/{self.branch_id}/sets")
            if resp.status_code == 200:
                items = resp.json().get("items") or []
                for s in items:
                    slug = str(s.get("slug") or "").strip("/")
                    slug_name = slug.split("/")[-1]
                    if "znyzhk" in slug_name or "aktsi" in slug_name or "tsina" in slug_name:
                        return slug_name
                if items:
                    return str(items[0].get("slug", "")).strip("/").split("/")[-1]
        except Exception:
            pass
        return "klatsniznyzhky"

    async def fetch_discounts(self, max_pages: Optional[int] = None) -> list[RawProduct]:
        pages = max_pages if max_pages is not None else self.cfg.max_pages_per_store
        page_size = 100
        results: list[RawProduct] = []
        seen_ids: set[str] = set()

        async with self._make_client() as client:
            promo_set = await self._discover_promo_set(client)
            for page in range(pages):
                params = {
                    "limit": page_size,
                    "offset": page * page_size,
                    "deliveryType": "DeliveryHome",
                    "set": promo_set,
                    "sortBy": "popularity",
                    "sortDirection": "desc",
                }
                resp = await client.get(
                    f"{SILPO_API_BASE}/{self.branch_id}/products", params=params
                )
                self.check_antibot(resp, "Сільпо")
                resp.raise_for_status()
                payload = resp.json()
                raw_items = payload.get("items") or []
                if not raw_items:
                    break

                for raw in raw_items:
                    parsed = self.parse_item(raw, force_promo=True)
                    if parsed and parsed.external_id not in seen_ids:
                        seen_ids.add(parsed.external_id)
                        results.append(parsed)

                total = int(payload.get("total") or 0)
                if (page + 1) * page_size >= total:
                    break
                await self._polite_delay()

        return results

    async def search_products(self, query: str, limit: int = 100) -> list[RawProduct]:
        if not query.strip():
            return []
        results: list[RawProduct] = []
        async with self._make_client() as client:
            params = {
                "limit": min(limit, 100),
                "offset": 0,
                "deliveryType": "DeliveryHome",
                "search": query.strip(),
            }
            resp = await client.get(
                f"{SILPO_API_BASE}/{self.branch_id}/products", params=params
            )
            self.check_antibot(resp, "Сільпо")
            resp.raise_for_status()
            for raw in resp.json().get("items") or []:
                parsed = self.parse_item(raw, force_promo=False)
                if parsed:
                    results.append(parsed)
        return results
