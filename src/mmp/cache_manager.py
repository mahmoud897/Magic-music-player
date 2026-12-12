from __future__ import annotations

import hashlib
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from .config import APP_DIR, ensure_dir
from .logging_config import get_logger
from .net import open_url

logger = get_logger("cache")


_FAST_AUDIO_EXTS = ("m4a", "opus", "webm", "mp3", "ogg", "flac", "wav", "aac", "mp4")
_CACHE_RANGE_CHUNK_BYTES = 2 * 1024 * 1024  # 2 MiB bounded Range chunks avoid YouTube ~32 KB/s throttling
_MANIFEST_EXTS = (".m3u8", ".m3u", ".mpd")
_NON_AUDIO_MIME_TYPES = frozenset({
    "application/vnd.apple.mpegurl",
    "application/x-mpegurl",
    "audio/mpegurl",
    "audio/x-mpegurl",
    "application/dash+xml",
    "application/json",
    "application/xml",
    "text/xml",
    "text/html",
    "text/plain",
})
_NON_AUDIO_PREFIXES = (b"#extm3u", b"#ext-", b"<!doctype", b"<html", b"<?xml", b"{")


def is_manifest_stream_url(stream_url: str) -> bool:
    """Return True if URL points to a segmented playlist/manifest rather than a single audio file."""
    if not stream_url:
        return False
    try:
        path = urlparse(stream_url).path.lower()
    except Exception:
        path = stream_url.split("?", 1)[0].lower()
    return path.endswith(_MANIFEST_EXTS)


def _is_non_audio_content_type(content_type: str | None) -> bool:
    if not content_type:
        return False
    mime = content_type.split(";", 1)[0].strip().lower()
    return mime in _NON_AUDIO_MIME_TYPES or mime.startswith("text/")


def _has_non_audio_header(data: bytes) -> bool:
    if not data:
        return False
    return data.lstrip()[:64].lower().startswith(_NON_AUDIO_PREFIXES)


def _read_file_head(path: Path, size: int = 128) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read(size)
    except OSError:
        return b""


class AudioCacheManager:
    """Manages an on-disk LRU audio cache for transparent offline playback."""

    def __init__(
        self,
        cache_dir: Path | None = None,
        max_size_bytes: int = 1024 * 1024 * 1024,
        proxy_url: str = "",
    ) -> None:
        self.cache_dir = (cache_dir or (APP_DIR / "cache")).resolve()
        self.max_size_bytes = max_size_bytes
        self.proxy_url = proxy_url
        ensure_dir(self.cache_dir)
        self._active_downloads: set[str] = set()
        self._duration_cache: dict[tuple[str, int, int], float | None] = {}
        self._valid_header_cache: set[tuple[str, int, int]] = set()
        self._lock = threading.RLock()

    def _hash_key(self, track_id: str) -> str:
        clean = track_id.strip()
        return hashlib.sha256(clean.encode("utf-8")).hexdigest()[:24]

    def _probe_cached_duration(self, candidate: Path, st: os.stat_result) -> float | None:
        cache_key = (str(candidate), st.st_mtime_ns, st.st_size)
        with self._lock:
            if cache_key in self._duration_cache:
                return self._duration_cache[cache_key]
        from .downloader import probe_audio_duration

        dur = probe_audio_duration(candidate)
        with self._lock:
            if len(self._duration_cache) >= 256:
                self._duration_cache.clear()
            self._duration_cache[cache_key] = dur
        return dur

    def get_cached_audio(self, track_id: str, expected_duration: float = 0.0) -> Path | None:
        """Return the path to a cached audio file if it exists and is non-empty."""
        if not track_id or track_id.startswith("local:"):
            return None
        with self._lock:
            if track_id in self._active_downloads:
                return None
        key = self._hash_key(track_id)
        for ext in _FAST_AUDIO_EXTS:
            candidate = self.cache_dir / f"{key}.{ext}"
            try:
                st = candidate.stat()
            except OSError:
                continue
            if not candidate.is_file() or st.st_size <= 4096:
                continue
            stat_key = (str(candidate), st.st_mtime_ns, st.st_size)
            with self._lock:
                header_verified = stat_key in self._valid_header_cache
            if not header_verified:
                if _has_non_audio_header(_read_file_head(candidate)):
                    logger.warning("Evicting non-audio playlist/HTML cached file for %s: %s", track_id, candidate)
                    with self._lock:
                        self._duration_cache.pop(stat_key, None)
                        try:
                            candidate.unlink(missing_ok=True)
                        except OSError:
                            pass
                    continue
                with self._lock:
                    if len(self._valid_header_cache) >= 512:
                        self._valid_header_cache.clear()
                    self._valid_header_cache.add(stat_key)
            if expected_duration > 10.0:
                dur = self._probe_cached_duration(candidate, st)
                if dur is None or dur < (expected_duration * 0.85):
                    logger.warning(
                        "Evicting invalid or truncated cached file for %s (%.1fs < %.1fs): %s",
                        track_id,
                        dur or 0.0,
                        expected_duration,
                        candidate,
                    )
                    with self._lock:
                        self._duration_cache.pop(stat_key, None)
                        self._valid_header_cache.discard(stat_key)
                        try:
                            candidate.unlink(missing_ok=True)
                        except OSError:
                            pass
                    continue
            with self._lock:
                if not candidate.exists():
                    continue
                if (time.time() - st.st_mtime) > 60.0:
                    try:
                        os.utime(candidate, None)  # Refresh access timestamp for LRU
                    except OSError:
                        pass
            return candidate
        return None

    def remove_cached_audio(self, track_id: str) -> None:
        """Remove cached files for the given track_id (e.g. if corrupted or incomplete)."""
        if not track_id or track_id.startswith("local:"):
            return
        key = self._hash_key(track_id)
        for f in self.cache_dir.glob(f"{key}.*"):
            try:
                if f.is_file():
                    f.unlink(missing_ok=True)
            except OSError:
                pass

    def get_cache_target(self, track_id: str, ext: str = "m4a") -> Path:
        """Return a target file path for saving newly downloaded or streamed audio."""
        key = self._hash_key(track_id)
        clean_ext = ext.lstrip(".")
        return self.cache_dir / f"{key}.{clean_ext}"

    def put_file(self, track_id: str, source_path: Path) -> Path | None:
        """Store an existing audio file in the cache under this track_id."""
        if not source_path.is_file() or source_path.stat().st_size < 4096:
            return None
        target = self.get_cache_target(track_id, ext=source_path.suffix.lstrip("."))
        try:
            if source_path.resolve() != target.resolve():
                shutil.copy2(source_path, target)
            self.evict_if_needed()
            return target
        except Exception as exc:
            logger.warning("Could not store %s in audio cache: %s", track_id, exc)
            return None

    def evict_if_needed(self) -> int:
        """Enforce maximum cache size by evicting least recently modified files. Returns freed bytes."""
        with self._lock:
            try:
                files = [
                    f
                    for f in self.cache_dir.iterdir()
                    if f.is_file() and not f.name.endswith((".part", ".tmp"))
                ]
            except OSError:
                return 0

            sized: list[tuple[Path, int, float]] = []
            total_size = 0
            for f in files:
                try:
                    st = f.stat()
                    sized.append((f, st.st_size, st.st_mtime))
                    total_size += st.st_size
                except OSError:
                    continue

            if total_size <= self.max_size_bytes:
                return 0

            # Sort by mtime (oldest first)
            sized.sort(key=lambda item: item[2])
            freed = 0
            for f, size, _mtime in sized:
                if total_size - freed <= self.max_size_bytes:
                    break
                try:
                    f.unlink(missing_ok=True)
                    freed += size
                except OSError:
                    continue
            logger.info("Evicted %d bytes from audio cache", freed)
            return freed

    def clear(self) -> None:
        """Remove all files in the cache."""
        with self._lock:
            for f in self.cache_dir.glob("*"):
                try:
                    if f.is_file():
                        f.unlink(missing_ok=True)
                except OSError:
                    pass

    def clear_cache(self) -> None:
        """Alias for clear()."""
        self.clear()

    def get_cache_size_mb(self) -> float:
        """Return total size of cached files in megabytes."""
        return float(self.stats().get("total_mb", 0.0))

    def cache_stream_in_background(
        self,
        track_id: str,
        stream_url: str,
        http_headers: dict[str, str] | None = None,
        ext: str = "m4a",
        on_complete: Callable[[Path], None] | None = None,
        expected_duration: float = 0.0,
    ) -> threading.Thread | None:
        """Download and cache the audio stream in background if not already cached."""
        if not track_id or track_id.startswith("local:") or not stream_url:
            return None
        if not (stream_url.startswith("http://") or stream_url.startswith("https://")):
            return None
        if is_manifest_stream_url(stream_url):
            logger.debug("Skipping background stream cache for manifest URL (%s)", track_id)
            return None

        # Check if already present on disk
        if self.get_cached_audio(track_id, expected_duration=expected_duration) is not None:
            return None

        with self._lock:
            if track_id in self._active_downloads:
                return None
            self._active_downloads.add(track_id)

        target = self.get_cache_target(track_id, ext=ext)
        part_target = target.with_suffix(f".{ext}.part")

        def _worker() -> None:
            try:
                req_headers = {
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                    )
                }
                if http_headers:
                    for k, v in http_headers.items():
                        req_headers[k] = v

                # Determine expected total bytes if available from URL (e.g. &clen=...)
                expected_total: int | None = None
                m_clen = re.search(r"[?&]clen=(\d+)", stream_url)
                if m_clen:
                    try:
                        expected_total = int(m_clen.group(1))
                    except ValueError:
                        pass

                chunk_limit = _CACHE_RANGE_CHUNK_BYTES
                use_bounded_range = True
                downloaded = 0
                max_stream_retries = 5
                retries = 0
                attempts = 0
                non_audio_abort = False

                while retries < max_stream_retries:
                    max_attempts = (
                        max(200, (expected_total // chunk_limit) + max_stream_retries + 20)
                        if expected_total
                        else 200
                    )
                    if attempts >= max_attempts:
                        break
                    attempts += 1
                    requested_len: int | None = None
                    try:
                        cur_headers = dict(req_headers)
                        if use_bounded_range:
                            if expected_total is not None and expected_total > 0:
                                chunk_end = min(downloaded + chunk_limit - 1, expected_total - 1)
                                requested_len = chunk_end - downloaded + 1
                                cur_headers["Range"] = f"bytes={downloaded}-{chunk_end}"
                            else:
                                chunk_end = downloaded + chunk_limit - 1
                                requested_len = chunk_end - downloaded + 1
                                cur_headers["Range"] = f"bytes={downloaded}-{chunk_end}"
                        elif downloaded > 0:
                            cur_headers["Range"] = f"bytes={downloaded}-"

                        req = urllib.request.Request(stream_url, headers=cur_headers)

                        with open_url(req, timeout=20.0, proxy_url=self.proxy_url) as response:
                            if _is_non_audio_content_type(response.headers.get("Content-Type")):
                                logger.warning(
                                    "Skipping non-audio stream response for %s (Content-Type=%s)",
                                    track_id,
                                    response.headers.get("Content-Type"),
                                )
                                non_audio_abort = True
                                break
                            status = getattr(response, "status", None)
                            if downloaded > 0 and status == 200:
                                # Server ignored Range header; restart clean instead of appending from byte 0
                                downloaded = 0
                                if m_clen is None:
                                    expected_total = None
                            mode = "wb" if downloaded == 0 else "ab"

                            cl_header = response.headers.get("Content-Length")
                            cr_header = response.headers.get("Content-Range")
                            cr_span: int | None = None
                            if cr_header:
                                m_cr_span = re.match(r"^\s*bytes\s+(\d+)-(\d+)/(\d+|\*)\s*$", cr_header, re.IGNORECASE)
                                if m_cr_span:
                                    cr_start = int(m_cr_span.group(1))
                                    cr_end = int(m_cr_span.group(2))
                                    cr_span = cr_end - cr_start + 1
                                    if expected_total is None and m_cr_span.group(3).isdigit():
                                        expected_total = int(m_cr_span.group(3))
                            if expected_total is None and status == 200 and cl_header and cl_header.isdigit():
                                expected_total = int(cl_header)
                            if expected_total is None and status != 206 and cl_header and cl_header.isdigit():
                                expected_total = downloaded + int(cl_header)

                            resp_cl: int | None = int(cl_header) if (cl_header and cl_header.isdigit()) else None
                            bytes_read_this_attempt = 0
                            is_first_chunk = downloaded == 0
                            read_fn = getattr(response, "read1", response.read)
                            pending_buf = bytearray()
                            flush_threshold = _CACHE_RANGE_CHUNK_BYTES

                            def _flush_pending(open_mode: str) -> None:
                                if not pending_buf:
                                    return
                                with open(part_target, open_mode) as out_file:
                                    out_file.write(pending_buf)
                                pending_buf.clear()

                            cur_mode = mode
                            while True:
                                if resp_cl is not None and bytes_read_this_attempt >= resp_cl:
                                    break
                                to_read = 64 * 1024
                                if resp_cl is not None:
                                    to_read = min(to_read, resp_cl - bytes_read_this_attempt)
                                chunk = read_fn(to_read)
                                if not chunk:
                                    break
                                if is_first_chunk:
                                    is_first_chunk = False
                                    if _has_non_audio_header(chunk):
                                        logger.warning(
                                            "Aborting stream cache for %s: payload header is playlist/HTML",
                                            track_id,
                                        )
                                        non_audio_abort = True
                                        break
                                pending_buf.extend(chunk)
                                chunk_len = len(chunk)
                                downloaded += chunk_len
                                bytes_read_this_attempt += chunk_len
                                if len(pending_buf) >= flush_threshold:
                                    _flush_pending(cur_mode)
                                    cur_mode = "ab"
                            if not non_audio_abort and pending_buf:
                                _flush_pending(cur_mode)

                        if non_audio_abort:
                            break

                        if expected_total is not None and downloaded >= expected_total:
                            break

                        if bytes_read_this_attempt == 0:
                            break

                        slice_complete = status == 206 and (
                            (requested_len is not None and bytes_read_this_attempt >= requested_len)
                            or (cr_span is not None and cr_span >= 65536 and bytes_read_this_attempt >= cr_span)
                        )
                        if slice_complete:
                            retries = 0
                            continue

                        # Server closed early before expected_total or slice end; count as a retry
                        retries += 1
                        time.sleep(0.5)

                    except urllib.error.HTTPError as http_err:
                        if downloaded == 0 and use_bounded_range and http_err.code in (400, 416):
                            use_bounded_range = False
                            continue
                        logger.debug(
                            "Background stream HTTP error %s at %d bytes for %s",
                            http_err.code,
                            downloaded,
                            track_id,
                        )
                        retries += 1
                        time.sleep(0.5)
                    except Exception as loop_err:
                        logger.debug(
                            "Background stream chunk read error at %d bytes for %s: %s",
                            downloaded,
                            track_id,
                            loop_err,
                        )
                        retries += 1
                        time.sleep(0.5)

                is_complete = not non_audio_abort
                if is_complete and expected_total is not None and expected_total > 0:
                    if downloaded < int(expected_total * 0.95):
                        logger.warning(
                            "Background stream download truncated for %s: got %d of %d bytes",
                            track_id,
                            downloaded,
                            expected_total,
                        )
                        is_complete = False

                if is_complete and part_target.exists() and _has_non_audio_header(_read_file_head(part_target)):
                    logger.warning("Discarding non-audio playlist/HTML cached file for %s", track_id)
                    is_complete = False

                if is_complete and expected_duration > 10.0 and part_target.exists():
                    from .downloader import probe_audio_duration
                    actual_dur = probe_audio_duration(part_target)
                    if actual_dur is None or actual_dur < (expected_duration * 0.85):
                        logger.warning(
                            "Background stream download invalid or truncated for %s: probed %.1fs < expected %.1fs",
                            track_id,
                            actual_dur or 0.0,
                            expected_duration,
                        )
                        is_complete = False

                if is_complete and part_target.exists() and part_target.stat().st_size > 8192:
                    try:
                        if target.exists():
                            target.unlink(missing_ok=True)
                        part_target.replace(target)
                    except OSError as err:
                        logger.warning("Could not replace cache target file for %s: %s", track_id, err)
                        is_complete = False

                if is_complete and target.exists():
                    self.evict_if_needed()
                    logger.info("Successfully cached audio stream for %s (%d bytes)", track_id, target.stat().st_size)
                    if on_complete:
                        try:
                            on_complete(target)
                        except Exception as cb_err:
                            logger.debug("on_complete callback error: %s", cb_err)
                else:
                    if part_target.exists():
                        part_target.unlink(missing_ok=True)
            except Exception as exc:
                logger.debug("Background stream caching skipped or failed for %s: %s", track_id, exc)
                try:
                    if part_target.exists():
                        part_target.unlink(missing_ok=True)
                except OSError:
                    pass
            finally:
                with self._lock:
                    self._active_downloads.discard(track_id)

        thread = threading.Thread(target=_worker, name=f"CacheStream-{track_id[:8]}", daemon=True)
        thread.start()
        return thread

    def stats(self) -> dict[str, Any]:
        """Return cache statistics."""
        try:
            files = [
                f
                for f in self.cache_dir.iterdir()
                if f.is_file() and not f.name.endswith((".part", ".tmp"))
            ]
            total_bytes = sum(f.stat().st_size for f in files)
            return {
                "count": len(files),
                "total_bytes": total_bytes,
                "total_mb": round(total_bytes / (1024 * 1024), 2),
            }
        except OSError:
            return {"count": 0, "total_bytes": 0, "total_mb": 0.0}
