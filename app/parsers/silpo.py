from __future__ import annotations

from typing import Any, Optional

from app.models import RawProduct, StoreId
from app.parsers.base import BaseStoreParser

SILPO_API_BASE = "https://sf-ecom-api.silpo.ua/v1/uk/branches"
SILPO_IMG_PREFIX = "https://images.silpo.ua/products/300x300/webp/"
DEFAULT_KYIV_BRANCH_ID = "1ed43e73-051b-6842-a111-a5ad042eb496"
DARKSTORE_BRANCH_ID = "00000000-0000-0000-0000-000000000000"


class SilpoParser(BaseStoreParser):
    store_id: StoreId = "silpo"

    def __init__(self, cfg=None) -> None:
        super().__init__(cfg)
        self._resolved_branch_id: Optional[str] = self.cfg.silpo_branch_id or None

    async def _get_branch_id(self, client) -> tuple[str, str]:
        if self._resolved_branch_id:
            dtype = (
                "DeliveryHome"
                if self._resolved_branch_id == DARKSTORE_BRANCH_ID
                else "SelfPickup"
            )
            return self._resolved_branch_id, dtype

        try:
            resp = await client.get(
                SILPO_API_BASE,
                params={"limit": 15, "city": self.cfg.city or "Київ"},
            )
            if resp.status_code == 200:
                branches = resp.json().get("items") or []
                for b in branches:
                    if b.get("open") and b.get("hasPickup") and b.get("branchId"):
                        self._resolved_branch_id = str(b["branchId"])
                        return self._resolved_branch_id, "SelfPickup"
                if branches and branches[0].get("branchId"):
                    self._resolved_branch_id = str(branches[0]["branchId"])
                    return self._resolved_branch_id, "SelfPickup"
        except Exception:
            pass

        self._resolved_branch_id = DEFAULT_KYIV_BRANCH_ID
        return self._resolved_branch_id, "SelfPickup"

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

        # Only treat as promotional when there is an actual price reduction (old_price > price),
        # avoiding non-discounted "only_online" / "melkoopt" badge items with 0% discount.
        has_real_discount = old_price is not None and old_price > price
        is_promo = bool(has_real_discount)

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

    async def fetch_discounts(self, max_pages: Optional[int] = None) -> list[RawProduct]:
        pages = max_pages if max_pages is not None else self.cfg.max_pages_per_store
        page_size = 100
        results: list[RawProduct] = []
        seen_ids: set[str] = set()

        async with self._make_client() as client:
            branch_id, delivery_type = await self._get_branch_id(client)
            for page in range(pages):
                params = {
                    "limit": page_size,
                    "offset": page * page_size,
                    "deliveryType": delivery_type,
                    "mustHavePromotion": "true",
                    "sortBy": "popularity",
                    "sortDirection": "desc",
                }
                resp = await client.get(
                    f"{SILPO_API_BASE}/{branch_id}/products", params=params
                )
                self.check_antibot(resp, "Сільпо")
                resp.raise_for_status()
                payload = resp.json()
                raw_items = payload.get("items") or []
                if not raw_items:
                    break

                for raw in raw_items:
                    parsed = self.parse_item(raw, force_promo=False)
                    if (
                        parsed
                        and parsed.is_promo
                        and parsed.external_id not in seen_ids
                    ):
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
            branch_id, delivery_type = await self._get_branch_id(client)
            params = {
                "limit": min(limit, 100),
                "offset": 0,
                "deliveryType": delivery_type,
                "search": query.strip(),
            }
            resp = await client.get(
                f"{SILPO_API_BASE}/{branch_id}/products", params=params
            )
            self.check_antibot(resp, "Сільпо")
            resp.raise_for_status()
            for raw in resp.json().get("items") or []:
                parsed = self.parse_item(raw, force_promo=False)
                if parsed:
                    results.append(parsed)
        return results
