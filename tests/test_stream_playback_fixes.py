from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from mmp.cache_manager import AudioCacheManager
from mmp.models import Track
from mmp.player import AudioPlayer


def test_audio_player_omits_reconnect_at_eof_for_hls_compatibility() -> None:
    with patch("mpv.MPV") as mock_mpv:
        AudioPlayer()
        kwargs = mock_mpv.call_args.kwargs
        lavf_o = str(kwargs.get("demuxer_lavf_o", ""))
        assert "reconnect_at_eof=1" not in lavf_o
        assert "reconnect=1" in lavf_o


def test_cache_manager_skips_m3u8_url_and_manifest_content_type(tmp_path: Path) -> None:
    cache = AudioCacheManager(cache_dir=tmp_path / "cache")

    # 1. URL ending in .m3u8 must never be downloaded directly as raw .m4a
    t1 = cache.cache_stream_in_background(
        "sc_123",
        "https://playback.media-streaming.soundcloud.cloud/abc/playlist.m3u8?expires=999",
        expected_duration=180.0,
    )
    assert t1 is None
    assert cache.get_cached_audio("sc_123", expected_duration=180.0) is None

    # 2. Manifest Content-Type or #EXTM3U header without .m3u8 URL suffix must be rejected
    class M3u8Response:
        status = 200
        headers = {"Content-Type": "application/vnd.apple.mpegurl", "Content-Length": "12000"}

        def __init__(self) -> None:
            self._done = False

        def read(self, _n: int = -1) -> bytes:
            if self._done:
                return b""
            self._done = True
            return b"#EXTM3U\n#EXT-X-VERSION:7\n" + (b"#EXTINF:10.0,\nhttps://cdn.example/seg.m4s\n" * 300)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    with patch("urllib.request.urlopen", return_value=M3u8Response()):
        t2 = cache.cache_stream_in_background(
            "sc_456",
            "https://cdn.example/stream_no_ext",
            expected_duration=180.0,
        )
        if t2 is not None:
            t2.join(timeout=5.0)
    assert cache.get_cached_audio("sc_456", expected_duration=180.0) is None


def test_cache_manager_rejects_and_evicts_unprobeable_or_extm3u_poisoned_files(tmp_path: Path) -> None:
    cache = AudioCacheManager(cache_dir=tmp_path / "cache")

    # Pre-existing poisoned .m4a file containing an HLS playlist (#EXTM3U)
    poisoned = tmp_path / "poisoned.m4a"
    poisoned.write_bytes(b"#EXTM3U\n#EXT-X-VERSION:7\n" + b"#EXTINF:10.0,\nhttps://cdn.example/0.m4s\n" * 200)
    target = cache.get_cache_target("sc_poison", ext="m4a")
    target.write_bytes(poisoned.read_bytes())

    # Must auto-evict #EXTM3U file even when expected_duration is 0 or >10s
    assert cache.get_cached_audio("sc_poison", expected_duration=0.0) is None
    assert not target.exists()

    # Unprobeable garbage with expected_duration > 10s must also be evicted (not accepted as None)
    garbage = cache.get_cache_target("bad_audio", ext="m4a")
    garbage.write_bytes(b"\x00NOT_VALID_AUDIO_BYTES" * 500)
    with patch("mmp.downloader.probe_audio_duration", return_value=None):
        assert cache.get_cached_audio("bad_audio", expected_duration=240.0) is None
    assert not garbage.exists()

    # Background stream cache with unreadable duration on long track must not commit file
    class CorruptAudioResponse:
        status = 200
        headers = {"Content-Type": "audio/mp4"}

        def __init__(self) -> None:
            self._done = False

        def read(self, _n: int = -1) -> bytes:
            if self._done:
                return b""
            self._done = True
            return b"\x00BADDATA" * 2000

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    done = threading.Event()
    completed_paths: list[Path] = []
    with (
        patch("urllib.request.urlopen", return_value=CorruptAudioResponse()),
        patch("mmp.downloader.probe_audio_duration", return_value=None),
    ):
        t = cache.cache_stream_in_background(
            "bad_bg",
            "https://cdn.example/bad.m4a",
            on_complete=lambda p: (completed_paths.append(p), done.set()),
            expected_duration=200.0,
        )
        assert t is not None
        t.join(timeout=5.0)
    assert completed_paths == []
    assert cache.get_cached_audio("bad_bg") is None


def test_controller_skips_caching_hls_and_stops_player_before_network_extract() -> None:
    from mmp.controller import MMPController

    ctrl = MagicMock(spec=MMPController)
    ctrl.play_generation = 0
    ctrl.current_track = None
    ctrl.config_model = SimpleNamespace(enable_stream_cache=True, crossfade_seconds=0.0)
    ctrl.cache_manager = MagicMock()
    ctrl.cache_manager.get_cached_audio.return_value = None
    ctrl.stream_extractor = MagicMock()
    ctrl.stream_extractor.get_cached_stream.return_value = None
    ctrl.player = MagicMock()
    ctrl.library = MagicMock()
    ctrl.prefetch_manager = MagicMock()
    ctrl.worker = MagicMock()
    ctrl._pending_restore_position = None
    ctrl._pending_restore_track_id = None
    ctrl._is_closed = False
    ctrl._muted = False
    ctrl._volume = 70
    ctrl._desktop_hooks = {}
    ctrl._tick_wake = MagicMock()

    track = Track(
        id="371897264",
        title="SoundCloud Song",
        artist="Artist",
        duration=2448,
        source="SoundCloud",
        webpage_url="https://soundcloud.com/example/song",
    )

    MMPController._continue_playback(ctrl, track, 0, is_retry=False)
    ctrl.player.stop.assert_called_once()

    with patch("mmp.controller.threading.Timer") as mock_timer:
        MMPController._start_playing_stream(
            ctrl,
            "https://playback.media-streaming.soundcloud.cloud/foo/playlist.m3u8?expires=123",
            {"User-Agent": "UA"},
            track,
            is_retry=False,
        )
        mock_timer.assert_not_called()
    ctrl.cache_manager.cache_stream_in_background.assert_not_called()
