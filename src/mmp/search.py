from __future__ import annotations

import asyncio
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from .logging_config import get_logger
from .models import Track
from .net import open_url

logger = get_logger("search")

# Lazy-loaded so startup avoids importing yt-dlp's full extractor suite (~590 ms, ~25 MB).
# Tests can still patch `mmp.search.YoutubeDL` directly.
YoutubeDL: Any = None
_ydl_import_lock = threading.Lock()

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

_ARABIC_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_NOISE_TAGS_RE = re.compile(
    r"[\(\[](?:official(?:\s+(?:music\s+)?video|\s+audio|\s+lyric(?:s)?|\s+visualizer)?|"
    r"lyrics?|audio|video|hd|4k|hq|remastered|visualizer|explicit|full\s+album)[\)\]]",
    re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r"[^\w\s\u0600-\u06FF]+", re.UNICODE)

# YouTube InnerTube `params` for search filters
_YT_MUSIC_PARAMS = {
    "songs": "EgWKAQIIAWoKEAkQBRAKEAMQBA%3D%3D",
    "videos": "EgWKAQIQAWoKEAkQBRAKEAMQBA%3D%3D",
    "playlists": "EgWKAQIoAWoKEAkQBRAKEAMQBA%3D%3D",
}

_SC_CLIENT_ID_LOCK = threading.Lock()
_SC_CLIENT_ID_CACHE: str | None = None
_SC_CLIENT_ID_TS: float = 0.0


def _get_ydl_class():
    if YoutubeDL is not None:
        return YoutubeDL
    with _ydl_import_lock:
        from yt_dlp.YoutubeDL import YoutubeDL as _YoutubeDL

        return _YoutubeDL


def _create_ydl(options: dict[str, Any], url: str = "") -> Any:
    """Create a YoutubeDL instance, loading only YouTube/SoundCloud extractors when possible."""
    if YoutubeDL is not None:
        return YoutubeDL(options)
    ydl_cls = _get_ydl_class()
    if url.startswith("ytsearch"):
        from yt_dlp.extractor.youtube import YoutubeIE, YoutubeSearchIE

        ydl = ydl_cls(options, auto_init=False)
        ydl.add_info_extractor(YoutubeSearchIE())
        ydl.add_info_extractor(YoutubeIE())
        return ydl
    if url.startswith("scsearch"):
        from yt_dlp.extractor.soundcloud import SoundcloudIE, SoundcloudSearchIE

        ydl = ydl_cls(options, auto_init=False)
        ydl.add_info_extractor(SoundcloudSearchIE())
        ydl.add_info_extractor(SoundcloudIE())
        return ydl
    netloc = urlparse(url).netloc.lower() if url.startswith(("http://", "https://")) else ""
    if "youtube.com" in netloc or "youtu.be" in netloc:
        from yt_dlp.extractor.youtube import (
            YoutubeClipIE,
            YoutubeConsentRedirectIE,
            YoutubeIE,
            YoutubeMusicSearchURLIE,
            YoutubePlaylistIE,
            YoutubeSearchURLIE,
            YoutubeShortsAudioPivotIE,
            YoutubeTabIE,
            YoutubeTruncatedIDIE,
            YoutubeTruncatedURLIE,
            YoutubeYtBeIE,
        )

        ydl = ydl_cls(options, auto_init=False)
        for ie_cls in (
            YoutubeIE,
            YoutubeYtBeIE,
            YoutubePlaylistIE,
            YoutubeTabIE,
            YoutubeConsentRedirectIE,
            YoutubeClipIE,
            YoutubeMusicSearchURLIE,
            YoutubeSearchURLIE,
            YoutubeShortsAudioPivotIE,
            YoutubeTruncatedIDIE,
            YoutubeTruncatedURLIE,
        ):
            ydl.add_info_extractor(ie_cls())
        return ydl
    if "soundcloud.com" in netloc:
        from yt_dlp.extractor.soundcloud import (
            SoundcloudEmbedIE,
            SoundcloudIE,
            SoundcloudPlaylistIE,
            SoundcloudSetIE,
            SoundcloudTrackStationIE,
            SoundcloudUserIE,
            SoundcloudUserPermalinkIE,
        )

        ydl = ydl_cls(options, auto_init=False)
        for ie_cls in (
            SoundcloudIE,
            SoundcloudSetIE,
            SoundcloudPlaylistIE,
            SoundcloudUserIE,
            SoundcloudUserPermalinkIE,
            SoundcloudTrackStationIE,
            SoundcloudEmbedIE,
        ):
            ydl.add_info_extractor(ie_cls())
        return ydl
    return ydl_cls(options)


YDL_BASE_OPTIONS: dict[str, Any] = {
    "quiet": True,
    "no_warnings": True,
    "skip_download": True,
    "extract_flat": "in_playlist",
    "noplaylist": True,
    "socket_timeout": 12.0,
    "source_address": "0.0.0.0",
    "check_formats": None,
    "ignoreerrors": True,
    "cachedir": False,
    "youtube_include_dash_manifest": False,
    "youtube_include_hls_manifest": False,
    "writesubtitles": False,
    "writeautomaticsub": False,
    "allsubtitles": False,
    "writeinfojson": False,
}


def normalize_music_text(text: str) -> str:
    """Normalize English + Arabic text for deduplication and relevance matching."""
    if not text:
        return ""
    cleaned = _NOISE_TAGS_RE.sub(" ", text)
    cleaned = _ARABIC_DIACRITICS_RE.sub("", cleaned)
    cleaned = (
        cleaned.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ى", "ي")
        .replace("ة", "ه")
    )
    cleaned = _NON_ALNUM_RE.sub(" ", cleaned.casefold())
    return " ".join(cleaned.split())


def parse_duration_text(raw: str | None) -> int | None:
    if not raw or not isinstance(raw, str):
        return None
    parts = [p.strip() for p in raw.strip().split(":")]
    if not all(p.isdigit() for p in parts) or not (2 <= len(parts) <= 3):
        return None
    nums = [int(p) for p in parts]
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    return nums[0] * 3600 + nums[1] * 60 + nums[2]


def parse_view_count_text(raw: str | None) -> int | None:
    if not raw or not isinstance(raw, str):
        return None
    m = re.search(r"([\d,.]+)\s*([KMB])?", raw.upper())
    if not m:
        return None
    try:
        num = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    mult = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}.get(m.group(2) or "", 1)
    return int(num * mult)


def _open_url_with_proxy(
    req: urllib.request.Request,
    timeout: float = 8.0,
    proxy_url: str = "",
) -> bytes:
    with open_url(req, timeout=timeout, proxy_url=proxy_url) as resp:
        return resp.read()


@dataclass(frozen=True, slots=True)
class ProviderSearchStatus:
    provider: str
    state: str
    duration_seconds: float
    result_count: int = 0
    error: str | None = None


@dataclass(slots=True)
class SearchOptions:
    sources: tuple[str, ...] = ("YouTube Music", "YouTube", "SoundCloud")
    search_type: str = "all"  # all | songs | videos
    duration_filter: str = "any"  # any | short | medium | long
    sort_by: str = "relevance"  # relevance | duration_asc | duration_desc | views
    exclude_shorts: bool = True
    exclude_live: bool = False
    deduplicate: bool = True
    limit_per_source: int = 10
    page: int = 1
    proxy_url: str = ""
    timeout_sec: float = 10.0


def pick_thumbnail(entry: dict[str, Any]) -> str | None:
    """Choose a compact thumbnail URL from a yt-dlp flat entry."""
    for key in ("thumbnail", "artwork_url"):
        url = entry.get(key)
        if isinstance(url, str) and url.startswith("http"):
            return url
    candidates = []
    for item in entry.get("thumbnails") or []:
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            continue
        width = item.get("width") or 9999
        if isinstance(width, (int, float)) and 100 <= width <= 640:
            candidates.append((width, item["url"]))
    if candidates:
        return min(candidates)[1]
    fallbacks = [item["url"] for item in entry.get("thumbnails") or [] if isinstance(item, dict) and item.get("url")]
    return fallbacks[-1] if fallbacks else None


def is_direct_url(query: str) -> bool:
    """Detect whether a query is a direct media or streaming link (e.g. YouTube, SoundCloud)."""
    clean = query.strip()
    if (
        clean.startswith("www.")
        or clean.startswith("youtu.be/")
        or clean.startswith("youtube.com/")
        or clean.startswith("music.youtube.com/")
        or clean.startswith("soundcloud.com/")
    ):
        clean = "https://" + clean
    if not (clean.startswith("http://") or clean.startswith("https://")):
        return False
    try:
        parsed = urlparse(clean)
        return bool(parsed.scheme in ("http", "https") and parsed.netloc)
    except Exception:
        return False


def _discover_soundcloud_client_id(proxy_url: str = "", timeout: float = 6.0, force_refresh: bool = False) -> str | None:
    global _SC_CLIENT_ID_CACHE, _SC_CLIENT_ID_TS
    now = time.monotonic()
    with _SC_CLIENT_ID_LOCK:
        if not force_refresh and _SC_CLIENT_ID_CACHE and (now - _SC_CLIENT_ID_TS) < 3600.0:
            return _SC_CLIENT_ID_CACHE

    try:
        req = urllib.request.Request("https://soundcloud.com", headers={"User-Agent": USER_AGENT})
        html = _open_url_with_proxy(req, timeout=timeout, proxy_url=proxy_url).decode("utf-8", errors="replace")
        script_urls = re.findall(r'src="(https://a-v2\.sndcdn\.com/assets/[^"]+\.js)"', html)
        for js_url in reversed(script_urls[-6:]):
            js_req = urllib.request.Request(js_url, headers={"User-Agent": USER_AGENT})
            js_body = _open_url_with_proxy(js_req, timeout=timeout, proxy_url=proxy_url).decode("utf-8", errors="replace")
            m = re.search(r'client_id\s*:\s*"([A-Za-z0-9]{20,40})"', js_body)
            if m:
                cid = m.group(1)
                with _SC_CLIENT_ID_LOCK:
                    _SC_CLIENT_ID_CACHE = cid
                    _SC_CLIENT_ID_TS = time.monotonic()
                return cid
    except Exception as exc:
        logger.debug("SoundCloud client_id discovery failed: %s", exc)
    return None


def _runs_text(obj: Any) -> str:
    if isinstance(obj, dict):
        if "simpleText" in obj:
            return str(obj["simpleText"])
        if "runs" in obj and isinstance(obj["runs"], list):
            return "".join(str(r.get("text", "")) for r in obj["runs"] if isinstance(r, dict))
    return ""


def _walk_dicts(node: Any):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk_dicts(v)
    elif isinstance(node, list):
        for item in node:
            yield from _walk_dicts(item)


def parse_ytmusic_innertube_response(payload: dict[str, Any], limit: int = 10) -> list[Track]:
    tracks: list[Track] = []
    seen_ids: set[str] = set()
    for node in _walk_dicts(payload):
        renderer = node.get("musicResponsiveListItemRenderer")
        if not isinstance(renderer, dict):
            continue
        video_id: str | None = None
        playlist_id = renderer.get("playlistItemData", {}).get("videoId")
        if isinstance(playlist_id, str) and playlist_id:
            video_id = playlist_id
        if not video_id:
            nav = renderer.get("overlay", {}).get("musicItemThumbnailOverlayRenderer", {}).get("content", {}).get("musicPlayButtonRenderer", {}).get("playNavigationEndpoint", {})
            video_id = nav.get("watchEndpoint", {}).get("videoId")
        if not video_id or video_id in seen_ids:
            continue

        flex_cols = renderer.get("flexColumns") or []
        title = ""
        subtitle_parts: list[str] = []
        if flex_cols:
            col0 = flex_cols[0].get("musicResponsiveListItemFlexColumnRenderer", {})
            title = _runs_text(col0.get("text"))
        if len(flex_cols) > 1:
            col1 = flex_cols[1].get("musicResponsiveListItemFlexColumnRenderer", {})
            runs = col1.get("text", {}).get("runs") or []
            subtitle_parts = [str(r.get("text", "")).strip() for r in runs if isinstance(r, dict)]

        if not title:
            continue

        # Parse artist, album, duration from subtitle runs like ["Artist", " • ", "Album", " • ", "3:45"]
        tokens = [t for t in subtitle_parts if t and t != "•"]
        duration: int | None = None
        clean_tokens: list[str] = []
        for tok in tokens:
            parsed_dur = parse_duration_text(tok)
            if parsed_dur is not None and duration is None:
                duration = parsed_dur
            elif tok.lower() not in ("song", "video", "single", "ep"):
                clean_tokens.append(tok)

        artist = clean_tokens[0] if clean_tokens else "YouTube Music"
        album = clean_tokens[1] if len(clean_tokens) >= 2 else None

        thumbs = (
            renderer.get("thumbnail", {})
            .get("musicThumbnailRenderer", {})
            .get("thumbnail", {})
            .get("thumbnails")
            or []
        )
        thumb_url = thumbs[-1].get("url") if thumbs and isinstance(thumbs[-1], dict) else f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"

        seen_ids.add(video_id)
        tracks.append(
            Track(
                id=video_id,
                title=title,
                artist=artist,
                duration=duration,
                source="YouTube Music",
                webpage_url=f"https://music.youtube.com/watch?v={video_id}",
                thumbnail_url=thumb_url,
                album=album,
            )
        )
        if len(tracks) >= limit:
            break
    return tracks


def parse_youtube_innertube_response(payload: dict[str, Any], limit: int = 10) -> list[Track]:
    tracks: list[Track] = []
    seen_ids: set[str] = set()
    for node in _walk_dicts(payload):
        vr = node.get("videoRenderer")
        if not isinstance(vr, dict):
            continue
        video_id = vr.get("videoId")
        if not isinstance(video_id, str) or not video_id or video_id in seen_ids:
            continue
        title = _runs_text(vr.get("title")).strip()
        if not title:
            continue
        artist = _runs_text(vr.get("ownerText") or vr.get("longBylineText") or vr.get("shortBylineText")).strip() or "YouTube"
        duration = parse_duration_text(_runs_text(vr.get("lengthText")))
        # Skip livestreams with no duration if badges say LIVE
        badges = vr.get("badges") or []
        is_live = duration is None and any(
            "LIVE" in str(b.get("metadataBadgeRenderer", {}).get("label", "")).upper()
            for b in badges
            if isinstance(b, dict)
        )
        if is_live:
            duration = None
        views = parse_view_count_text(_runs_text(vr.get("viewCountText")))
        thumbs = vr.get("thumbnail", {}).get("thumbnails") or []
        thumb_url = thumbs[-1].get("url") if thumbs and isinstance(thumbs[-1], dict) else f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"

        seen_ids.add(video_id)
        tracks.append(
            Track(
                id=video_id,
                title=title,
                artist=artist,
                duration=duration,
                source="YouTube",
                webpage_url=f"https://www.youtube.com/watch?v={video_id}",
                thumbnail_url=thumb_url,
                views=views,
            )
        )
        if len(tracks) >= limit:
            break
    return tracks


def parse_soundcloud_v2_response(payload: dict[str, Any], limit: int = 10) -> list[Track]:
    collection = payload.get("collection") or []
    tracks: list[Track] = []
    for item in collection:
        if not isinstance(item, dict):
            continue
        permalink = item.get("permalink_url")
        if not isinstance(permalink, str) or not permalink.startswith("http"):
            continue
        duration_ms = item.get("duration") or 0
        full_duration_ms = item.get("full_duration") or duration_ms
        policy = str(item.get("policy") or "").upper()
        monetization = str(item.get("monetization_model") or "").upper()
        is_preview = (
            policy == "SNIP"
            or monetization == "SUB_HIGH_TIER"
            or (full_duration_ms > 45_000 and duration_ms <= 31_000 and duration_ms < full_duration_ms * 0.8)
        )
        duration = int(round(duration_ms / 1000.0)) if duration_ms else None
        user = item.get("user") or {}
        artist = str(user.get("username") or "SoundCloud")
        thumb = item.get("artwork_url") or user.get("avatar_url")
        if isinstance(thumb, str):
            thumb = thumb.replace("-large.", "-t500x500.")
        tracks.append(
            Track(
                id=str(item.get("id") or permalink),
                title=str(item.get("title") or "Unknown title"),
                artist=artist,
                duration=duration,
                source="SoundCloud",
                webpage_url=permalink,
                thumbnail_url=thumb if isinstance(thumb, str) else None,
                views=int(item["playback_count"]) if isinstance(item.get("playback_count"), (int, float)) else None,
                is_preview=is_preview,
            )
        )
        if len(tracks) >= limit:
            break
    return tracks


class SearchService:
    def __init__(self, limit_per_source: int = 10, cache_size: int = 48, cache_ttl: float = 900.0) -> None:
        self.limit_per_source = limit_per_source
        self.cache_size = max(1, cache_size)
        self.cache_ttl = max(0.0, cache_ttl)
        self._search_cache: OrderedDict[str, tuple[float, list[Track]]] = OrderedDict()
        self._cache_lock = threading.Lock()
        self.proxy_url: str = ""
        self.timeout_sec: float = 10.0

    @staticmethod
    def _cache_key(query: str, options: SearchOptions | None = None) -> str:
        base = " ".join(query.split()).casefold()
        if not options:
            return base
        src_key = ",".join(sorted(options.sources))
        return (
            f"{base}|s={src_key}|t={options.search_type}|d={options.duration_filter}|"
            f"o={options.sort_by}|sh={int(options.exclude_shorts)}|lv={int(options.exclude_live)}|"
            f"dd={int(options.deduplicate)}|l={options.limit_per_source}|p={options.page}"
        )

    def get_cached_search(self, query: str, options: SearchOptions | None = None) -> list[Track] | None:
        """Return a fresh result snapshot so repeated searches can paint immediately."""
        key = self._cache_key(query, options)
        if not key or self.cache_ttl <= 0:
            return None
        now = time.monotonic()
        with self._cache_lock:
            cached = self._search_cache.get(key)
            if cached is None:
                return None
            created_at, tracks = cached
            if now - created_at >= self.cache_ttl:
                self._search_cache.pop(key, None)
                return None
            self._search_cache.move_to_end(key)
            return list(tracks)

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._search_cache.clear()

    def _remember_search(self, query: str, tracks: list[Track], options: SearchOptions | None = None) -> None:
        key = self._cache_key(query, options)
        if not key or not tracks or self.cache_ttl <= 0:
            return
        with self._cache_lock:
            self._search_cache[key] = (time.monotonic(), list(tracks))
            self._search_cache.move_to_end(key)
            while len(self._search_cache) > self.cache_size:
                self._search_cache.popitem(last=False)

    async def search(
        self,
        query: str,
        *,
        refresh: bool = False,
        options: SearchOptions | None = None,
        on_partial: Callable[[list[Track]], None] | None = None,
        on_provider_status: Callable[[ProviderSearchStatus], None] | None = None,
    ) -> list[Track]:
        clean_query = query.strip()
        if not clean_query:
            return []
        if not refresh:
            cached = self.get_cached_search(clean_query, options)
            if cached is not None:
                return cached

        if (
            clean_query.startswith("www.")
            or clean_query.startswith("youtu.be/")
            or clean_query.startswith("youtube.com/")
            or clean_query.startswith("music.youtube.com/")
            or clean_query.startswith("soundcloud.com/")
        ):
            clean_query = "https://" + clean_query

        if is_direct_url(clean_query):
            started = time.monotonic()
            loop = asyncio.get_running_loop()
            try:
                tracks = await loop.run_in_executor(None, partial(self._extract_direct_url, clean_query))
            except Exception as exc:
                if on_provider_status is not None:
                    on_provider_status(
                        ProviderSearchStatus(
                            provider="Direct Link",
                            state="failed",
                            duration_seconds=time.monotonic() - started,
                            error=str(exc),
                        )
                    )
                return []
            source = tracks[0].source if tracks else "Direct Link"
            if on_provider_status is not None:
                on_provider_status(
                    ProviderSearchStatus(
                        provider=source,
                        state="done",
                        duration_seconds=time.monotonic() - started,
                        result_count=len(tracks),
                    )
                )
            if tracks and on_partial is not None:
                on_partial(tracks)
            self._remember_search(clean_query, tracks, options)
            return tracks

        opts = options or SearchOptions(
            limit_per_source=self.limit_per_source,
            proxy_url=self.proxy_url,
            timeout_sec=self.timeout_sec,
        )
        limit = max(1, opts.limit_per_source or self.limit_per_source)
        page = max(1, opts.page)
        fetch_limit = limit * page

        enabled_sources = set(opts.sources or ("YouTube Music", "YouTube", "SoundCloud"))
        source_tasks: list[tuple[int, str]] = []
        if "YouTube Music" in enabled_sources:
            source_tasks.append((0, "YouTube Music"))
        if "YouTube" in enabled_sources:
            source_tasks.append((1, "YouTube"))
        if "SoundCloud" in enabled_sources:
            source_tasks.append((2, "SoundCloud"))

        if not source_tasks:
            source_tasks = [(0, "YouTube Music")]

        completed: dict[int, list[Track]] = {}

        async def collect(index: int, source: str) -> None:
            started = time.monotonic()
            try:
                result = await self._search_provider(clean_query, source, fetch_limit, opts)
            except Exception as exc:
                status = ProviderSearchStatus(
                    provider=source,
                    state="failed",
                    duration_seconds=time.monotonic() - started,
                    error=str(exc),
                )
                if on_provider_status is not None:
                    try:
                        on_provider_status(status)
                    except Exception:
                        logger.debug("Ignoring provider-status callback failure", exc_info=True)
                return
            completed[index] = result
            if on_provider_status is not None:
                status = ProviderSearchStatus(
                    provider=source,
                    state="done",
                    duration_seconds=time.monotonic() - started,
                    result_count=len(result),
                )
                try:
                    on_provider_status(status)
                except Exception:
                    logger.debug("Ignoring provider-status callback failure", exc_info=True)
            if result and on_partial is not None:
                partial_tracks = self._merge_results(completed, clean_query, opts)
                try:
                    on_partial(partial_tracks)
                except Exception:
                    logger.debug("Ignoring search partial-result callback failure", exc_info=True)

        await asyncio.gather(*(collect(i, source) for i, source in source_tasks))
        tracks = self._merge_results(completed, clean_query, opts)
        self._remember_search(clean_query, tracks, options)
        return tracks

    async def _search_provider(self, query: str, source: str, limit: int, opts: SearchOptions) -> list[Track]:
        # If YoutubeDL is patched in unit tests, use the yt-dlp path so mocks work deterministically.
        if YoutubeDL is not None:
            if source == "YouTube Music":
                return await self._search_source(f"ytsearch{limit}:{query} audio", "YouTube Music")
            if source == "YouTube":
                return await self._search_source(f"ytsearch{limit}:{query}", "YouTube")
            return await self._search_source(f"scsearch{limit}:{query}", "SoundCloud")

        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            partial(self._search_provider_fast_or_fallback, query, source, limit, opts),
        )

    def _search_provider_fast_or_fallback(
        self, query: str, source: str, limit: int, opts: SearchOptions
    ) -> list[Track]:
        proxy = opts.proxy_url or self.proxy_url
        timeout = float(opts.timeout_sec or self.timeout_sec)
        try:
            if source == "YouTube Music":
                res = self._innertube_ytmusic_search(query, limit=limit, search_type=opts.search_type, proxy_url=proxy, timeout=timeout)
                if res:
                    return res
            elif source == "YouTube":
                res = self._innertube_youtube_search(query, limit=limit, proxy_url=proxy, timeout=timeout)
                if res:
                    return res
            elif source == "SoundCloud":
                res = self._soundcloud_v2_search(query, limit=min(50, limit), offset=0, proxy_url=proxy, timeout=timeout)
                if res:
                    return res
        except Exception as exc:
            logger.debug("Fast search for %s failed (%s); falling back to yt-dlp", source, exc)

        # Reliable yt-dlp fallback
        if source == "YouTube Music":
            return self._extract_search(f"ytsearch{limit}:{query} audio", "YouTube Music", proxy_url=proxy, timeout=timeout)
        if source == "YouTube":
            return self._extract_search(f"ytsearch{limit}:{query}", "YouTube", proxy_url=proxy, timeout=timeout)
        return self._extract_search(f"scsearch{limit}:{query}", "SoundCloud", proxy_url=proxy, timeout=timeout)

    def _innertube_ytmusic_search(
        self,
        query: str,
        limit: int = 10,
        search_type: str = "all",
        proxy_url: str = "",
        timeout: float = 8.0,
    ) -> list[Track]:
        body: dict[str, Any] = {
            "context": {
                "client": {
                    "clientName": "WEB_REMIX",
                    "clientVersion": "1.20260101.01.00",
                    "hl": "en",
                    "gl": "US",
                }
            },
            "query": query,
        }
        param = _YT_MUSIC_PARAMS.get(search_type)
        if param:
            body["params"] = urllib.parse.unquote(param)
        req = urllib.request.Request(
            "https://music.youtube.com/youtubei/v1/search?prettyPrint=false",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
                "Origin": "https://music.youtube.com",
                "Referer": "https://music.youtube.com/",
            },
        )
        raw = _open_url_with_proxy(req, timeout=timeout, proxy_url=proxy_url)
        data = json.loads(raw.decode("utf-8", errors="replace"))
        return parse_ytmusic_innertube_response(data, limit=limit)

    def _innertube_youtube_search(
        self,
        query: str,
        limit: int = 10,
        proxy_url: str = "",
        timeout: float = 8.0,
    ) -> list[Track]:
        body = {
            "context": {
                "client": {
                    "clientName": "WEB",
                    "clientVersion": "2.20260101.00.00",
                    "hl": "en",
                    "gl": "US",
                }
            },
            "query": query,
        }
        req = urllib.request.Request(
            "https://www.youtube.com/youtubei/v1/search?prettyPrint=false",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
                "Origin": "https://www.youtube.com",
                "Referer": "https://www.youtube.com/",
            },
        )
        raw = _open_url_with_proxy(req, timeout=timeout, proxy_url=proxy_url)
        data = json.loads(raw.decode("utf-8", errors="replace"))
        return parse_youtube_innertube_response(data, limit=limit)

    def _soundcloud_v2_search(
        self,
        query: str,
        limit: int = 10,
        offset: int = 0,
        proxy_url: str = "",
        timeout: float = 8.0,
    ) -> list[Track]:
        cid = _discover_soundcloud_client_id(proxy_url=proxy_url, timeout=timeout)
        if not cid:
            return []
        for attempt in range(2):
            qs = urllib.parse.urlencode(
                {
                    "q": query,
                    "client_id": cid,
                    "limit": max(1, min(50, limit)),
                    "offset": max(0, offset),
                }
            )
            url = f"https://api-v2.soundcloud.com/search/tracks?{qs}"
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                raw = _open_url_with_proxy(req, timeout=timeout, proxy_url=proxy_url)
                data = json.loads(raw.decode("utf-8", errors="replace"))
                return parse_soundcloud_v2_response(data, limit=limit)
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403) and attempt == 0:
                    cid = _discover_soundcloud_client_id(proxy_url=proxy_url, timeout=timeout, force_refresh=True)
                    if cid:
                        continue
                raise
        return []

    def _filter_and_score_tracks(
        self,
        tracks: list[Track],
        query: str,
        opts: SearchOptions,
    ) -> list[Track]:
        filtered: list[Track] = []
        for t in tracks:
            if t.is_preview:
                continue
            if opts.exclude_shorts and t.source == "YouTube" and t.duration is not None and t.duration < 62:
                # Keep if user explicitly searched for short/ringtone/clip
                if "short" not in query.lower() and "clip" not in query.lower():
                    continue
            if opts.exclude_live and t.duration is None and t.source == "YouTube":
                continue
            if opts.duration_filter == "short" and (t.duration is None or t.duration >= 240):
                continue
            if opts.duration_filter == "medium" and (t.duration is None or not (240 <= t.duration <= 600)):
                continue
            if opts.duration_filter == "long" and (t.duration is None or t.duration <= 600):
                continue
            filtered.append(t)

        # Deduplicate near-identical title+artist across sources if requested
        if opts.deduplicate:
            deduped: list[Track] = []
            seen_keys: dict[str, int] = {}
            source_rank = {"YouTube Music": 3, "SoundCloud": 2, "YouTube": 1}
            for t in filtered:
                norm_title = normalize_music_text(t.title)
                if not norm_title:
                    deduped.append(t)
                    continue
                dur_bucket = round((t.duration or 0) / 5)
                key = f"{norm_title}|{dur_bucket}"
                if key in seen_keys:
                    idx = seen_keys[key]
                    if source_rank.get(t.source, 0) > source_rank.get(deduped[idx].source, 0):
                        deduped[idx] = t
                    continue
                seen_keys[key] = len(deduped)
                deduped.append(t)
            filtered = deduped

        # Sorting
        if opts.sort_by == "duration_asc":
            filtered.sort(key=lambda t: t.duration if t.duration is not None else 10**9)
        elif opts.sort_by == "duration_desc":
            filtered.sort(key=lambda t: -(t.duration if t.duration is not None else -1))
        elif opts.sort_by == "views":
            filtered.sort(key=lambda t: -(t.views if t.views is not None else -1))
        else:
            # Relevance scoring preserving provider order ties
            q_tokens = set(normalize_music_text(query).split())
            if q_tokens:
                def rel_key(item: tuple[int, Track]) -> tuple[float, int]:
                    idx, tr = item
                    hay = normalize_music_text(f"{tr.title} {tr.artist}")
                    hay_tokens = set(hay.split())
                    overlap = len(q_tokens & hay_tokens) / max(1, len(q_tokens))
                    bonus = 0.15 if tr.source == "YouTube Music" else 0.0
                    return (-(overlap + bonus), idx)
                filtered = [tr for _, tr in sorted(enumerate(filtered), key=rel_key)]

        return filtered[: opts.limit_per_source * 3 * max(1, opts.page)]

    def _merge_results(
        self,
        completed: dict[int, list[Track]],
        query: str = "",
        opts: SearchOptions | None = None,
    ) -> list[Track]:
        tracks: list[Track] = []
        seen_urls: set[str] = set()
        for index in sorted(completed):
            result = completed[index]
            for track in result:
                if track.webpage_url in seen_urls:
                    continue
                tracks.append(track)
                seen_urls.add(track.webpage_url)
        if opts is None:
            return tracks[: self.limit_per_source * 3]
        return self._filter_and_score_tracks(tracks, query, opts)

    async def get_related_tracks(self, track: Track, limit: int = 8) -> list[Track]:
        """Fetch similar / radio tracks based on the provided track."""
        if not track:
            return []
        query_term = f"{track.artist} audio" if track.artist else f"{track.title} radio"
        tracks = await self._search_source(f"ytsearch{limit}:{query_term}", "Radio")
        return [t for t in tracks if t.id != track.id and t.webpage_url != track.webpage_url]

    async def _search_source(self, url: str, source: str) -> list[Track]:
        if YoutubeDL is None and source == "Radio" and url.startswith("ytsearch"):
            loop = asyncio.get_running_loop()
            _, _, q = url.partition(":")
            limit_m = re.match(r"ytsearch(\d+):", url)
            limit = int(limit_m.group(1)) if limit_m else 8
            try:
                tracks = await loop.run_in_executor(
                    None,
                    partial(
                        self._innertube_ytmusic_search,
                        q,
                        limit=limit,
                        proxy_url=self.proxy_url,
                        timeout=self.timeout_sec,
                    ),
                )
                if tracks:
                    return [
                        Track(
                            id=t.id,
                            title=t.title,
                            artist=t.artist,
                            duration=t.duration,
                            source="Radio",
                            webpage_url=t.webpage_url,
                            thumbnail_url=t.thumbnail_url,
                            album=t.album,
                        )
                        for t in tracks
                    ]
            except Exception as exc:
                logger.debug("Fast radio search failed (%s); falling back to yt-dlp", exc)
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, partial(self._extract_search, url, source))

    def _extract_search(
        self,
        url: str,
        source: str,
        proxy_url: str = "",
        timeout: float = 12.0,
    ) -> list[Track]:
        opts = dict(YDL_BASE_OPTIONS)
        opts["socket_timeout"] = timeout
        if proxy_url:
            opts["proxy"] = proxy_url
        with _create_ydl(opts, url) as ydl:
            data = ydl.extract_info(url, download=False)

        if not isinstance(data, dict):
            return []
        entries = [entry for entry in (data.get("entries") or []) if isinstance(entry, dict)]
        tracks: list[Track] = []
        for entry in entries:
            webpage_url = entry.get("webpage_url") or entry.get("url") or ""
            if webpage_url and not webpage_url.startswith("http") and source.startswith("YouTube"):
                webpage_url = f"https://www.youtube.com/watch?v={webpage_url}"
            if not webpage_url:
                continue
            title = entry.get("title") or "Unknown title"
            artist = entry.get("uploader") or entry.get("channel") or entry.get("artist") or "Unknown"
            tracks.append(
                Track(
                    id=str(entry.get("id") or webpage_url),
                    title=title,
                    artist=artist,
                    duration=entry.get("duration"),
                    source=source,
                    webpage_url=webpage_url,
                    thumbnail_url=pick_thumbnail(entry),
                    views=entry.get("view_count"),
                )
            )
        return tracks

    def _extract_direct_url(self, url: str) -> list[Track]:
        opts = dict(YDL_BASE_OPTIONS)
        if self.proxy_url:
            opts["proxy"] = self.proxy_url
        opts["socket_timeout"] = self.timeout_sec
        with _create_ydl(opts, url) as ydl:
            data = ydl.extract_info(url, download=False)
        if not data:
            return []

        entries = data.get("entries")
        raw_items = list(entries) if entries is not None else [data]

        parsed = urlparse(url)
        netloc = parsed.netloc.lower()
        if "soundcloud.com" in netloc:
            default_source = "SoundCloud"
        elif "music.youtube.com" in netloc:
            default_source = "YouTube Music"
        elif "youtube.com" in netloc or "youtu.be" in netloc:
            default_source = "YouTube"
        else:
            default_source = data.get("extractor_key") or "Web"

        tracks: list[Track] = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            webpage_url = entry.get("webpage_url") or entry.get("url") or url
            if webpage_url and not webpage_url.startswith("http") and "youtube" in default_source.lower():
                webpage_url = f"https://www.youtube.com/watch?v={webpage_url}"
            title = entry.get("title") or "Direct Stream"
            artist = entry.get("uploader") or entry.get("channel") or entry.get("artist") or "Direct"
            tracks.append(
                Track(
                    id=str(entry.get("id") or webpage_url),
                    title=title,
                    artist=artist,
                    duration=entry.get("duration"),
                    source=default_source,
                    webpage_url=webpage_url,
                    thumbnail_url=pick_thumbnail(entry),
                    views=entry.get("view_count"),
                )
            )
        return tracks


@dataclass(frozen=True, slots=True)
class AudioStream:
    """A direct audio stream URL plus the HTTP headers required to fetch it."""

    url: str
    headers: dict[str, str] = field(default_factory=dict)
    extracted_at: float = field(default_factory=time.time)
    expires_at: float | None = None
    duration: float | None = None
    chunk_size: int | None = None
    filesize: int | None = None
    ext: str | None = None

    def is_expired(self, buffer_seconds: float = 60.0) -> bool:
        now = time.time()
        if self.expires_at is not None:
            return (now + buffer_seconds) >= self.expires_at
        return (now - self.extracted_at) > (5 * 3600 - buffer_seconds)


_QUALITY_FORMATS = {
    "best": "bestaudio[ext=m4a]/bestaudio[acodec^=opus]/bestaudio/best",
    "high": "bestaudio[abr<=192]/bestaudio[ext=m4a]/bestaudio/best",
    "medium": "bestaudio[abr<=128]/bestaudio/best",
    "saver": "worstaudio[abr>=48]/bestaudio[abr<=96]/bestaudio/best",
}


class StreamExtractor:
    def __init__(self, max_cache_size: int = 128) -> None:
        self._stream_cache: OrderedDict[tuple[str, str], AudioStream] = OrderedDict()
        self._max_cache_size = max(16, int(max_cache_size))
        self._cache_lock = threading.RLock()
        self.stream_quality: str = "best"
        self.proxy_url: str = ""
        self.cookies_from_browser: str = "none"
        self.socket_timeout: float = 15.0

    def _cache_key(self, webpage_url: str) -> tuple[str, str]:
        return (webpage_url, self.stream_quality)

    def get_cached_stream(self, webpage_url: str) -> AudioStream | None:
        """Return non-expired cached stream for current stream_quality if available."""
        key = self._cache_key(webpage_url)
        with self._cache_lock:
            if key in self._stream_cache:
                stream = self._stream_cache[key]
                if not stream.is_expired():
                    self._stream_cache.move_to_end(key)
                    return stream
                self._stream_cache.pop(key, None)
            return None

    def cache_stream(self, webpage_url: str, stream: AudioStream) -> None:
        key = self._cache_key(webpage_url)
        with self._cache_lock:
            self._stream_cache[key] = stream
            self._stream_cache.move_to_end(key)
            while len(self._stream_cache) > self._max_cache_size:
                self._stream_cache.popitem(last=False)

    def invalidate_stream(self, webpage_url: str) -> None:
        with self._cache_lock:
            stale = [k for k in self._stream_cache if k[0] == webpage_url]
            for k in stale:
                self._stream_cache.pop(k, None)

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._stream_cache.clear()

    async def get_audio_stream(self, webpage_url: str) -> AudioStream:
        # Fast path 1: local downloaded files bypass scraping completely (0ms)
        if webpage_url.startswith("local:"):
            local_path = webpage_url[6:]
            return AudioStream(url=local_path, headers={})
        if not webpage_url.startswith("http://") and not webpage_url.startswith("https://"):
            candidate = Path(webpage_url)
            if candidate.is_file():
                return AudioStream(url=str(candidate), headers={})

        # Fast path 2: in-memory cache hit
        cached = self.get_cached_stream(webpage_url)
        if cached is not None:
            logger.debug("In-memory stream cache hit for %s", webpage_url)
            return cached

        loop = asyncio.get_running_loop()
        stream = await loop.run_in_executor(None, partial(self._extract_audio_stream, webpage_url))
        self.cache_stream(webpage_url, stream)
        return stream

    async def get_audio_stream_url(self, webpage_url: str) -> str:
        stream = await self.get_audio_stream(webpage_url)
        return stream.url

    def _extract_audio_stream(self, webpage_url: str) -> AudioStream:
        fmt = _QUALITY_FORMATS.get(self.stream_quality, _QUALITY_FORMATS["best"])
        options: dict[str, Any] = {
            **YDL_BASE_OPTIONS,
            "extract_flat": False,
            "ignoreerrors": False,
            "socket_timeout": self.socket_timeout,
            "format": fmt,
            "playlist_items": "1",
        }
        if self.proxy_url:
            options["proxy"] = self.proxy_url
        if self.cookies_from_browser and self.cookies_from_browser != "none":
            options["cookiesfrombrowser"] = (self.cookies_from_browser,)

        with _create_ydl(options, webpage_url) as ydl:
            info = ydl.extract_info(webpage_url, download=False)
        if isinstance(info, dict) and "url" not in info and info.get("entries"):
            entries = [entry for entry in info["entries"] if isinstance(entry, dict)]
            info = entries[0] if entries else None
        if not isinstance(info, dict):
            raise RuntimeError("Track is unavailable or audio stream could not be extracted.")
        stream_url = info.get("url")
        if not stream_url:
            raise RuntimeError("Could not extract a playable audio stream URL.")
        headers = {str(k): str(v) for k, v in (info.get("http_headers") or {}).items()}

        expires_at: float | None = None
        try:
            parsed = urlparse(stream_url)
            qs = parse_qs(parsed.query)
            if "expire" in qs:
                expires_at = float(qs["expire"][0])
        except Exception as exc:
            logger.debug("Could not parse expire timestamp from stream url: %s", exc)

        info_dur = info.get("duration")
        dur_val = float(info_dur) if info_dur is not None else None
        dl_opts = info.get("downloader_options") or {}
        raw_chunk = dl_opts.get("http_chunk_size") if isinstance(dl_opts, dict) else None
        chunk_val = int(raw_chunk) if raw_chunk else None
        raw_size = info.get("filesize") or info.get("filesize_approx")
        size_val = int(raw_size) if raw_size else None
        ext_val = str(info["ext"]) if info.get("ext") else None
        return AudioStream(
            url=stream_url,
            headers=headers,
            expires_at=expires_at,
            duration=dur_val,
            chunk_size=chunk_val,
            filesize=size_val,
            ext=ext_val,
        )
