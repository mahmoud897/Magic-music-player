from __future__ import annotations

import asyncio
import http.server
import socketserver
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from mmp.cache_manager import AudioCacheManager
from mmp.models import Track
from mmp.search import AudioStream, SearchService, StreamExtractor
from mmp.stream_proxy import (
    LocalStreamProxy,
    parse_clen_from_url,
    parse_content_range_total,
    parse_http_range,
    should_proxy_stream,
)


class _RangeStrictHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    payload: bytes = b""
    max_allowed_span: int = 2 * 1024 * 1024
    requests_log: list[tuple[str, str | None]] = []

    def log_message(self, format: str, *args) -> None:
        return

    def do_GET(self) -> None:
        rng = self.headers.get("Range")
        self.__class__.requests_log.append((self.path, rng))
        if not rng or not rng.startswith("bytes="):
            self.send_error(403, "Unchunked GET throttled/blocked")
            return
        spec = rng[len("bytes=") :]
        raw_start, _, raw_end = spec.partition("-")
        if not raw_end:
            self.send_error(403, "Open-ended Range blocked")
            return
        start = int(raw_start)
        end = min(int(raw_end), len(self.payload) - 1)
        if end - start + 1 > self.max_allowed_span:
            self.send_error(413, "Range span too large")
            return
        if start >= len(self.payload) or end < start:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{len(self.payload)}")
            self.end_headers()
            return
        body = self.payload[start : end + 1]
        self.close_connection = True
        self.send_response(206)
        self.send_header("Content-Type", "audio/mp4")
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(self.payload)}")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        for off in range(0, len(body), 65536):
            self.wfile.write(body[off : off + 65536])
        self.wfile.flush()


class _HTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def test_stream_proxy_helpers() -> None:
    assert parse_clen_from_url("https://rr4.googlevideo.com/videoplayback?itag=140&clen=57526166&dur=3554") == 57526166
    assert parse_clen_from_url("https://example.com/audio.mp3") is None

    assert parse_content_range_total("bytes 0-1023/4096") == (0, 1023, 4096)
    assert parse_content_range_total("bytes 10-20/*") == (10, 20, None)
    assert parse_content_range_total(None) == (None, None, None)

    assert parse_http_range("bytes=0-", 1000) == (0, 999)
    assert parse_http_range("bytes=100-199", 1000) == (100, 199)
    assert parse_http_range("bytes=500-5000", 1000) == (500, 999)
    assert parse_http_range("bytes=-250", 1000) == (750, 999)
    with pytest.raises(ValueError):
        parse_http_range("bytes=1000-", 1000)

    assert should_proxy_stream("https://rr4.googlevideo.com/videoplayback?mime=audio%2Fmp4") is True
    assert should_proxy_stream("https://cdn.example/index.m3u8?token=abc") is False
    assert should_proxy_stream("http://127.0.0.1:8000/stream/abc") is False
    assert should_proxy_stream(r"C:\music\song.m4a") is False


def test_local_stream_proxy_chunks_and_seeks(monkeypatch) -> None:
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    payload = bytes((i % 251 for i in range(1_200_000)))
    _RangeStrictHandler.payload = payload
    _RangeStrictHandler.max_allowed_span = 300_000
    _RangeStrictHandler.requests_log = []

    upstream = _HTTPServer(("127.0.0.1", 0), _RangeStrictHandler)
    port = upstream.server_address[1]
    t = threading.Thread(target=upstream.serve_forever, daemon=True)
    t.start()

    proxy = LocalStreamProxy(chunk_size=256 * 1024)
    try:
        upstream_url = f"http://127.0.0.1:{port}/videoplayback?mime=audio%2Fmp4&clen={len(payload)}"
        local_url = proxy.register(upstream_url, headers={"User-Agent": "TestAgent/1.0"})

        # HEAD returns Content-Length and Accept-Ranges without breaking
        head_req = urllib.request.Request(local_url, method="HEAD")
        with urllib.request.urlopen(head_req, timeout=5.0) as resp:
            assert resp.status == 200
            assert resp.headers.get("Accept-Ranges") == "bytes"
            assert resp.headers.get("Content-Length") == str(len(payload))
            assert resp.headers.get("Content-Type") == "audio/mp4"

        # Open-ended GET Range (as mpv/ffmpeg emits on seek) is translated into bounded upstream chunks
        seek_offset = 700_000
        req_seek = urllib.request.Request(local_url, headers={"Range": f"bytes={seek_offset}-"})
        with urllib.request.urlopen(req_seek, timeout=5.0) as resp:
            assert resp.status == 206
            assert resp.headers.get("Content-Range") == f"bytes {seek_offset}-{len(payload) - 1}/{len(payload)}"
            received = resp.read()
        assert received == payload[seek_offset:]
        assert len(_RangeStrictHandler.requests_log) >= 2

        # Out-of-range request returns 416
        req_oob = urllib.request.Request(local_url, headers={"Range": f"bytes={len(payload) + 10}-"})
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req_oob, timeout=5.0)
        assert exc_info.value.code == 416
    finally:
        proxy.shutdown()
        upstream.shutdown()
        upstream.server_close()


def test_cache_manager_bounded_range_multi_chunk_no_limit(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    payload = b"ABCD" * 1_600_000  # 6.4 MB (> 3x 2 MiB chunks)
    _RangeStrictHandler.payload = payload
    _RangeStrictHandler.max_allowed_span = 2 * 1024 * 1024
    _RangeStrictHandler.requests_log = []

    upstream = _HTTPServer(("127.0.0.1", 0), _RangeStrictHandler)
    port = upstream.server_address[1]
    t = threading.Thread(target=upstream.serve_forever, daemon=True)
    t.start()

    cache_mgr = AudioCacheManager(cache_dir=tmp_path / "cache")
    done = threading.Event()
    saved: list[Path] = []
    try:
        url = f"http://127.0.0.1:{port}/videoplayback?clen={len(payload)}"
        thr = cache_mgr.cache_stream_in_background(
            "long_track",
            url,
            on_complete=lambda p: (saved.append(p), done.set()),
        )
        assert thr is not None
        assert done.wait(timeout=10.0)
        assert len(saved) == 1
        assert saved[0].read_bytes() == payload
        # Ensure it required multiple bounded chunks rather than single unchunked GET
        assert len(_RangeStrictHandler.requests_log) == 4
    finally:
        upstream.shutdown()
        upstream.server_close()


def test_search_and_extractor_guard_none_info() -> None:
    service = SearchService()
    with patch("mmp.search._create_ydl") as mock_create:
        mock_ydl = mock_create.return_value.__enter__.return_value
        mock_ydl.extract_info.return_value = None
        assert service._extract_search("ytsearch10:test", "YouTube") == []

    extractor = StreamExtractor()
    with patch("mmp.search._create_ydl") as mock_create:
        mock_ydl = mock_create.return_value.__enter__.return_value
        mock_ydl.extract_info.return_value = None
        with pytest.raises(RuntimeError, match="unavailable|extracted"):
            asyncio.run(extractor.get_audio_stream("https://www.youtube.com/watch?v=deadbeef123"))


def test_pending_restore_position_only_applies_to_matching_track(tmp_path: Path) -> None:
    from mmp.controller import MMPController

    ctrl = MagicMock(spec=MMPController)
    ctrl._pending_restore_position = 565.52
    ctrl._pending_restore_track_id = "track_old"
    ctrl.current_stream_url = None
    ctrl.player = MagicMock()
    ctrl.cache_manager = MagicMock()
    ctrl.cache_manager.get_cached_audio.return_value = None
    ctrl.config_model = MagicMock()
    ctrl.config_model.enable_stream_cache = False
    ctrl.config_model.crossfade_seconds = 0.0
    ctrl.library = MagicMock()
    ctrl.prefetch_manager = MagicMock()
    ctrl._muted = False
    ctrl._volume = 70
    ctrl._desktop_hooks = {}
    ctrl._tick_wake = MagicMock()

    other_track = Track(
        id="track_new",
        title="New Song",
        artist="Artist",
        duration=200,
        source="YouTube",
        webpage_url="https://www.youtube.com/watch?v=track_new",
    )
    MMPController._start_playing_stream(ctrl, "http://127.0.0.1/audio.m4a", {}, other_track)
    ctrl.player.play.assert_called_once_with(
        "http://127.0.0.1/audio.m4a",
        {},
        start_pos=0.0,
        expected_duration=200.0,
        is_local_file=False,
    )
    assert ctrl._pending_restore_position is None
    assert ctrl._pending_restore_track_id is None

    ctrl.player.play.reset_mock()
    ctrl._pending_restore_position = 565.52
    ctrl._pending_restore_track_id = "track_old"
    same_track = Track(
        id="track_old",
        title="Old Song",
        artist="Artist",
        duration=1900,
        source="YouTube",
        webpage_url="https://www.youtube.com/watch?v=track_old",
    )
    MMPController._start_playing_stream(ctrl, "http://127.0.0.1/audio2.m4a", {}, same_track)
    ctrl.player.play.assert_called_once_with(
        "http://127.0.0.1/audio2.m4a",
        {},
        start_pos=565.52,
        expected_duration=1900.0,
        is_local_file=False,
    )
