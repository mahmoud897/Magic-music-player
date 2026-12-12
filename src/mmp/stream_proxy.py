from __future__ import annotations

import hashlib
import http.server
import os
import re
import socketserver
import threading
import urllib.error
import urllib.request
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .cache_manager import is_manifest_stream_url
from .logging_config import get_logger
from .net import open_url

logger = get_logger("stream_proxy")

DEFAULT_PROXY_CHUNK_SIZE = 1024 * 1024  # 1 MiB bounded Range requests bypass YouTube throttling
_STREAM_SLICE_BYTES = 32 * 1024
_DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


def _ensure_loopback_no_proxy() -> None:
    """Ensure local loopback traffic bypasses any configured HTTP(S) proxy."""
    for var in ("NO_PROXY", "no_proxy"):
        existing = [item.strip() for item in os.environ.get(var, "").split(",") if item.strip()]
        changed = False
        for host in ("127.0.0.1", "localhost"):
            if host not in existing:
                existing.append(host)
                changed = True
        if changed or var not in os.environ:
            os.environ[var] = ",".join(existing)


def parse_clen_from_url(url: str) -> int | None:
    """Extract exact content length from `&clen=` query parameter if present."""
    match = re.search(r"[?&]clen=(\d+)", url)
    if not match:
        return None
    try:
        value = int(match.group(1))
        return value if value > 0 else None
    except ValueError:
        return None


def parse_content_range_total(header_value: str | None) -> tuple[int | None, int | None, int | None]:
    """Parse `Content-Range: bytes start-end/total` -> `(start, end, total)`."""
    if not header_value:
        return None, None, None
    match = re.match(r"^\s*bytes\s+(\d+)-(\d+)/(\d+|\*)\s*$", header_value, re.IGNORECASE)
    if not match:
        return None, None, None
    start = int(match.group(1))
    end = int(match.group(2))
    total = int(match.group(3)) if match.group(3).isdigit() else None
    return start, end, total


def parse_http_range(range_header: str | None, total_size: int) -> tuple[int, int] | None:
    """Parse `Range: bytes=...` against `total_size`. Returns `(start, end)` inclusive, or `None` if absent."""
    if not range_header or total_size <= 0:
        return None
    match = re.match(r"^\s*bytes=(\d*)-(\d*)\s*$", range_header, re.IGNORECASE)
    if not match:
        raise ValueError(f"Unsupported Range header: {range_header}")
    raw_start, raw_end = match.group(1), match.group(2)
    if not raw_start and not raw_end:
        raise ValueError(f"Empty Range header: {range_header}")

    if not raw_start:
        # Suffix byte range: bytes=-N
        suffix_len = int(raw_end)
        if suffix_len <= 0:
            raise ValueError("Invalid suffix range")
        start = max(0, total_size - suffix_len)
        end = total_size - 1
        return start, end

    start = int(raw_start)
    if start >= total_size:
        raise ValueError("Range start exceeds content length")
    if raw_end:
        end = min(int(raw_end), total_size - 1)
    else:
        end = total_size - 1
    if end < start:
        raise ValueError("Range end precedes start")
    return start, end


def should_proxy_stream(stream_url: str) -> bool:
    """Return True when a stream URL should go through the bounded Range loopback proxy."""
    if not stream_url:
        return False
    parsed = urlparse(stream_url)
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    if host in ("127.0.0.1", "localhost", "::1"):
        return False
    if is_manifest_stream_url(stream_url):
        return False
    return True


@dataclass
class _RegisteredStream:
    token: str
    url: str
    headers: dict[str, str]
    total_size: int | None = None
    content_type: str = "audio/mp4"
    chunk_size: int = DEFAULT_PROXY_CHUNK_SIZE
    supports_range: bool = True
    lock: threading.Lock = None  # type: ignore[assignment]
    head_cache: dict[tuple[int, int], bytes] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        self.lock = threading.Lock()
        self.head_cache = {}


class _QuietThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        # Suppress normal socket disconnects when mpv aborts reads on seek/stop.
        return


def _make_handler(proxy: LocalStreamProxy) -> type[http.server.BaseHTTPRequestHandler]:
    class _ProxyRequestHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _extract_token(self) -> str | None:
            path = self.path.split("?", 1)[0].strip("/")
            parts = path.split("/")
            if len(parts) == 2 and parts[0] == "stream":
                return parts[1]
            return None

        def do_HEAD(self) -> None:
            self._handle_request(send_body=False)

        def do_GET(self) -> None:
            self._handle_request(send_body=True)

        def _handle_request(self, *, send_body: bool) -> None:
            token = self._extract_token()
            entry = proxy._get_entry(token) if token else None
            if entry is None:
                self.send_error(404, "Stream not registered")
                return

            try:
                if not proxy._ensure_metadata(entry):
                    # Upstream does not support byte ranges or size is unknown; fall back cleanly.
                    self._relay_unchunked(entry, send_body=send_body)
                    return

                assert entry.total_size is not None
                total_size = entry.total_size
                range_hdr = self.headers.get("Range")
                if range_hdr:
                    try:
                        start, end = parse_http_range(range_hdr, total_size)  # type: ignore[misc]
                    except ValueError:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{total_size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    status_code = 206
                else:
                    start, end = 0, total_size - 1
                    status_code = 200

                content_length = end - start + 1
                self.send_response(status_code)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Type", entry.content_type)
                if status_code == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{total_size}")
                self.send_header("Content-Length", str(content_length))
                self.send_header("Connection", "close")
                self.end_headers()

                if send_body:
                    self._stream_ranged(entry, start, end)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return
            except Exception as exc:
                logger.debug("Proxy request ended for %s: %s", token, exc)

        def _relay_unchunked(self, entry: _RegisteredStream, *, send_body: bool) -> None:
            headers = dict(entry.headers)
            headers.setdefault("User-Agent", _DEFAULT_USER_AGENT)
            req = urllib.request.Request(entry.url, headers=headers, method="GET" if send_body else "HEAD")
            try:
                with open_url(req, timeout=15.0, proxy_url=proxy.proxy_url) as resp:
                    status = getattr(resp, "status", 200) or 200
                    ctype = resp.headers.get("Content-Type") or entry.content_type
                    clen = resp.headers.get("Content-Length")
                    self.send_response(status)
                    self.send_header("Content-Type", ctype)
                    if clen and clen.isdigit():
                        self.send_header("Content-Length", clen)
                    self.send_header("Connection", "close")
                    self.end_headers()
                    if send_body:
                        while True:
                            buf = resp.read(_STREAM_SLICE_BYTES)
                            if not buf:
                                break
                            self.wfile.write(buf)
                        self.wfile.flush()
            except urllib.error.HTTPError as http_err:
                self.send_error(http_err.code, str(http_err.reason))

        def _stream_ranged(self, entry: _RegisteredStream, start: int, end: int) -> None:
            cur = start
            chunk_size = max(256 * 1024, entry.chunk_size)
            stalls = 0
            while cur <= end:
                # Check tiny RAM cache for chunk-0 / small probe hits
                cached_slice = proxy._get_cached_slice(entry, cur, end)
                if cached_slice is not None:
                    self.wfile.write(cached_slice)
                    cur += len(cached_slice)
                    stalls = 0
                    continue

                req_end = min(end, cur + chunk_size - 1)
                headers = dict(entry.headers)
                headers.setdefault("User-Agent", _DEFAULT_USER_AGENT)
                headers["Range"] = f"bytes={cur}-{req_end}"

                success = False
                made_progress = False
                last_exc: Exception | None = None
                for attempt in range(3):
                    try:
                        req = urllib.request.Request(entry.url, headers=headers)
                        with open_url(req, timeout=15.0, proxy_url=proxy.proxy_url) as resp:
                            status = getattr(resp, "status", None)
                            if status == 200:
                                # Server ignored Range; fast-forward to `cur` and stream up to `end`
                                remaining = cur
                                while remaining > 0:
                                    skip = resp.read(min(_STREAM_SLICE_BYTES, remaining))
                                    if not skip:
                                        return
                                    remaining -= len(skip)
                            while cur <= req_end:
                                to_read = min(_STREAM_SLICE_BYTES, req_end - cur + 1)
                                buf = resp.read(to_read)
                                if not buf:
                                    break
                                self.wfile.write(buf)
                                cur += len(buf)
                                made_progress = True
                            self.wfile.flush()
                            success = True
                            break
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                        raise
                    except Exception as exc:
                        last_exc = exc
                        headers["Range"] = f"bytes={cur}-{req_end}"
                        if attempt >= 2:
                            break
                if not success:
                    if last_exc is not None:
                        raise last_exc
                    break
                if made_progress:
                    stalls = 0
                else:
                    stalls += 1
                    if stalls >= 3:
                        logger.warning("Aborting stalled ranged proxy stream at byte %d/%d", cur, end)
                        break

    return _ProxyRequestHandler


class LocalStreamProxy:
    """Loopback HTTP server translating open/seek reads into fast bounded HTTP Range requests."""

    def __init__(self, *, max_entries: int = 32, chunk_size: int = DEFAULT_PROXY_CHUNK_SIZE, proxy_url: str = "") -> None:
        self._chunk_size = max(256 * 1024, chunk_size)
        self._max_entries = max(4, max_entries)
        self.proxy_url = proxy_url
        self._lock = threading.RLock()
        self._entries: OrderedDict[str, _RegisteredStream] = OrderedDict()
        self._server: _QuietThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._stopped = False

    @property
    def port(self) -> int | None:
        with self._lock:
            if self._server is None:
                return None
            return int(self._server.server_address[1])

    def ensure_started(self) -> int:
        with self._lock:
            if self._stopped:
                self._stopped = False
            if self._server is not None:
                return int(self._server.server_address[1])
            _ensure_loopback_no_proxy()
            server = _QuietThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self))
            thread = threading.Thread(target=server.serve_forever, name="mmp-stream-proxy", daemon=True)
            thread.start()
            self._server = server
            self._thread = thread
            port = int(server.server_address[1])
            logger.debug("Started LocalStreamProxy on 127.0.0.1:%d", port)
            return port

    def register(
        self,
        stream_url: str,
        *,
        headers: dict[str, str] | None = None,
        filesize: int | None = None,
        chunk_size: int | None = None,
    ) -> str:
        """Register an upstream stream URL and return a local loopback URL."""
        port = self.ensure_started()
        token = hashlib.sha256(stream_url.encode("utf-8")).hexdigest()[:24]
        clean_headers = {str(k): str(v) for k, v in (headers or {}).items()}
        clen = parse_clen_from_url(stream_url)
        total = clen if clen is not None else (int(filesize) if filesize and filesize > 0 else None)
        eff_chunk = self._chunk_size
        if chunk_size and chunk_size > 0:
            eff_chunk = min(self._chunk_size, int(chunk_size))

        qs = parse_qs(urlparse(stream_url).query)
        mime = unquote(qs["mime"][0]) if "mime" in qs and qs["mime"] else "audio/mp4"

        with self._lock:
            existing = self._entries.get(token)
            if existing is not None:
                existing.url = stream_url
                existing.headers = clean_headers
                if total is not None and existing.total_size is None:
                    existing.total_size = total
                self._entries.move_to_end(token)
            else:
                while len(self._entries) >= self._max_entries:
                    self._entries.popitem(last=False)
                self._entries[token] = _RegisteredStream(
                    token=token,
                    url=stream_url,
                    headers=clean_headers,
                    total_size=total,
                    content_type=mime,
                    chunk_size=eff_chunk,
                )
        return f"http://127.0.0.1:{port}/stream/{token}"

    def _get_entry(self, token: str) -> _RegisteredStream | None:
        with self._lock:
            entry = self._entries.get(token)
            if entry is not None:
                self._entries.move_to_end(token)
            return entry

    def _ensure_metadata(self, entry: _RegisteredStream) -> bool:
        """Ensure total byte size & range capability are known; returns False if unseekable/unknown."""
        with entry.lock:
            if not entry.supports_range:
                return False
            if entry.total_size is not None and entry.total_size > 0:
                return True

            headers = dict(entry.headers)
            headers.setdefault("User-Agent", _DEFAULT_USER_AGENT)
            probe_end = min(65536 - 1, entry.chunk_size - 1)
            headers["Range"] = f"bytes=0-{probe_end}"
            req = urllib.request.Request(entry.url, headers=headers)
            try:
                with open_url(req, timeout=15.0, proxy_url=self.proxy_url) as resp:
                    status = getattr(resp, "status", None)
                    ctype = resp.headers.get("Content-Type")
                    if ctype:
                        entry.content_type = ctype.split(";", 1)[0].strip() or entry.content_type
                    start, end, total = parse_content_range_total(resp.headers.get("Content-Range"))
                    data = resp.read(probe_end + 1)
                    if status == 206 and total is not None and total > 0:
                        entry.total_size = total
                        if data and start == 0:
                            entry.head_cache[(0, len(data) - 1)] = data
                        return True
                    clen = resp.headers.get("Content-Length")
                    if status == 200 and clen and clen.isdigit():
                        total_200 = int(clen)
                        entry.total_size = total_200
                        entry.supports_range = False
                        return False
            except Exception as exc:
                logger.debug("Upstream Range metadata probe failed: %s", exc)
            entry.supports_range = False
            return False

    def _get_cached_slice(self, entry: _RegisteredStream, cur: int, end: int) -> bytes | None:
        with entry.lock:
            for (c_start, c_end), data in entry.head_cache.items():
                if c_start <= cur <= c_end:
                    offset = cur - c_start
                    max_len = end - cur + 1
                    return data[offset : offset + max_len]
        return None

    def shutdown(self) -> None:
        with self._lock:
            self._stopped = True
            server = self._server
            self._server = None
            self._thread = None
            self._entries.clear()
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass
