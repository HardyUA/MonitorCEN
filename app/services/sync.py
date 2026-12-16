from __future__ import annotations

import asyncio
from typing import Optional

from app.config import Settings, settings as default_settings
from app.db import Database, utc_now_iso
from app.models import STORE_LABELS, NormalizedProduct, StoreId, SyncResult
from app.parsers.atb import ATBParser
from app.parsers.base import BaseStoreParser, BlockedByAntiBotError
from app.parsers.ekomarket import EkoMarketParser
from app.parsers.silpo import SilpoParser
from app.services.normalizer import normalize_product


class SyncService:
    def __init__(self, db: Database, cfg: Optional[Settings] = None) -> None:
        self.db = db
        self.cfg = cfg or default_settings
        self.parsers: dict[StoreId, BaseStoreParser] = {
            "silpo": SilpoParser(self.cfg),
            "atb": ATBParser(self.cfg),
            "ekomarket": EkoMarketParser(self.cfg),
        }
        self._locks: dict[StoreId, asyncio.Lock] = {
            "silpo": asyncio.Lock(),
            "atb": asyncio.Lock(),
            "ekomarket": asyncio.Lock(),
        }

    async def sync_store(
        self, store: StoreId, max_pages: Optional[int] = None
    ) -> SyncResult:
        lock = self._locks[store]
        if lock.locked():
            return SyncResult(
                store=store,
                store_label=STORE_LABELS[store],
                status="error",
                message="Синхронизация этого магазина уже выполняется.",
                finished_at=utc_now_iso(),
            )

        async with lock:
            started_at = utc_now_iso()
            parser = self.parsers[store]
            try:
                raw_items = await parser.fetch_discounts(max_pages=max_pages)
                now = utc_now_iso()
                normalized = [normalize_product(r, updated_at=now) for r in raw_items]
                saved = self.db.upsert_products(normalized)
                promo_count = sum(1 for x in normalized if x.is_promo or (x.discount_pct or 0) > 0)
                msg = f"Загружено {saved} товаров ({promo_count} со скидкой)"
                self.db.record_sync_run(
                    store=store,
                    started_at=started_at,
                    finished_at=now,
                    status="ok",
                    items_count=saved,
                    promo_count=promo_count,
                    message=msg,
                )
                return SyncResult(
                    store=store,
                    store_label=STORE_LABELS[store],
                    status="ok",
                    items_count=saved,
                    promo_count=promo_count,
                    message=msg,
                    finished_at=now,
                )
            except BlockedByAntiBotError as exc:
                now = utc_now_iso()
                msg = str(exc)
                self.db.record_sync_run(
                    store=store,
                    started_at=started_at,
                    finished_at=now,
                    status="blocked",
                    items_count=0,
                    promo_count=0,
                    message=msg,
                )
                return SyncResult(
                    store=store,
                    store_label=STORE_LABELS[store],
                    status="blocked",
                    message=msg,
                    finished_at=now,
                )
            except Exception as exc:
                now = utc_now_iso()
                msg = f"Ошибка синхронизации: {type(exc).__name__}: {exc}"
                self.db.record_sync_run(
                    store=store,
                    started_at=started_at,
                    finished_at=now,
                    status="error",
                    items_count=0,
                    promo_count=0,
                    message=msg,
                )
                return SyncResult(
                    store=store,
                    store_label=STORE_LABELS[store],
                    status="error",
                    message=msg,
                    finished_at=now,
                )

    async def sync_all(
        self,
        stores: Optional[list[StoreId]] = None,
        max_pages: Optional[int] = None,
    ) -> list[SyncResult]:
        targets: list[StoreId] = stores or ["silpo", "atb", "ekomarket"]
        results = await asyncio.gather(
            *(self.sync_store(s, max_pages=max_pages) for s in targets)
        )
        return list(results)

    def import_atb_html(self, html: str) -> SyncResult:
        started_at = utc_now_iso()
        raw_items = ATBParser.parse_html_snapshot(html, default_category="import", force_promo=True)
        now = utc_now_iso()
        normalized = [normalize_product(r, updated_at=now) for r in raw_items]
        saved = self.db.upsert_products(normalized)
        promo_count = sum(1 for x in normalized if x.is_promo or (x.discount_pct or 0) > 0)
        msg = f"Импортировано из HTML: {saved} товаров"
        self.db.record_sync_run(
            store="atb",
            started_at=started_at,
            finished_at=now,
            status="ok" if saved > 0 else "error",
            items_count=saved,
            promo_count=promo_count,
            message=msg if saved > 0 else "В HTML-файле не найдено карточек товаров АТБ",
        )
        return SyncResult(
            store="atb",
            store_label=STORE_LABELS["atb"],
            status="ok" if saved > 0 else "error",
            items_count=saved,
            promo_count=promo_count,
            message=msg if saved > 0 else "В HTML-файле не найдено карточек товаров АТБ",
            finished_at=now,
        )

    async def live_search_all(
        self, uk_query: str, stores: Optional[list[StoreId]] = None, limit: int = 80
    ) -> tuple[list[NormalizedProduct], dict[str, str]]:
        targets: list[StoreId] = stores or ["silpo", "atb", "ekomarket"]
        per_store_limit: dict[StoreId, int] = {
            "silpo": min(max(limit, 80), 100),
            "atb": min(limit, 50),
            "ekomarket": min(limit, 60),
        }

        async def _search_one(s: StoreId):
            return s, await self.parsers[s].search_products(
                uk_query, limit=per_store_limit[s]
            )

        raw_outcomes = await asyncio.gather(
            *(_search_one(s) for s in targets), return_exceptions=True
        )
        now = utc_now_iso()
        collected: list[NormalizedProduct] = []
        errors: dict[str, str] = {}

        for store_id, outcome in zip(targets, raw_outcomes):
            if isinstance(outcome, Exception):
                errors[store_id] = str(outcome)
                continue
            _, raw_list = outcome
            norm_list = [normalize_product(r, updated_at=now) for r in raw_list]
            if norm_list:
                self.db.upsert_products(norm_list)
                collected.extend(norm_list)

        return collected, errors
