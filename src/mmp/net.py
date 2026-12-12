from __future__ import annotations

import urllib.request
from typing import Any
from urllib.parse import urlparse


def is_loopback_url(url: str) -> bool:
    """Return True if URL targets local loopback (127.0.0.1, localhost, ::1)."""
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return False
    return host in ("127.0.0.1", "localhost", "::1")


def build_opener(url: str, proxy_url: str = "") -> urllib.request.OpenerDirector:
    """Build a urllib opener that always bypasses OS proxies for loopback and honors proxy_url otherwise."""
    if is_loopback_url(url):
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    clean_proxy = (proxy_url or "").strip()
    if clean_proxy:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": clean_proxy, "https": clean_proxy})
        )
    return urllib.request.build_opener()


def open_url(
    req_or_url: urllib.request.Request | str,
    *,
    timeout: float = 12.0,
    proxy_url: str = "",
) -> Any:
    """Open an HTTP(S) URL or Request with safe loopback bypass and optional explicit proxy."""
    url = req_or_url.full_url if isinstance(req_or_url, urllib.request.Request) else str(req_or_url)
    opener = build_opener(url, proxy_url=proxy_url)
    return opener.open(req_or_url, timeout=timeout)
