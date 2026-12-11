from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

from mmp.models import Track
from mmp.player import AudioPlayer
from mmp.downloader import probe_audio_duration, DownloadService, DownloadProgress
from mmp.cache_manager import AudioCacheManager
from mmp.config import PROJECT_ROOT


def test_player_detects_premature_eof_as_error() -> None:
    ended = []
    errors = []

    with patch("mpv.MPV"):
        player = AudioPlayer(
            on_track_end=lambda: ended.append(True),
            on_track_error=lambda err: errors.append(err),
        )

        player._is_remote = True
        player._expected_duration = 200.0
        player._last_duration = 200.0
        player._last_position = 3.5  # Only 3.5 seconds in!

        mock_event = MagicMock()
        mock_event.data.reason = 0
        mock_event.data.error = ""
        player._on_mpv_end_file(mock_event)

        # Should NOT have called on_track_end!
        assert len(ended) == 0
        # Should HAVE called on_track_error!
        assert len(errors) == 1
        assert "prematurely" in errors[0].lower()


def test_player_accepts_legitimate_eof_at_track_end() -> None:
    ended = []
    errors = []

    with patch("mpv.MPV"):
        player = AudioPlayer(
            on_track_end=lambda: ended.append(True),
            on_track_error=lambda err: errors.append(err),
        )

        player._is_remote = True
        player._expected_duration = 200.0
        player._last_duration = 200.0
        player._last_position = 198.5  # Reached end!

        mock_event = MagicMock()
        mock_event.data.reason = 0
        mock_event.data.error = ""
        player._on_mpv_end_file(mock_event)

        # Should have called on_track_end cleanly!
        assert len(ended) == 1
        assert len(errors) == 0


def test_player_local_track_premature_eof_not_treated_as_error() -> None:
    """Local audio files are not remote streams and should never trigger network stream drop error."""
    ended = []
    errors = []

    with patch("mpv.MPV"):
        player = AudioPlayer(
            on_track_end=lambda: ended.append(True),
            on_track_error=lambda err: errors.append(err),
        )

        player._is_remote = False  # Local file
        player._expected_duration = 200.0
        player._last_duration = 200.0
        player._last_position = 5.0  # Even if shorter than metadata duration

        mock_event = MagicMock()
        mock_event.data.reason = 0
        mock_event.data.error = ""
        player._on_mpv_end_file(mock_event)

        assert len(ended) == 1
        assert len(errors) == 0


def test_app_saves_position_on_stream_cutoff() -> None:
    from mmp.controller import MMPController

    ctrl = MagicMock(spec=MMPController)
    ctrl._is_closed = False
    ctrl.current_track = Track(
        id="test_id",
        title="Test Song",
        artist="Artist",
        duration=180,
        source="YouTube",
        webpage_url="https://youtube.com/watch?v=123",
    )
    ctrl._track_retry_count = 0
    ctrl._track_last_retry_pos = -1.0
    ctrl.config_model = MagicMock()
    ctrl.config_model.stream_retries = 3
    ctrl.player = MagicMock()
    ctrl.player._last_position = 42.0
    ctrl.stream_extractor = MagicMock()
    ctrl.cache_manager = MagicMock()

    MMPController._on_player_track_error(ctrl, "Stream connection dropped prematurely")

    assert ctrl._pending_restore_position == 42.0
    ctrl._begin_playback.assert_called_once_with(ctrl.current_track, is_retry=True)


def test_app_resumes_on_subsequent_stream_drop_after_progress() -> None:
    from mmp.controller import MMPController

    ctrl = MagicMock(spec=MMPController)
    ctrl._is_closed = False
    ctrl.current_track = Track(
        id="test_id_long",
        title="Amal Dunqul Poem",
        artist="Amal Dunqul",
        duration=332,
        source="YouTube",
        webpage_url="https://youtube.com/watch?v=poem",
    )
    ctrl._track_retry_count = 0
    ctrl._track_last_retry_pos = -1.0
    ctrl.config_model = MagicMock()
    ctrl.config_model.stream_retries = 3
    ctrl.player = MagicMock()
    ctrl.stream_extractor = MagicMock()
    ctrl.cache_manager = MagicMock()

    ctrl.player._last_position = 79.6
    MMPController._on_player_track_error(ctrl, "Stream connection dropped prematurely")
    assert ctrl._pending_restore_position == 79.6
    assert ctrl._track_retry_count == 1
    assert ctrl._track_last_retry_pos == 79.6
    ctrl._begin_playback.assert_called_with(ctrl.current_track, is_retry=True)

    ctrl.player._last_position = 219.4
    MMPController._on_player_track_error(ctrl, "Stream connection dropped prematurely")
    assert ctrl._pending_restore_position == 219.4
    assert ctrl._track_retry_count == 1
    assert ctrl._track_last_retry_pos == 219.4
    assert ctrl._begin_playback.call_count == 2


def test_app_caps_retries_at_same_stall_position() -> None:
    from mmp.controller import MMPController

    ctrl = MagicMock(spec=MMPController)
    ctrl._is_closed = False
    ctrl.current_track = Track(
        id="stuck_track",
        title="Stuck Song",
        artist="Artist",
        duration=200,
        source="YouTube",
        webpage_url="https://youtube.com/watch?v=stuck",
    )
    ctrl._track_retry_count = 0
    ctrl._track_last_retry_pos = -1.0
    ctrl.current_stream_url = "http://stream"
    ctrl.config_model = MagicMock()
    ctrl.config_model.stream_retries = 3
    ctrl.player = MagicMock()
    ctrl.player._last_position = 10.0
    ctrl.stream_extractor = MagicMock()
    ctrl.cache_manager = MagicMock()

    MMPController._on_player_track_error(ctrl, "error")
    assert ctrl._track_retry_count == 1
    MMPController._on_player_track_error(ctrl, "error")
    assert ctrl._track_retry_count == 2
    MMPController._on_player_track_error(ctrl, "error")
    assert ctrl._track_retry_count == 3

    MMPController._on_player_track_error(ctrl, "error")
    assert ctrl.current_stream_url is None
    assert ctrl.playback_status == "error"
    ctrl.toast.assert_called_with("Playback error. Press Play to retry.", "error")
    assert ctrl._begin_playback.call_count == 3


def test_app_toggle_pause_resumes_when_player_is_idle() -> None:
    from mmp.controller import MMPController

    ctrl = MagicMock(spec=MMPController)
    ctrl.current_track = Track(
        id="paused_track",
        title="Paused Track",
        artist="Artist",
        duration=150,
        source="YouTube",
        webpage_url="https://youtube.com/watch?v=paused",
    )
    ctrl.current_stream_url = "http://old_stream"
    ctrl.player = MagicMock()
    ctrl.player._last_position = 88.0
    ctrl.player.is_idle.return_value = True
    ctrl.stream_extractor = MagicMock()

    MMPController.toggle_pause(ctrl)

    assert ctrl._pending_restore_position == 88.0
    ctrl.stream_extractor.invalidate_stream.assert_called_once_with(ctrl.current_track.webpage_url)
    ctrl._begin_playback.assert_called_once_with(ctrl.current_track, is_retry=True)


def test_downloader_probes_duration_accurately(tmp_path: Path) -> None:
    bundled_ffmpeg = PROJECT_ROOT / "tools" / "ffmpeg" / "ffmpeg.exe"
    ffmpeg_cmd = str(bundled_ffmpeg) if bundled_ffmpeg.exists() else "ffmpeg"

    test_audio = tmp_path / "sine.mp3"
    subprocess.run(
        [ffmpeg_cmd, "-f", "lavfi", "-i", "sine=d=3", "-y", str(test_audio)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )

    dur = probe_audio_duration(test_audio)
    assert dur is not None
    assert 2.8 <= dur <= 3.2


def test_downloader_bypasses_truncated_cache(tmp_path: Path) -> None:
    bundled_ffmpeg = PROJECT_ROOT / "tools" / "ffmpeg" / "ffmpeg.exe"
    ffmpeg_cmd = str(bundled_ffmpeg) if bundled_ffmpeg.exists() else "ffmpeg"

    # Create a truncated cache audio file of 2 seconds
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    cache_manager = AudioCacheManager(cache_dir=cache_dir)

    test_cached = tmp_path / "short.m4a"
    subprocess.run(
        [ffmpeg_cmd, "-f", "lavfi", "-i", "sine=d=2", "-y", str(test_cached)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    cache_manager.put_file("song123", test_cached)

    output_dir = tmp_path / "downloads"
    output_dir.mkdir(parents=True)
    service = DownloadService(output_dir=output_dir, cache_manager=cache_manager)

    # Track says duration is 300 seconds (5 minutes!)
    track = Track(
        id="song123",
        title="Five Minute Song",
        artist="Artist",
        duration=300,
        source="YouTube",
        webpage_url="https://youtube.com/watch?v=123",
    )

    # When _download_sync runs with truncated cache:
    # It must detect the truncation, remove it from cache, and NOT return truncated conversion
    with patch("mmp.downloader.YoutubeDL") as mock_ydl:
        mock_ydl_inst = MagicMock()
        mock_ydl.return_value.__enter__.return_value = mock_ydl_inst
        mock_ydl_inst.extract_info.return_value = {}

        service._download_sync(
            "https://youtube.com/watch?v=123",
            lambda p: None,
            track=track,
        )

        # Truncated cache must have been invalidated and deleted!
        assert cache_manager.get_cached_audio("song123") is None
        # YoutubeDL must have been invoked as fallback
        mock_ydl_inst.extract_info.assert_called_once()


def test_controller_sets_error_state_on_terminal_error() -> None:
    from mmp.controller import MMPController

    ctrl = MagicMock(spec=MMPController)
    ctrl._is_closed = False
    ctrl.current_track = Track(
        id="error_track",
        title="Error Song",
        artist="Artist",
        duration=200,
        source="YouTube",
        webpage_url="https://youtube.com/watch?v=err",
    )
    ctrl._track_retry_count = 3
    ctrl._track_last_retry_pos = 10.0
    ctrl.config_model = MagicMock()
    ctrl.config_model.stream_retries = 3
    ctrl.player = MagicMock()
    ctrl.player._last_position = 10.0

    MMPController._on_player_track_error(ctrl, "Network error")

    assert ctrl.playback_status == "error"
    ctrl._emit_playback_state.assert_called_once()


def test_toggle_pause_clears_stale_stream_cache_when_idle() -> None:
    from mmp.controller import MMPController

    ctrl = MagicMock(spec=MMPController)
    ctrl.current_track = Track(
        id="idle_track",
        title="Idle Song",
        artist="Artist",
        duration=180,
        source="YouTube",
        webpage_url="https://youtube.com/watch?v=idle",
    )
    ctrl.current_stream_url = "http://stale_url"
    ctrl.player = MagicMock()
    ctrl.player._last_position = 45.0
    ctrl.player.is_idle.return_value = True
    ctrl.stream_extractor = MagicMock()

    MMPController.toggle_pause(ctrl)

    ctrl.stream_extractor.invalidate_stream.assert_called_once_with("https://youtube.com/watch?v=idle")
    assert ctrl._pending_restore_position == 45.0
    ctrl._begin_playback.assert_called_once_with(ctrl.current_track, is_retry=True)


def test_cached_stream_guarded_against_premature_eof_in_player() -> None:
    ended = []
    errors = []

    with patch("mpv.MPV"):
        player = AudioPlayer(
            on_track_end=lambda: ended.append(True),
            on_track_error=lambda err: errors.append(err),
        )

        # Cached file playing from local cache dir, NOT user's local music folder
        player.play("C:/app/cache/abc.m4a", start_pos=0.0, expected_duration=300.0, is_local_file=False)
        assert player._is_remote is True

        player._last_position = 45.0  # Cut off at 45 seconds of 300s!
        mock_event = MagicMock()
        mock_event.data.reason = 0  # EOF
        mock_event.data.error = ""
        player._on_mpv_end_file(mock_event)

        assert len(ended) == 0
        assert len(errors) == 1
        assert "prematurely" in errors[0].lower()


def test_on_track_finished_evicts_truncated_cache_on_premature_finish() -> None:
    from mmp.controller import MMPController

    ctrl = MagicMock(spec=MMPController)
    ctrl._is_closed = False
    ctrl.current_track = Track(
        id="yt:truncated_cached",
        title="Poem Track",
        artist="Poet",
        duration=300,
        source="YouTube",
        webpage_url="https://youtube.com/watch?v=poem",
    )
    ctrl.current_stream_url = "C:/app/cache/poem.m4a"
    ctrl.player = MagicMock()
    ctrl.player._last_position = 45.0
    ctrl.cache_manager = MagicMock()
    ctrl._sleep_timer_end_of_track = False

    MMPController._on_player_track_end(ctrl)

    ctrl.cache_manager.remove_cached_audio.assert_called_once_with("yt:truncated_cached")
    ctrl._on_player_track_error.assert_called_once_with("Stream connection dropped prematurely")


def test_get_cached_audio_auto_evicts_truncated_cache(tmp_path: Path) -> None:
    bundled_ffmpeg = PROJECT_ROOT / "tools" / "ffmpeg" / "ffmpeg.exe"
    ffmpeg_cmd = str(bundled_ffmpeg) if bundled_ffmpeg.exists() else "ffmpeg"

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    cache_manager = AudioCacheManager(cache_dir=cache_dir)

    # Put a 2-second audio file in cache
    test_file = tmp_path / "short_2s.m4a"
    subprocess.run(
        [ffmpeg_cmd, "-f", "lavfi", "-i", "sine=d=2", "-y", str(test_file)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    cache_manager.put_file("track_long", test_file)

    # If queried with expected_duration=300s, it must detect truncation, delete the file, and return None!
    res = cache_manager.get_cached_audio("track_long", expected_duration=300.0)
    assert res is None
    # Disk file must be deleted!
    assert cache_manager.get_cached_audio("track_long") is None


def test_downloader_bypasses_cache_when_duration_is_unknown(tmp_path: Path) -> None:
    bundled_ffmpeg = PROJECT_ROOT / "tools" / "ffmpeg" / "ffmpeg.exe"
    ffmpeg_cmd = str(bundled_ffmpeg) if bundled_ffmpeg.exists() else "ffmpeg"

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True)
    cache_manager = AudioCacheManager(cache_dir=cache_dir)

    test_cached = tmp_path / "short_unknown.m4a"
    subprocess.run(
        [ffmpeg_cmd, "-f", "lavfi", "-i", "sine=d=2", "-y", str(test_cached)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    cache_manager.put_file("unknown_dur_track", test_cached)

    output_dir = tmp_path / "downloads"
    output_dir.mkdir(parents=True)
    service = DownloadService(output_dir=output_dir, cache_manager=cache_manager)

    # Track has duration=None (unknown!)
    track = Track(
        id="unknown_dur_track",
        title="Unknown Duration Song",
        artist="Artist",
        duration=None,
        source="YouTube",
        webpage_url="https://youtube.com/watch?v=unk",
    )

    with patch("mmp.downloader.YoutubeDL") as mock_ydl:
        mock_ydl_inst = MagicMock()
        mock_ydl.return_value.__enter__.return_value = mock_ydl_inst
        mock_ydl_inst.extract_info.return_value = {"duration": 300}

        service._download_sync(
            "https://youtube.com/watch?v=unk",
            lambda p: None,
            track=track,
        )

        # Must NOT use unverified cache, must invoke YoutubeDL!
        mock_ydl_inst.extract_info.assert_called_once()

