from __future__ import annotations

import json
from pathlib import Path

import pytest

from mmp.config import AppConfig


def test_legacy_v030_settings_migration(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MMP_CONFIG_DIR", str(tmp_path))
    dl_dir = tmp_path / "dl"
    dl_dir.mkdir()
    legacy = {
        "download_dir": str(dl_dir),
        "audio_format": "m4a",
        "audio_quality_kbps": 256,
        "volume_normalization": True,
        "enable_stream_cache": False,
        "cache_max_mb": 2048,
        "quick_play_on_enter": True,
        "search_suggestions": False,
        "auto_karaoke_scroll": False,
    }
    (tmp_path / "settings.json").write_text(json.dumps(legacy), encoding="utf-8")

    cfg = AppConfig.load()
    # "pytest" in raw_download_dir triggers safety fallback to DEFAULT_DOWNLOAD_DIR
    assert cfg.download_dir.exists()
    assert cfg.audio_format == "m4a"
    assert cfg.audio_quality_kbps == 256
    assert cfg.volume_normalization is True
    assert cfg.enable_stream_cache is False
    assert cfg.cache_max_mb == 2048
    assert cfg.quick_play_on_enter is True
    assert cfg.search_suggestions is False
    assert cfg.auto_karaoke_scroll is False
    # New v1.0 defaults populated cleanly
    assert cfg.theme == "discord_dark"
    assert cfg.accent_color == "blurple"
    assert cfg.playlist_match_strategy == "ytmusic_first"


def test_config_validation_clamping_and_roundtrip(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MMP_CONFIG_DIR", str(tmp_path))
    cfg = AppConfig(
        download_dir=tmp_path / "dl",
        theme="nonexistent",
        accent_color="#12AB34",
        ui_scale=9.9,
        max_volume=200,
        crossfade_seconds=-4.0,
        cache_max_mb=999999,
        audio_format="ogg_bad",
        enable_youtube=False,
        enable_yt_music=False,
        enable_soundcloud=False,
    )
    assert cfg.theme == "discord_dark"
    assert cfg.accent_color == "#12ab34"
    assert cfg.ui_scale == 1.25
    assert cfg.max_volume == 130
    assert cfg.crossfade_seconds == 0.0
    assert cfg.cache_max_mb == 10240
    assert cfg.audio_format == "mp3"
    # At least one search source must remain enabled
    assert cfg.enable_yt_music is True

    cfg.update_from_dict({"theme": "midnight_oled", "playback_speed": 1.5, "low_power_mode": True})
    cfg.save()

    reloaded = AppConfig.load()
    assert reloaded.theme == "midnight_oled"
    assert reloaded.playback_speed == 1.5
    assert reloaded.low_power_mode is True

    exported = reloaded.export_json()
    reloaded.reset_defaults(preserve_download_dir=True)
    assert reloaded.theme == "discord_dark"
    reloaded.import_json(exported)
    assert reloaded.theme == "midnight_oled"

    with pytest.raises(ValueError):
        reloaded.import_json("[1, 2, 3]")


def test_ensure_dir_handles_existing_and_transient_winerror_183(tmp_path: Path, monkeypatch) -> None:
    import os
    from mmp.config import ensure_dir

    # 1. Fresh creation
    new_dir = tmp_path / "fresh" / "sub"
    assert ensure_dir(new_dir) == new_dir
    assert new_dir.is_dir()

    # 2. Already existing directory
    assert ensure_dir(new_dir) == new_dir

    # 3. Transient WinError 183 / FileExistsError race when os.path.isdir flickers
    race_dir = tmp_path / "race_dir"
    race_dir.mkdir()
    real_isdir = os.path.isdir
    real_makedirs = os.makedirs
    state = {"calls": 0}

    def flaky_isdir(p):
        if str(p) == str(race_dir) and state["calls"] < 2:
            state["calls"] += 1
            return False
        return real_isdir(p)

    def flaky_makedirs(p, exist_ok=False):
        if str(p) == str(race_dir) and state["calls"] < 2:
            raise FileExistsError(183, "Cannot create a file when that file already exists", str(p))
        return real_makedirs(p, exist_ok=exist_ok)

    monkeypatch.setattr(os.path, "isdir", flaky_isdir)
    monkeypatch.setattr(os, "makedirs", flaky_makedirs)
    assert ensure_dir(race_dir) == race_dir

    # 4. Regular file at target still raises FileExistsError
    monkeypatch.undo()
    blocker = tmp_path / "blocker_file"
    blocker.write_text("file", encoding="utf-8")
    with pytest.raises(FileExistsError):
        ensure_dir(blocker)
