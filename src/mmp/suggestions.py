from __future__ import annotations

import asyncio
import json
import urllib.parse
import urllib.request
from collections import OrderedDict
from typing import Any

from .logging_config import get_logger
from .net import open_url

logger = get_logger("suggestions")

SUGGEST_URL = "https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&q={}"


class SuggestionService:
    """Fetches fast real-time search suggestions for music tracks and artists."""

    def __init__(self, cache_size: int = 64, proxy_url: str = "") -> None:
        self.cache_size = cache_size
        self.proxy_url = proxy_url
        self._cache: OrderedDict[str, list[str]] = OrderedDict()

    def _get_cached(self, query: str) -> list[str] | None:
        key = query.strip().casefold()
        if key in self._cache:
            self._cache.move_to_end(key)
            return list(self._cache[key])
        return None

    def _set_cached(self, query: str, suggestions: list[str]) -> None:
        key = query.strip().casefold()
        self._cache[key] = list(suggestions)
        self._cache.move_to_end(key)
        while len(self._cache) > self.cache_size:
            self._cache.popitem(last=False)

    def fetch_sync(self, query: str, max_results: int = 6) -> list[str]:
        clean = query.strip()
        if not clean or len(clean) < 2:
            return []

        cached = self._get_cached(clean)
        if cached is not None:
            return cached

        encoded = urllib.parse.quote(clean)
        url = SUGGEST_URL.format(encoded)
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            )
        }
        try:
            req = urllib.request.Request(url, headers=headers)
            with open_url(req, timeout=2.5, proxy_url=self.proxy_url) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                if isinstance(data, list) and len(data) >= 2 and isinstance(data[1], list):
                    results = [str(item) for item in data[1][:max_results]]
                    self._set_cached(clean, results)
                    return results
        except Exception as exc:
            logger.debug("Failed to fetch suggestions for %r: %s", clean, exc)
        return []

    async def get_suggestions(self, query: str, max_results: int = 6) -> list[str]:
        clean = query.strip()
        if not clean or len(clean) < 2:
            return []
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self.fetch_sync, clean, max_results)

