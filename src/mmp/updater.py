from __future__ import annotations

import asyncio
import json
import re
import time
import urllib.request
from dataclasses import dataclass
from functools import partial
from typing import Any

from . import __version__
from .logging_config import get_logger
from .net import open_url

logger = get_logger("updater")

GITHUB_REPO = "mahmoud897/Magic-music-player"
GITHUB_LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases"


def parse_version(raw: str | None) -> tuple[int, ...]:
    """Parse version strings like 'v2.0.0', 'V1.01', '2.1.3-rc1' into comparable integer tuples."""
    if not raw:
        return (0,)
    clean = str(raw).strip()
    if clean.lower().startswith("v"):
        clean = clean[1:]
    # Strip pre-release / build metadata suffixes like -beta.1 or +abc
    base = re.split(r"[-+]", clean, maxsplit=1)[0]
    nums = [int(part) for part in re.findall(r"\d+", base)]
    return tuple(nums) if nums else (0,)


def is_newer_version(latest: str, current: str) -> bool:
    """Return True if `latest` represents a strictly newer version than `current`."""
    lv = parse_version(latest)
    cv = parse_version(current)
    max_len = max(len(lv), len(cv))
    lv_pad = lv + (0,) * (max_len - len(lv))
    cv_pad = cv + (0,) * (max_len - len(cv))
    return lv_pad > cv_pad


@dataclass(frozen=True, slots=True)
class UpdateInfo:
    current_version: str
    latest_version: str
    update_available: bool
    release_name: str
    release_notes: str
    release_url: str
    download_url: str
    published_at: str
    checked_at: float
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "current_version": self.current_version,
            "latest_version": self.latest_version,
            "update_available": self.update_available,
            "release_name": self.release_name,
            "release_notes": self.release_notes,
            "release_url": self.release_url,
            "download_url": self.download_url,
            "published_at": self.published_at,
            "checked_at": self.checked_at,
            "error": self.error,
        }


def parse_github_release_payload(payload: dict[str, Any], current_version: str) -> UpdateInfo:
    """Convert GitHub /releases/latest JSON into an UpdateInfo snapshot."""
    tag = str(payload.get("tag_name") or "").strip()
    latest_clean = tag.lstrip("vV").strip() or current_version
    release_name = str(payload.get("name") or tag or f"Voltra {latest_clean}").strip()
    release_notes = str(payload.get("body") or "").strip()
    release_url = str(payload.get("html_url") or GITHUB_RELEASES_PAGE).strip()
    published_at = str(payload.get("published_at") or "").strip()

    download_url = release_url
    assets = payload.get("assets") or []
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        aname = str(asset.get("name") or "").lower()
        dl = str(asset.get("browser_download_url") or "").strip()
        if dl and (aname.endswith(".zip") or aname.endswith(".exe") or aname.endswith(".msi")):
            download_url = dl
            break

    return UpdateInfo(
        current_version=current_version,
        latest_version=latest_clean,
        update_available=is_newer_version(latest_clean, current_version),
        release_name=release_name,
        release_notes=release_notes[:2000],
        release_url=release_url,
        download_url=download_url,
        published_at=published_at,
        checked_at=time.time(),
        error=None,
    )


class UpdateCheckerService:
    """Checks GitHub Releases API for newer Voltra versions with lightweight caching."""

    def __init__(
        self,
        *,
        current_version: str = __version__,
        api_url: str = GITHUB_LATEST_RELEASE_API,
        proxy_url: str = "",
        timeout_sec: float = 8.0,
        cache_ttl_sec: float = 1800.0,
    ) -> None:
        self.current_version = current_version
        self.api_url = api_url
        self.proxy_url = proxy_url
        self.timeout_sec = max(3.0, float(timeout_sec))
        self.cache_ttl_sec = max(60.0, float(cache_ttl_sec))
        self.last_result: UpdateInfo | None = None

    def check_sync(self, *, force: bool = False) -> UpdateInfo:
        now = time.time()
        if (
            not force
            and self.last_result is not None
            and self.last_result.error is None
            and (now - self.last_result.checked_at) < self.cache_ttl_sec
        ):
            return self.last_result

        req = urllib.request.Request(
            self.api_url,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"Voltra/{self.current_version} (+https://github.com/{GITHUB_REPO})",
            },
        )
        try:
            with open_url(req, timeout=self.timeout_sec, proxy_url=self.proxy_url) as resp:
                raw = resp.read(256 * 1024).decode("utf-8", errors="replace")
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError("Unexpected response from GitHub Releases API.")
            info = parse_github_release_payload(payload, self.current_version)
            self.last_result = info
            return info
        except Exception as exc:
            logger.debug("Update check failed: %s", exc)
            return UpdateInfo(
                current_version=self.current_version,
                latest_version=self.current_version,
                update_available=False,
                release_name="",
                release_notes="",
                release_url=GITHUB_RELEASES_PAGE,
                download_url=GITHUB_RELEASES_PAGE,
                published_at="",
                checked_at=now,
                error=str(exc),
            )

    async def check(self, *, force: bool = False) -> UpdateInfo:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, partial(self.check_sync, force=force))
