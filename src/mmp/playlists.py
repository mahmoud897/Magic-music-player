from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
from functools import partial
from typing import Any

from .logging_config import get_logger
from .models import Track
from .net import open_url
from .search import (
    USER_AGENT,
    YDL_BASE_OPTIONS,
    SearchOptions,
    SearchService,
    _create_ydl,
    _open_url_with_proxy,
    normalize_music_text,
    pick_thumbnail,
)

logger = get_logger("playlists")

_SPOTIFY_URL_RE = re.compile(
    r"https?://(?:open\.)?spotify\.com/(?:intl-[a-z-]+/)?(playlist|album|track)/([A-Za-z0-9]+)",
    re.IGNORECASE,
)
_SPOTIFY_SHORT_RE = re.compile(r"https?://spotify\.link/[A-Za-z0-9]+", re.IGNORECASE)
_DEEZER_URL_RE = re.compile(
    r"https?://(?:www\.)?deezer\.com/(?:[a-z-]+/)?(playlist|album|track)/(\d+)",
    re.IGNORECASE,
)
_APPLE_URL_RE = re.compile(
    r"https?://music\.apple\.com/(?:[a-z-]+/)?(playlist|album)/[^/]+/([A-Za-z0-9.\-]+)",
    re.IGNORECASE,
)
_NEXT_DATA_RE = re.compile(
    r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)
_LD_JSON_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)
_LIVE_REMIX_RE = re.compile(r"\b(?:live|karaoke|instrumental|cover|nightcore|slowed|reverb|8d)\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class ImportedPlaylist:
    name: str
    description: str
    cover_url: str | None
    source_platform: str
    source_url: str
    tracks: list[Track]
    truncated: bool = False


def detect_platform_url(url: str) -> tuple[str, str, str] | None:
    """Return (platform, kind, id_or_url) for supported playlist/album/track links."""
    clean = (url or "").strip()
    if not clean:
        return None
    if m := _SPOTIFY_URL_RE.search(clean):
        return ("spotify", m.group(1).lower(), m.group(2))
    if _SPOTIFY_SHORT_RE.search(clean):
        return ("spotify_short", "link", clean)
    if m := _DEEZER_URL_RE.search(clean):
        return ("deezer", m.group(1).lower(), m.group(2))
    if m := _APPLE_URL_RE.search(clean):
        return ("apple_music", m.group(1).lower(), clean)
    parsed = urllib.parse.urlparse(clean)
    netloc = parsed.netloc.lower()
    qs = urllib.parse.parse_qs(parsed.query)
    list_id = (qs.get("list") or [""])[0]
    has_video = bool(qs.get("v"))
    # Ignore infinite auto-generated YouTube Radio Mixes (list=RD...) when attached to a single video watch URL.
    is_auto_mix = has_video and list_id.upper().startswith("RD")
    if "music.youtube.com" in netloc and (("/playlist" in parsed.path) or (list_id and not is_auto_mix)):
        return ("ytmusic", "playlist", clean)
    if ("youtube.com" in netloc or "youtu.be" in netloc) and (("/playlist" in parsed.path) or (list_id and not is_auto_mix)):
        return ("youtube", "playlist", clean)
    if "soundcloud.com" in netloc and ("/sets/" in parsed.path or "/playlists/" in parsed.path):
        return ("soundcloud", "playlist", clean)
    return None


def parse_spotify_embed_html(html: str, kind: str, item_id: str, source_url: str) -> ImportedPlaylist:
    match = _NEXT_DATA_RE.search(html)
    if not match:
        raise RuntimeError("Could not locate Spotify playlist metadata in page.")
    payload = json.loads(match.group(1))
    entity = (
        payload.get("props", {})
        .get("pageProps", {})
        .get("state", {})
        .get("data", {})
        .get("entity", {})
    )
    if not isinstance(entity, dict) or not entity:
        raise RuntimeError("Spotify embed returned empty entity data (playlist may be private).")

    title = str(entity.get("name") or entity.get("title") or "Spotify Playlist")
    subtitle = str(entity.get("subtitle") or "")
    cover_images = (entity.get("visualIdentity", {}).get("image") or [])
    cover_url = cover_images[0].get("url") if cover_images and isinstance(cover_images[0], dict) else None
    if not cover_url:
        cover_url = entity.get("coverArt", {}).get("sources", [{}])[0].get("url")

    raw_tracks = entity.get("trackList") or []
    if kind == "track" and not raw_tracks:
        raw_tracks = [entity]

    tracks: list[Track] = []
    for idx, item in enumerate(raw_tracks):
        if not isinstance(item, dict):
            continue
        t_title = str(item.get("title") or "").strip()
        if not t_title:
            continue
        t_artist = str(item.get("subtitle") or subtitle or "Unknown").strip()
        # Spotify embeds separate multiple artists with non-breaking spaces / commas
        t_artist = t_artist.replace("\xa0", " ").strip()
        dur_ms = item.get("duration") or 0
        dur_sec = int(round(float(dur_ms) / 1000.0)) if dur_ms else None
        uri = str(item.get("uri") or f"spotify:track:{item_id}_{idx}")
        track_key = uri if uri.startswith("spotify:") else f"spotify:track:{item_id}_{idx}"
        tracks.append(
            Track(
                id=track_key,
                title=t_title,
                artist=t_artist,
                duration=dur_sec,
                source="Spotify",
                webpage_url=track_key,
                thumbnail_url=cover_url,
                external_id=track_key,
            )
        )
    if not tracks:
        raise RuntimeError("No tracks found in Spotify playlist (it may be private or empty).")
    return ImportedPlaylist(
        name=title,
        description=subtitle,
        cover_url=cover_url,
        source_platform="spotify",
        source_url=source_url,
        tracks=tracks,
        truncated=(kind == "playlist" and len(tracks) >= 100),
    )


def parse_deezer_payload(payload: dict[str, Any], kind: str, source_url: str) -> ImportedPlaylist:
    title = str(payload.get("title") or "Deezer Playlist")
    description = str(payload.get("description") or "")
    cover = payload.get("picture_big") or payload.get("picture_medium") or payload.get("cover_big")
    if kind == "track":
        items = [payload]
    else:
        items = (payload.get("tracks") or {}).get("data") or payload.get("data") or []

    tracks: list[Track] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        tid = str(item.get("id") or "")
        t_title = str(item.get("title") or item.get("title_short") or "").strip()
        if not t_title:
            continue
        artist_obj = item.get("artist") or {}
        t_artist = str(artist_obj.get("name") or "Unknown")
        dur = int(item["duration"]) if item.get("duration") else None
        album_obj = item.get("album") or {}
        thumb = album_obj.get("cover_big") or album_obj.get("cover_medium") or cover
        key = f"deezer:track:{tid or t_title}"
        tracks.append(
            Track(
                id=key,
                title=t_title,
                artist=t_artist,
                duration=dur,
                source="Deezer",
                webpage_url=key,
                thumbnail_url=thumb,
                album=album_obj.get("title"),
                external_id=key,
            )
        )
    return ImportedPlaylist(
        name=title,
        description=description,
        cover_url=cover,
        source_platform="deezer",
        source_url=source_url,
        tracks=tracks,
    )


def parse_apple_music_html(html: str, source_url: str) -> ImportedPlaylist:
    # Try JSON-LD first
    for m in _LD_JSON_RE.finditer(html):
        try:
            data = json.loads(m.group(1))
        except Exception:
            continue
        if isinstance(data, dict) and data.get("@type") in ("MusicPlaylist", "MusicAlbum"):
            name = str(data.get("name") or "Apple Music Playlist")
            desc = str(data.get("description") or "")
            tracks_raw = data.get("track") or []
            tracks: list[Track] = []
            for idx, tr in enumerate(tracks_raw):
                if not isinstance(tr, dict):
                    continue
                t_title = str(tr.get("name") or "").strip()
                if not t_title:
                    continue
                by_artist = tr.get("byArtist") or {}
                if isinstance(by_artist, list) and by_artist:
                    by_artist = by_artist[0]
                t_artist = str(by_artist.get("name") if isinstance(by_artist, dict) else "Unknown")
                dur_iso = str(tr.get("duration") or "")
                dur_sec: int | None = None
                if dm := re.match(r"PT(?:(\d+)M)?(?:(\d+)S)?", dur_iso):
                    mins = int(dm.group(1) or 0)
                    secs = int(dm.group(2) or 0)
                    dur_sec = mins * 60 + secs if (mins or secs) else None
                digest = hashlib.sha1(f"{source_url}|{idx}|{t_title}".encode("utf-8")).hexdigest()[:20]
                key = f"apple:track:{digest}"
                tracks.append(
                    Track(
                        id=key,
                        title=t_title,
                        artist=t_artist,
                        duration=dur_sec,
                        source="Apple Music",
                        webpage_url=key,
                        external_id=key,
                    )
                )
            if tracks:
                return ImportedPlaylist(
                    name=name,
                    description=desc,
                    cover_url=None,
                    source_platform="apple_music",
                    source_url=source_url,
                    tracks=tracks,
                )
    raise RuntimeError("Could not extract tracks from Apple Music URL.")


def parse_m3u_content(text: str, name: str = "Imported M3U") -> ImportedPlaylist:
    tracks: list[Track] = []
    pending_title: str | None = None
    pending_dur: int | None = None
    for idx, raw_line in enumerate(text.splitlines()):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            meta = line[8:]
            if "," in meta:
                dur_part, title_part = meta.split(",", 1)
                try:
                    d = int(float(dur_part.strip()))
                    pending_dur = d if d > 0 else None
                except ValueError:
                    pending_dur = None
                pending_title = title_part.strip()
            continue
        if line.startswith("#"):
            continue
        title = pending_title or line
        artist = "Unknown"
        if " - " in title:
            a, t = title.split(" - ", 1)
            artist, title = a.strip(), t.strip()
        is_http = line.startswith(("http://", "https://"))
        is_external = line.startswith(("spotify:", "deezer:", "apple:"))
        is_local_uri = line.startswith("local:")
        if is_external:
            if line.startswith("spotify:"):
                src = "Spotify"
            elif line.startswith("deezer:"):
                src = "Deezer"
            else:
                src = "Apple Music"
            tid = line
            wurl = line
            ext_id: str | None = line
        elif is_http:
            src = "M3U"
            tid = line
            wurl = line
            ext_id = None
        elif is_local_uri:
            src = "Local"
            tid = line
            wurl = line
            ext_id = None
        else:
            src = "Local"
            tid = f"local:{line}"
            wurl = f"local:{line}"
            ext_id = None
        tracks.append(
            Track(
                id=tid,
                title=title,
                artist=artist,
                duration=pending_dur,
                source=src,
                webpage_url=wurl,
                external_id=ext_id,
            )
        )
        pending_title = None
        pending_dur = None
    return ImportedPlaylist(
        name=name,
        description="",
        cover_url=None,
        source_platform="m3u",
        source_url="",
        tracks=tracks,
    )


def export_playlist_m3u8(name: str, tracks: list[Track]) -> str:
    lines = ["#EXTM3U", f"#PLAYLIST:{name}"]
    for t in tracks:
        dur = int(t.duration) if t.duration is not None else -1
        lines.append(f"#EXTINF:{dur},{t.artist} - {t.title}")
        lines.append(t.webpage_url)
    return "\n".join(lines) + "\n"


def export_playlist_json(name: str, description: str, tracks: list[Track]) -> str:
    return json.dumps(
        {
            "name": name,
            "description": description,
            "tracks": [t.to_dict() for t in tracks],
        },
        indent=2,
        ensure_ascii=False,
    )


class PlaylistImporterService:
    """Zero-auth + optional API playlist importer for Spotify, YT, SC, Deezer, Apple Music, M3U/JSON."""

    def __init__(self, proxy_url: str = "", timeout_sec: float = 12.0) -> None:
        self.proxy_url = proxy_url
        self.timeout_sec = timeout_sec
        self.spotify_client_id: str = ""
        self.spotify_client_secret: str = ""

    async def import_url(self, url: str) -> ImportedPlaylist:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, partial(self._import_url_sync, url))

    def _resolve_short_url(self, url: str) -> str:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with open_url(req, timeout=self.timeout_sec, proxy_url=self.proxy_url) as resp:
            return resp.geturl()

    def _import_url_sync(self, url: str) -> ImportedPlaylist:
        clean = url.strip()
        detected = detect_platform_url(clean)
        if not detected:
            raise ValueError("Unsupported playlist URL. Paste a Spotify, YouTube, YT Music, SoundCloud, Deezer, or Apple Music link.")
        platform, kind, target = detected
        if platform == "spotify_short":
            clean = self._resolve_short_url(clean)
            detected = detect_platform_url(clean)
            if not detected or detected[0] != "spotify":
                raise RuntimeError("Could not expand Spotify short link.")
            platform, kind, target = detected

        if platform == "spotify":
            if self.spotify_client_id and self.spotify_client_secret and kind in ("playlist", "album"):
                try:
                    return self._import_spotify_api(kind, target, clean)
                except Exception as exc:
                    logger.warning("Spotify API import failed (%s), falling back to embed parser", exc)
            embed_url = f"https://open.spotify.com/embed/{kind}/{target}"
            req = urllib.request.Request(embed_url, headers={"User-Agent": USER_AGENT})
            html = _open_url_with_proxy(req, timeout=self.timeout_sec, proxy_url=self.proxy_url).decode("utf-8", errors="replace")
            return parse_spotify_embed_html(html, kind, target, clean)

        if platform == "deezer":
            return self._import_deezer(kind, target, clean)

        if platform == "apple_music":
            req = urllib.request.Request(clean, headers={"User-Agent": USER_AGENT})
            html = _open_url_with_proxy(req, timeout=self.timeout_sec, proxy_url=self.proxy_url).decode("utf-8", errors="replace")
            return parse_apple_music_html(html, clean)

        if platform in ("youtube", "ytmusic", "soundcloud"):
            return self._import_ytdlp_playlist(platform, clean)

        raise ValueError(f"Unsupported platform: {platform}")

    def _import_spotify_api(self, kind: str, item_id: str, source_url: str) -> ImportedPlaylist:
        creds = base64.b64encode(f"{self.spotify_client_id}:{self.spotify_client_secret}".encode()).decode()
        token_req = urllib.request.Request(
            "https://accounts.spotify.com/api/token",
            data=b"grant_type=client_credentials",
            headers={
                "Authorization": f"Basic {creds}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        token_data = json.loads(
            _open_url_with_proxy(token_req, timeout=self.timeout_sec, proxy_url=self.proxy_url).decode()
        )
        token = token_data["access_token"]
        headers = {"Authorization": f"Bearer {token}", "User-Agent": USER_AGENT}

        api_url = f"https://api.spotify.com/v1/{kind}s/{item_id}"
        meta = json.loads(
            _open_url_with_proxy(urllib.request.Request(api_url, headers=headers), timeout=self.timeout_sec, proxy_url=self.proxy_url).decode()
        )
        name = str(meta.get("name") or "Spotify Playlist")
        desc = str(meta.get("description") or "")
        images = meta.get("images") or []
        cover = images[0].get("url") if images else None

        tracks: list[Track] = []
        next_url: str | None = (
            f"https://api.spotify.com/v1/playlists/{item_id}/tracks?limit=100"
            if kind == "playlist"
            else f"https://api.spotify.com/v1/albums/{item_id}/tracks?limit=50"
        )
        while next_url:
            page = json.loads(
                _open_url_with_proxy(urllib.request.Request(next_url, headers=headers), timeout=self.timeout_sec, proxy_url=self.proxy_url).decode()
            )
            for item in page.get("items") or []:
                tr = item.get("track") if kind == "playlist" else item
                if not isinstance(tr, dict):
                    continue
                t_title = str(tr.get("name") or "").strip()
                if not t_title:
                    continue
                artists = ", ".join(str(a.get("name", "")) for a in (tr.get("artists") or []) if isinstance(a, dict)) or "Unknown"
                dur_ms = tr.get("duration_ms") or 0
                dur = int(round(dur_ms / 1000.0)) if dur_ms else None
                tid = tr.get("id") or t_title
                uri = f"spotify:track:{tid}"
                album_imgs = (tr.get("album") or {}).get("images") or []
                thumb = album_imgs[0].get("url") if album_imgs else cover
                tracks.append(
                    Track(
                        id=uri,
                        title=t_title,
                        artist=artists,
                        duration=dur,
                        source="Spotify",
                        webpage_url=uri,
                        thumbnail_url=thumb,
                        album=(tr.get("album") or {}).get("name"),
                        external_id=uri,
                    )
                )
            next_url = page.get("next")
        return ImportedPlaylist(
            name=name,
            description=desc,
            cover_url=cover,
            source_platform="spotify",
            source_url=source_url,
            tracks=tracks,
        )

    def _import_deezer(self, kind: str, item_id: str, source_url: str) -> ImportedPlaylist:
        api_url = f"https://api.deezer.com/{kind}/{item_id}"
        req = urllib.request.Request(api_url, headers={"User-Agent": USER_AGENT})
        data = json.loads(_open_url_with_proxy(req, timeout=self.timeout_sec, proxy_url=self.proxy_url).decode("utf-8", errors="replace"))
        if "error" in data:
            raise RuntimeError(data["error"].get("message", "Deezer error"))
        pl = parse_deezer_payload(data, kind, source_url)
        # Follow pagination for playlists > 25 tracks
        next_url = (data.get("tracks") or {}).get("next")
        all_tracks = list(pl.tracks)
        while next_url and len(all_tracks) < 500:
            n_req = urllib.request.Request(next_url, headers={"User-Agent": USER_AGENT})
            n_data = json.loads(_open_url_with_proxy(n_req, timeout=self.timeout_sec, proxy_url=self.proxy_url).decode("utf-8", errors="replace"))
            more = parse_deezer_payload({"tracks": n_data, "title": pl.name}, "playlist", source_url)
            if not more.tracks:
                break
            all_tracks.extend(more.tracks)
            next_url = n_data.get("next")
        return ImportedPlaylist(
            name=pl.name,
            description=pl.description,
            cover_url=pl.cover_url,
            source_platform=pl.source_platform,
            source_url=pl.source_url,
            tracks=all_tracks,
            truncated=bool(next_url and len(all_tracks) >= 500),
        )

    def _import_ytdlp_playlist(self, platform: str, url: str) -> ImportedPlaylist:
        opts = {
            **YDL_BASE_OPTIONS,
            "extract_flat": "in_playlist",
            "noplaylist": False,
            "socket_timeout": self.timeout_sec,
        }
        if self.proxy_url:
            opts["proxy"] = self.proxy_url
        with _create_ydl(opts, url) as ydl:
            data = ydl.extract_info(url, download=False)
        if not isinstance(data, dict):
            raise RuntimeError("Could not extract playlist.")
        title = str(data.get("title") or "Imported Playlist")
        desc = str(data.get("description") or "")
        cover = pick_thumbnail(data)
        src_label = {"ytmusic": "YouTube Music", "youtube": "YouTube", "soundcloud": "SoundCloud"}.get(platform, "Web")
        tracks: list[Track] = []
        for entry in data.get("entries") or []:
            if not isinstance(entry, dict):
                continue
            webpage_url = entry.get("webpage_url") or entry.get("url") or ""
            if not webpage_url:
                continue
            if not webpage_url.startswith("http") and platform in ("youtube", "ytmusic"):
                prefix = "https://music.youtube.com/watch?v=" if platform == "ytmusic" else "https://www.youtube.com/watch?v="
                webpage_url = f"{prefix}{webpage_url}"
            t_title = str(entry.get("title") or "").strip()
            if not t_title or t_title in ("[Deleted video]", "[Private video]"):
                continue
            t_artist = str(entry.get("uploader") or entry.get("channel") or entry.get("artist") or "Unknown")
            tracks.append(
                Track(
                    id=str(entry.get("id") or webpage_url),
                    title=t_title,
                    artist=t_artist,
                    duration=entry.get("duration"),
                    source=src_label,
                    webpage_url=webpage_url,
                    thumbnail_url=pick_thumbnail(entry) or cover,
                )
            )
        if not tracks:
            raise RuntimeError("Playlist is empty or private.")
        return ImportedPlaylist(
            name=title,
            description=desc,
            cover_url=cover,
            source_platform=platform,
            source_url=url,
            tracks=tracks,
        )


class TrackMatchResolver:
    """Matches external tracks (Spotify/Deezer/Apple) to ad-free playable YT Music / YT / SC streams."""

    def __init__(self, search_service: SearchService, library: Any) -> None:
        self.search_service = search_service
        self.library = library

    async def resolve_playable(
        self,
        track: Track,
        *,
        strategy: str = "ytmusic_first",
        prefer_studio: bool = True,
    ) -> Track:
        if not track.is_unresolved_external:
            return track

        source_key = track.external_id or track.webpage_url or track.id
        cached = self.library.get_resolved_source(source_key)
        if cached is not None and not cached.is_unresolved_external:
            return cached

        candidates = await self.find_alternatives(track, strategy=strategy, prefer_studio=prefer_studio, limit=8)
        if not candidates:
            raise RuntimeError(f"Could not find an ad-free audio match for '{track.title}' by {track.artist}.")
        best = candidates[0]
        self.library.save_resolved_source(source_key, best, confidence=0.95)
        return best

    async def find_alternatives(
        self,
        track: Track,
        *,
        strategy: str = "ytmusic_first",
        prefer_studio: bool = True,
        limit: int = 8,
    ) -> list[Track]:
        query = f"{track.artist} - {track.title}".strip(" -")
        if strategy == "ytmusic_first":
            sources = ("YouTube Music", "YouTube", "SoundCloud")
        elif strategy == "youtube_first":
            sources = ("YouTube", "YouTube Music", "SoundCloud")
        elif strategy == "soundcloud_first":
            sources = ("SoundCloud", "YouTube Music", "YouTube")
        else:
            sources = ("YouTube Music", "YouTube", "SoundCloud")

        opts = SearchOptions(
            sources=sources,
            limit_per_source=6,
            deduplicate=False,
            exclude_shorts=True,
            proxy_url=self.search_service.proxy_url,
            timeout_sec=self.search_service.timeout_sec,
        )
        raw = await self.search_service.search(query, options=opts)
        if not raw:
            return []

        scored = self._rank_candidates(track, raw, strategy=strategy, prefer_studio=prefer_studio)
        return scored[:limit]

    @staticmethod
    def _rank_candidates(
        target: Track,
        candidates: list[Track],
        *,
        strategy: str,
        prefer_studio: bool,
    ) -> list[Track]:
        target_tokens = set(normalize_music_text(f"{target.title} {target.artist}").split())
        target_wants_live = bool(_LIVE_REMIX_RE.search(target.title))
        preferred_source = {
            "ytmusic_first": "YouTube Music",
            "youtube_first": "YouTube",
            "soundcloud_first": "SoundCloud",
        }.get(strategy, "YouTube Music")

        def score(cand: Track) -> float:
            if cand.is_preview:
                return -1000.0
            s = 0.0
            cand_tokens = set(normalize_music_text(f"{cand.title} {cand.artist}").split())
            if target_tokens:
                s += 50.0 * (len(target_tokens & cand_tokens) / len(target_tokens))
            if target.duration and cand.duration:
                diff = abs(target.duration - cand.duration)
                if diff <= 3:
                    s += 30.0
                elif diff <= 8:
                    s += 18.0
                elif diff <= 20:
                    s += 5.0
                else:
                    s -= min(40.0, diff * 0.5)
            if cand.source == preferred_source:
                s += 15.0
            elif cand.source == "YouTube Music":
                s += 8.0
            if prefer_studio and not target_wants_live and _LIVE_REMIX_RE.search(cand.title):
                s -= 25.0
            return s

        return sorted(candidates, key=score, reverse=True)
