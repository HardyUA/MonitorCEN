from __future__ import annotations

import asyncio
import random
from abc import ABC, abstractmethod
from typing import Optional

import httpx

from app.config import Settings, settings as default_settings
from app.models import RawProduct, StoreId


class BlockedByAntiBotError(RuntimeError):
    """Raised when a store returns an anti-bot or Cloudflare challenge."""


class BaseStoreParser(ABC):
    store_id: StoreId

    def __init__(self, cfg: Optional[Settings] = None) -> None:
        self.cfg = cfg or default_settings

    def _default_headers(self) -> dict[str, str]:
        return {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "uk-UA,uk;q=0.9,ru;q=0.7,en;q=0.5",
        }

    def _make_client(self, extra_headers: Optional[dict[str, str]] = None) -> httpx.AsyncClient:
        headers = self._default_headers()
        if extra_headers:
            headers.update(extra_headers)
        return httpx.AsyncClient(
            headers=headers,
            timeout=httpx.Timeout(20.0, connect=10.0),
            follow_redirects=True,
        )

    async def _polite_delay(self) -> None:
        delay = max(0.05, self.cfg.request_delay_sec) + random.uniform(0.08, 0.3)
        await asyncio.sleep(delay)

    @staticmethod
    def check_antibot(response: httpx.Response, store_name: str) -> None:
        cf_mitigated = response.headers.get("cf-mitigated", "")
        text_head = response.text[:1500].lower() if response.text else ""
        if (
            response.status_code in (403, 503)
            or cf_mitigated.lower() == "challenge"
            or "just a moment" in text_head
            or "cf-turnstile" in text_head
            or "challenge-platform" in text_head
        ):
            raise BlockedByAntiBotError(
                f"{store_name}: сайт включил антибот-проверку (HTTP {response.status_code}). "
                "Используйте загрузку сохранённого HTML-файла в дашборде."
            )

    @abstractmethod
    async def fetch_discounts(self, max_pages: Optional[int] = None) -> list[RawProduct]:
        ...

    @abstractmethod
    async def search_products(self, query: str, limit: int = 40) -> list[RawProduct]:
        ...
