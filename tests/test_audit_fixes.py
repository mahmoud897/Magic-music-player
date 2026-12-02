from __future__ import annotations

import asyncio
import struct
import threading
import time
import tkinter as tk
import wave
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from mmp.app import MagicMusicPlayerApp
from mmp.config import AppConfig
from mmp.downloader import (
    DownloadCancelledError,
    DownloadManager,
    DownloadProgress,
    DownloadStatus,
    build_track_stem,
    probe_audio_duration,
)
from mmp.library import MusicLibrary
from mmp.lyrics import LyricsData, LyricsService
from mmp.models import Track
from mmp.player import AudioPlayer
from mmp.prefetch import PrefetchManager
from mmp.queue_manager import PlaybackQueue
from mmp.search import AudioStream, StreamExtractor
from mmp.search_entry import FakeKeyEvent, SearchEntryController

SHIFT = 0x0001
CTRL = 0x0004


def test_search_entry_shift_selection_and_copy(tmp_path: Path) -> None:
    root = tk.Tk()
    root.withdraw()
    try:
        var = tk.StringVar(master=root)
        entry = tk.Entry(root, textvariable=var)
        ctrl = SearchEntryController(entry, var)

        for ch in "ab ab":
            ctrl._on_key(FakeKeyEvent(keysym="space" if ch == " " else "a", char=ch))
        assert ctrl.text == "ab ab"

        # Shift+Left twice selects trailing "ab" specifically (not leading "ab")
        ctrl._on_key(FakeKeyEvent(keysym="Left", state=SHIFT))
        ctrl._on_key(FakeKeyEvent(keysym="Left", state=SHIFT))
        assert ctrl._selection_span() == (3, 5)
        ctrl._on_key(FakeKeyEvent(keysym="BackSpace"))
        assert ctrl.text == "ab "

        # Click release while widget has selection must not clear it
        entry.select_range(0, 2)
        ctrl._sync_after_click()
        assert entry.select_present()
    finally:
        root.destroy()


def test_stream_extractor_invalidate_and_lock() -> None:
    extractor = StreamExtractor()
    url = "https://youtube.com/watch?v=locktest"
    stream = AudioStream(url="http://audio", expires_at=time.time() + 1000)
    extractor.cache_stream(url, stream)
    assert extractor.get_cached_stream(url) == stream

    extractor.invalidate_stream(url)
    assert extractor.get_cached_stream(url) is None


def test_music_library_concurrent_access(tmp_path: Path) -> None:
    lib = MusicLibrary(tmp_path / "concurrent.db")
    errors: list[Exception] = []

    def worker(offset: int) -> None:
        try:
            for i in range(15):
                t = Track(
                    id=f"t_{offset}_{i}",
                    title=f"Song {i}",
                    artist="Artist",
                    duration=100,
                    source="YT",
                    webpage_url=f"https://example.test/{offset}/{i}",
                )
                lib.record_play(t)
                lib.set_favorite(t, i % 2 == 0)
                lib.set_setting(f"k_{offset}", str(i))
                _ = lib.favorites()
                _ = lib.recent_plays(limit=10)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    lib.close()
    assert errors == []


def test_build_track_stem_handles_arabic_and_illegal_chars() -> None:
    track = Track(
        id="yt:abc/123",
        title='فيروز: أغنية "جديدة"*?<>| ' + ("ا" * 200),
        artist="Fairuz",
        duration=200,
        source="YouTube",
        webpage_url="https://youtube.com/watch?v=abc",
    )
    stem = build_track_stem(track)
    assert len(stem) <= 195
    assert all(ch not in stem for ch in ':/\\*?"<>|')
    assert "[ytabc123]" in stem


def test_probe_audio_duration_pure_python_wav_and_mp4(tmp_path: Path) -> None:
    wav_path = tmp_path / "tone.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(b"\x00\x00" * 16000)  # 2.0s

    mp4_path = tmp_path / "fake.m4a"
    # Minimal ftyp + moov -> mvhd (version 0: timescale=1000, duration=4500 => 4.5s)
    mvhd_body = bytearray(100)
    struct.pack_into(">II", mvhd_body, 12, 1000, 4500)
    mvhd_box = struct.pack(">I4s", 8 + len(mvhd_body), b"mvhd") + bytes(mvhd_body)
    moov_box = struct.pack(">I4s", 8 + len(mvhd_box), b"moov") + mvhd_box
    ftyp_box = struct.pack(">I4s", 8, b"ftyp")
    mp4_path.write_bytes(ftyp_box + moov_box)

    with patch("subprocess.run", side_effect=AssertionError("should not spawn ffmpeg")):
        assert probe_audio_duration(wav_path) == pytest.approx(2.0, abs=0.01)
        assert probe_audio_duration(mp4_path) == pytest.approx(4.5, abs=0.01)


def test_download_manager_cancel_and_retry(tmp_path: Path) -> None:
    t1 = Track(id="t1", title="First", artist="A", duration=100, source="YT", webpage_url="http://1")
    t2 = Track(id="t2", title="Second", artist="A", duration=100, source="YT", webpage_url="http://2")

    class FakeWorker:
        def __init__(self) -> None:
            self.pending: list[tuple] = []

        def submit(self, coro, callback=None):
            fut: Future = Future()
            self.pending.append((coro, callback, fut))
            return fut

        def finish_next(self, exc: Exception | None = None, result: Path | None = None) -> None:
            coro, callback, fut = self.pending.pop(0)
            coro.close()
            if exc is not None:
                fut.set_exception(exc)
            else:
                fut.set_result(result or (tmp_path / "out.mp3"))
            if callback:
                callback(fut)

    class FakeService:
        async def download(self, url, progress_callback, track=None, cancel_event=None):
            return tmp_path / "out.mp3"

    worker = FakeWorker()
    mgr = DownloadManager(lambda: FakeService(), worker, max_concurrent=1)

    mgr.enqueue(t1)
    mgr.enqueue(t2)

    # Cancel queued t2
    assert mgr.cancel("t2") is True
    assert mgr.get_task("t2").status == DownloadStatus.CANCELLED

    # Retry cancelled t2
    retried = mgr.retry("t2")
    assert retried is not None
    assert retried.status == DownloadStatus.QUEUED

    # Cancel active t1
    assert mgr.cancel("t1") is True
    worker.finish_next(exc=DownloadCancelledError("cancelled"))
    assert mgr.get_task("t1").status == DownloadStatus.CANCELLED
    # t2 should now have started automatically
    assert mgr.get_task("t2").status == DownloadStatus.DOWNLOADING
    worker.finish_next(result=tmp_path / "t2.mp3")
    assert mgr.get_task("t2").status == DownloadStatus.COMPLETED


def test_prefetch_passes_expected_duration() -> None:
    queue = PlaybackQueue()
    t1 = Track(id="1", title="One", artist="A", duration=120, source="YT", webpage_url="http://1")
    t2 = Track(id="2", title="Two", artist="A", duration=245, source="YT", webpage_url="http://2")
    queue.add(t1)
    queue.add(t2)
    queue.advance()

    extractor = StreamExtractor()
    cache_mgr = MagicMock()
    cache_mgr.get_cached_audio.return_value = None

    class ImmediateWorker:
        def submit(self, coro, callback=None):
            coro.close()
            fut: Future = Future()
            fut.set_result(AudioStream(url="https://cdn.example/audio.m4a", headers={"User-Agent": "UA"}))
            if callback:
                callback(fut)
            return fut

    prefetch = PrefetchManager(queue, extractor, ImmediateWorker(), cache_mgr)
    prefetch.check_prefetch()

    cache_mgr.cache_stream_in_background.assert_called_once_with(
        "2", "https://cdn.example/audio.m4a", {"User-Agent": "UA"}, expected_duration=245.0
    )


def test_lyrics_service_lru_eviction() -> None:
    svc = LyricsService(max_cache_size=2)
    svc._fetch_sync = lambda t: LyricsData(synced=[], plain=f"lyrics-{t.id}")  # type: ignore[method-assign]

    async def run() -> None:
        t1 = Track(id="1", title="1", artist="A", duration=60, source="YT", webpage_url="u1")
        t2 = Track(id="2", title="2", artist="A", duration=60, source="YT", webpage_url="u2")
        t3 = Track(id="3", title="3", artist="A", duration=60, source="YT", webpage_url="u3")
        await svc.get_lyrics(t1)
        await svc.get_lyrics(t2)
        await svc.get_lyrics(t1)  # refresh t1
        await svc.get_lyrics(t3)  # evicts t2

    asyncio.run(run())
    assert "1" in svc._cache
    assert "3" in svc._cache
    assert "2" not in svc._cache


def test_player_seek_force_bypasses_throttle() -> None:
    with patch("mpv.MPV"):
        player = AudioPlayer()
        player.seek_absolute(10.0)
        player.seek_absolute(20.0)  # throttled
        assert player._mpv.seek.call_count == 1
        player.seek_absolute(25.0, force=True)
        assert player._mpv.seek.call_count == 2
        player._mpv.seek.assert_called_with(25.0, reference="absolute")


def test_config_cache_max_mb_persistence_and_clamping(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MMP_CONFIG_DIR", str(tmp_path))
    cfg = AppConfig(download_dir=tmp_path / "dl", cache_max_mb=512)
    cfg.save()
    loaded = AppConfig.load()
    assert loaded.cache_max_mb == 512

    # Out-of-bounds value gets clamped
    (tmp_path / "settings.json").write_text('{"cache_max_mb": 10}', encoding="utf-8")
    clamped = AppConfig.load()
    assert clamped.cache_max_mb == 128


def test_retry_playback_does_not_duplicate_play_history() -> None:
    app = MagicMock(spec=MagicMusicPlayerApp)
    app._pending_restore_position = 42.0
    app.play_generation = 1
    app.active_page = "search"
    app.config_model = SimpleNamespace(enable_stream_cache=False)
    app.library = MagicMock()
    app.library_view = MagicMock()
    app.player = MagicMock()
    app.play_button = MagicMock()
    app.player_bar = MagicMock()
    app.prefetch_manager = MagicMock()
    app._glyph_or = lambda g: g

    track = Track(id="r1", title="Retry Song", artist="A", duration=180, source="YT", webpage_url="http://r1")

    MagicMusicPlayerApp._start_playing_stream(app, "http://stream", {}, track, is_retry=True)
    app.library.record_play.assert_not_called()

    MagicMusicPlayerApp._start_playing_stream(app, "http://stream", {}, track, is_retry=False)
    app.library.record_play.assert_called_once_with(track)


def test_stale_player_events_ignored_across_play_generations() -> None:
    app = MagicMock(spec=MagicMusicPlayerApp)
    app.play_generation = 2
    app.current_track = Track(id="new", title="New", artist="A", duration=180, source="YT", webpage_url="http://new")
    app.queue = MagicMock()

    # Stale finish & error events from generation 1 must be ignored
    MagicMusicPlayerApp._on_track_finished(app, generation=1)
    app.queue.advance.assert_not_called()

    MagicMusicPlayerApp._on_track_playback_error(app, "drop", generation=1)
    app._begin_playback.assert_not_called()


def test_play_local_file_marks_player_not_remote(tmp_path: Path) -> None:
    audio_file = tmp_path / "local.mp3"
    audio_file.write_bytes(b"\x00" * 16)

    app = MagicMock(spec=MagicMusicPlayerApp)
    app.current_track = None
    app.play_generation = 0
    app.player = MagicMock()
    app.player_bar = MagicMock()
    app.play_button = MagicMock()
    app.track_title_label = MagicMock()
    app.track_artist_label = MagicMock()
    app.download_current_button = MagicMock()
    app.heart_current_button = MagicMock()
    app._glyph_or = lambda g: g

    MagicMusicPlayerApp._play_local_file(app, str(audio_file))
    app.player.play.assert_called_once_with(str(audio_file), is_local_file=True)


def test_cache_stream_background_handles_200_retry_and_early_eof(tmp_path: Path) -> None:
    from mmp.cache_manager import AudioCacheManager

    cache_mgr = AudioCacheManager(cache_dir=tmp_path / "cache")
    payload = b"A" * 12000

    # 1. Early partial EOF on first attempt (status 206/200), then server ignores Range and returns 200 OK with full payload
    call_idx = 0

    class FakeResponse:
        def __init__(self, data: bytes, status: int, headers: dict[str, str]) -> None:
            self._data = data
            self._offset = 0
            self.status = status
            self.headers = headers

        def read(self, n: int = -1) -> bytes:
            if self._offset >= len(self._data):
                return b""
            chunk = self._data[self._offset : self._offset + n] if n > 0 else self._data[self._offset :]
            self._offset += len(chunk)
            return chunk

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=20.0):
        nonlocal call_idx
        call_idx += 1
        if call_idx == 1:
            return FakeResponse(payload[:2000], 200, {"Content-Length": str(len(payload))})
        return FakeResponse(payload, 200, {"Content-Length": str(len(payload))})

    done = threading.Event()
    saved_paths: list[Path] = []
    with patch("urllib.request.urlopen", side_effect=fake_urlopen), patch("time.sleep"):
        t = cache_mgr.cache_stream_in_background(
            "range_fallback",
            "https://cdn.example/audio.m4a",
            on_complete=lambda p: (saved_paths.append(p), done.set()),
        )
        assert t is not None
        assert done.wait(timeout=5.0)

    assert len(saved_paths) == 1
    assert saved_paths[0].read_bytes() == payload  # Must NOT be 14000 bytes!


def test_cache_stream_background_terminates_on_repeated_early_eof(tmp_path: Path) -> None:
    from mmp.cache_manager import AudioCacheManager

    cache_mgr = AudioCacheManager(cache_dir=tmp_path / "cache")

    class ShortResponse:
        status = 206
        headers = {"Content-Range": "bytes 0-99/100000"}

        def __init__(self) -> None:
            self._sent = False

        def read(self, n: int = -1) -> bytes:
            if self._sent:
                return b""
            self._sent = True
            return b"X" * 100

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    calls = 0

    def fake_urlopen(req, timeout=20.0):
        nonlocal calls
        calls += 1
        return ShortResponse()

    with patch("urllib.request.urlopen", side_effect=fake_urlopen), patch("time.sleep"):
        t = cache_mgr.cache_stream_in_background("short_eof", "https://cdn.example/short.m4a")
        assert t is not None
        t.join(timeout=5.0)
        assert not t.is_alive()

    assert calls == 5
    assert cache_mgr.get_cached_audio("short_eof") is None


def test_async_worker_submit_after_stop_closes_coro() -> None:
    from mmp.async_bridge import AsyncWorker

    worker = AsyncWorker()
    worker.stop()

    async def dummy() -> int:
        return 1

    coro = dummy()
    fut = worker.submit(coro)
    assert fut.cancelled()


def test_download_service_handles_none_extract_info_and_late_cancel(tmp_path: Path) -> None:
    from mmp.downloader import DownloadService

    service = DownloadService(output_dir=tmp_path / "dl")
    with patch("mmp.downloader.YoutubeDL") as mock_ydl:
        mock_ydl.return_value.__enter__.return_value.extract_info.return_value = None
        res = service._download_sync("https://example.test/1", lambda _p: None)
        assert res == tmp_path / "dl"

    cancel_ev = threading.Event()

    def set_cancel(*_args, **_kwargs):
        cancel_ev.set()
        return {"duration": 10}

    with patch("mmp.downloader.YoutubeDL") as mock_ydl:
        mock_ydl.return_value.__enter__.return_value.extract_info.side_effect = set_cancel
        with pytest.raises(DownloadCancelledError):
            service._download_sync("https://example.test/2", lambda _p: None, cancel_event=cancel_ev)
