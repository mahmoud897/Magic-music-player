from __future__ import annotations

import pytest

from mmp.suggestions import SuggestionService


def test_suggestions_cache() -> None:
    svc = SuggestionService(cache_size=5)
    assert svc._get_cached("test") is None

    svc._set_cached("test", ["test 1", "test 2"])
    assert svc._get_cached("test") == ["test 1", "test 2"]
    assert svc._get_cached("TEST ") == ["test 1", "test 2"]  # case-insensitive and stripped


def test_suggestions_short_query() -> None:
    svc = SuggestionService()
    assert svc.fetch_sync("") == []
    assert svc.fetch_sync("a") == []


@pytest.mark.asyncio
async def test_suggestions_async_short_query() -> None:
    svc = SuggestionService()
    res = await svc.get_suggestions("x")
    assert res == []

