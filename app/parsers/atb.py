from __future__ import annotations

import hashlib
import re
from typing import Optional

from bs4 import BeautifulSoup

from app.models import RawProduct, StoreId
from app.parsers.base import BaseStoreParser

ATB_BASE = "https://www.atbmarket.com"
_PRICE_NUM_RE = re.compile(r"(\d+(?:[.,]\d+)?)")
_DISCOUNT_PCT_RE = re.compile(r"-?\s*(\d{1,2})\s*%")
_PROMO_UNTIL_RE = re.compile(r"до\s*(\d{1,2}\.\d{1,2}(?:\.\d{2,4})?)", re.IGNORECASE)
_PAGE_NUM_RE = re.compile(r"[?&]page=(\d+)")


def _extract_price(el) -> Optional[float]:
    if el is None:
        return None
    val_attr = el.get("value") or el.get("data-value")
    if val_attr:
        try:
            return round(float(str(val_attr).replace(",", ".").strip()), 2)
        except ValueError:
            pass
    text = el.get_text("", strip=True).replace(" ", "").replace("\xa0", "")
    m = _PRICE_NUM_RE.search(text)
    if not m:
        return None
    try:
        return round(float(m.group(1).replace(",", ".")), 2)
    except ValueError:
        return None


class ATBParser(BaseStoreParser):
    store_id: StoreId = "atb"

    @staticmethod
    def parse_html_snapshot(
        html: str, default_category: Optional[str] = None, force_promo: bool = True
    ) -> list[RawProduct]:
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select("article.catalog-item")
        results: list[RawProduct] = []
        seen: set[str] = set()

        for card in cards:
            title_el = card.select_one(".catalog-item__title a") or card.select_one(
                ".catalog-item__title"
            )
            if not title_el:
                continue
            title = title_el.get_text(" ", strip=True)
            if not title:
                continue

            href = title_el.get("href") or ""
            product_url = (
                f"{ATB_BASE}{href}"
                if href.startswith("/")
                else (href or None)
            )

            top_el = card.select_one(".product-price__top")
            bottom_el = card.select_one(".product-price__bottom")
            price = _extract_price(top_el)
            if price is None or price <= 0:
                continue

            old_price = _extract_price(bottom_el)
            if old_price is not None and old_price <= price:
                old_price = None

            label_el = card.select_one(".custom-product-label")
            discount_pct: Optional[int] = None
            promo_until: Optional[str] = None
            if label_el:
                label_txt = label_el.get_text(" ", strip=True)
                m_pct = _DISCOUNT_PCT_RE.search(label_txt)
                if m_pct:
                    discount_pct = int(m_pct.group(1))
                m_until = _PROMO_UNTIL_RE.search(label_txt)
                if m_until:
                    promo_until = m_until.group(1)

            unit_el = card.select_one(".product-price__unit")
            ratio_hint: Optional[str] = None
            if unit_el:
                unit_txt = unit_el.get_text(" ", strip=True).lower()
                if "кг" in unit_txt:
                    ratio_hint = "1 кг"
                elif "/л" in unit_txt:
                    ratio_hint = "1 л"

            img_el = card.select_one("img.catalog-item__img") or card.select_one("img")
            image_url = None
            if img_el:
                image_url = img_el.get("data-src") or img_el.get("src") or None
                if image_url and image_url.startswith("/"):
                    image_url = f"{ATB_BASE}{image_url}"

            ext_id = ""
            if href:
                ext_id = href.strip("/").split("/")[-1]
            if not ext_id:
                ext_id = hashlib.md5(title.encode("utf-8")).hexdigest()[:16]
            if ext_id in seen:
                continue
            seen.add(ext_id)

            card_classes = " ".join(card.get("class") or [])
            cat_raw = default_category
            if "alco" in card_classes:
                cat_raw = "alcohol"

            is_promo = bool(
                force_promo
                or (old_price is not None and old_price > price)
                or (discount_pct or 0) > 0
            )

            results.append(
                RawProduct(
                    store="atb",
                    external_id=ext_id,
                    title=title,
                    category_raw=cat_raw,
                    price=price,
                    old_price=old_price,
                    discount_pct=discount_pct,
                    ratio_hint=ratio_hint,
                    promo_until=promo_until,
                    image_url=image_url,
                    product_url=product_url,
                    in_stock=True,
                    is_promo=is_promo,
                )
            )
        return results

    @staticmethod
    def _extract_max_page(html: str) -> int:
        soup = BeautifulSoup(html, "html.parser")
        max_p = 1
        for a in soup.select(".product-pagination__link"):
            href = a.get("href") or ""
            m = _PAGE_NUM_RE.search(href)
            if m:
                max_p = max(max_p, int(m.group(1)))
        return max_p

    async def fetch_discounts(self, max_pages: Optional[int] = None) -> list[RawProduct]:
        per_section_cap = max_pages if max_pages is not None else self.cfg.max_pages_per_store
        sections = [
            ("/catalog/economy", "economy"),
            ("/catalog/388-aktsiya-7-dniv", "7days"),
            ("/promo/znyzhky", "znyzhky"),
            ("/promo/sale_tovari", "sale"),
        ]
        results: list[RawProduct] = []
        seen_ids: set[str] = set()

        async with self._make_client(
            {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
        ) as client:
            for path, section_name in sections:
                section_seen: set[str] = set()
                known_last_page = 1
                for page in range(1, per_section_cap + 1):
                    url = f"{ATB_BASE}{path}" if page == 1 else f"{ATB_BASE}{path}?page={page}"
                    resp = await client.get(url)
                    self.check_antibot(resp, "АТБ")
                    if resp.status_code == 404:
                        break
                    resp.raise_for_status()

                    known_last_page = max(known_last_page, self._extract_max_page(resp.text))
                    parsed_page = self.parse_html_snapshot(
                        resp.text, default_category=section_name, force_promo=False
                    )
                    if not parsed_page:
                        break

                    page_new_in_section = 0
                    for item in parsed_page:
                        if item.external_id not in section_seen:
                            section_seen.add(item.external_id)
                            page_new_in_section += 1
                        if item.external_id not in seen_ids:
                            seen_ids.add(item.external_id)
                            results.append(item)

                    if page_new_in_section == 0 or page >= known_last_page:
                        break
                    await self._polite_delay()

        return results

    async def search_products(self, query: str, limit: int = 50) -> list[RawProduct]:
        if not query.strip():
            return []
        async with self._make_client(
            {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
        ) as client:
            resp = await client.get(f"{ATB_BASE}/sch", params={"query": query.strip()})
            self.check_antibot(resp, "АТБ")
            resp.raise_for_status()
            items = self.parse_html_snapshot(resp.text, force_promo=False)
            return items[:limit]
