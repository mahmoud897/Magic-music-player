from __future__ import annotations

import json
import os
import re
import sys
import time
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any


def ensure_dir(path: Path | str) -> Path:
    """Create directory safely, tolerating transient Windows WinError 183 / AV locks."""
    target = Path(path)
    target_str = str(target)
    if os.path.isdir(target_str):
        return target
    last_exc: OSError | None = None
    for attempt in range(4):
        try:
            os.makedirs(target_str, exist_ok=True)
            return target
        except FileExistsError as exc:
            last_exc = exc
            if os.path.isdir(target_str):
                return target
            if target.is_file():
                raise
            time.sleep(0.05)
        except OSError as exc:
            last_exc = exc
            if os.path.isdir(target_str):
                return target
            time.sleep(0.05)
    if os.path.isdir(target_str) or (isinstance(last_exc, FileExistsError) and not target.is_file()):
        return target
    assert last_exc is not None
    raise last_exc


if getattr(sys, "frozen", False):
    PROJECT_ROOT = Path(sys.executable).resolve().parent
else:
    PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _is_dir_writable(path: Path) -> bool:
    """Return True if we can create/write inside `path` (or its nearest existing parent)."""
    probe_parent = path
    while not probe_parent.exists() and probe_parent != probe_parent.parent:
        probe_parent = probe_parent.parent
    try:
        ensure_dir(path)
        probe = path / ".mmp_write_probe"
        probe.write_text("", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _user_data_fallback_dir() -> Path:
    appdata = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
    if appdata:
        return Path(appdata) / "MagicMusicPlayer"
    return Path.home() / ".magic_music_player"


def _default_downloads_dir() -> Path:
    portable = PROJECT_ROOT / "downloads"
    if not getattr(sys, "frozen", False):
        return portable
    if _is_dir_writable(portable):
        return portable
    music = Path.home() / "Music" / "MagicMusicPlayer"
    return music


def get_app_dir() -> Path:
    env_dir = os.environ.get("MMP_CONFIG_DIR")
    if env_dir:
        return Path(env_dir)
    portable = PROJECT_ROOT / ".mmp_config"
    if not getattr(sys, "frozen", False):
        return portable
    if _is_dir_writable(portable):
        return portable
    return _user_data_fallback_dir()


def get_config_file() -> Path:
    return get_app_dir() / "settings.json"


APP_DIR = get_app_dir()
CONFIG_FILE = get_config_file()
DEFAULT_DOWNLOAD_DIR = _default_downloads_dir()

VALID_THEMES = ("discord_dark", "midnight_oled", "graphite", "light")
VALID_ACCENTS = ("blurple", "refined_blue", "violet", "teal", "emerald", "rose", "amber")
VALID_DENSITIES = ("cozy", "compact")
VALID_RTL_MODES = ("auto", "ltr", "rtl")
VALID_STREAM_QUALITIES = ("best", "high", "medium", "saver")
VALID_SEARCH_SOURCES = ("all", "ytmusic", "youtube", "soundcloud")
VALID_MATCH_STRATEGIES = ("ytmusic_first", "youtube_first", "soundcloud_first", "best_match")
VALID_AUTO_SYNC = ("manual", "on_launch")
VALID_AUDIO_FORMATS = ("mp3", "m4a", "opus", "flac", "wav")
VALID_LYRICS_SIZES = ("sm", "md", "lg", "xl")
VALID_COOKIES_BROWSERS = ("none", "chrome", "edge", "firefox", "brave")

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _clamp_int(val: Any, low: int, high: int, default: int) -> int:
    try:
        return max(low, min(high, int(val)))
    except (TypeError, ValueError):
        return default


def _clamp_float(val: Any, low: float, high: float, default: float, ndigits: int = 2) -> float:
    try:
        f = float(val)
        if f != f:  # NaN
            return default
        return round(max(low, min(high, f)), ndigits)
    except (TypeError, ValueError):
        return default


def _choice(val: Any, allowed: tuple[str, ...], default: str) -> str:
    s = str(val).strip().lower() if val is not None else ""
    return s if s in allowed else default


def _normalize_eq_gains(gains: Any) -> list[float]:
    if not isinstance(gains, (list, tuple)):
        return [0.0] * 10
    result: list[float] = []
    for item in list(gains)[:10]:
        result.append(_clamp_float(item, -12.0, 12.0, 0.0, 1))
    while len(result) < 10:
        result.append(0.0)
    return result


@dataclass(slots=True)
class AppConfig:
    download_dir: Path = field(default_factory=lambda: DEFAULT_DOWNLOAD_DIR)

    # Appearance
    theme: str = "discord_dark"
    accent_color: str = "blurple"
    ui_density: str = "cozy"
    ui_scale: float = 1.0
    rtl_mode: str = "auto"
    reduced_motion: bool = False
    show_thumbnails: bool = True
    show_visualizer: bool = True
    sidebar_collapsed: bool = False

    # Audio & Playback
    audio_device: str = "auto"
    volume_normalization: bool = False
    max_volume: int = 100
    volume_step: int = 5
    playback_speed: float = 1.0
    pitch_correction: bool = True
    crossfade_seconds: float = 0.0
    stream_quality: str = "best"
    readahead_seconds: int = 45
    auto_radio: bool = True
    restore_session: bool = True
    autoplay_on_launch: bool = False
    eq_enabled: bool = True
    eq_preset: str = "Flat"
    eq_gains: list[float] = field(default_factory=lambda: [0.0] * 10)

    # Search & Sources
    enable_youtube: bool = True
    enable_yt_music: bool = True
    enable_soundcloud: bool = True
    search_results_per_source: int = 10
    default_search_source: str = "all"
    search_deduplicate: bool = True
    search_exclude_shorts: bool = True
    search_exclude_live: bool = False
    search_suggestions: bool = True
    quick_play_on_enter: bool = False
    max_recent_searches: int = 12

    # Playlists & Imports
    playlist_match_strategy: str = "ytmusic_first"
    playlist_prefer_studio: bool = True
    playlist_auto_sync: str = "manual"
    spotify_client_id: str = ""
    spotify_client_secret: str = ""

    # Downloads & Storage
    audio_format: str = "mp3"
    audio_quality_kbps: int = 192
    download_filename_template: str = "{artist} - {title}"
    embed_metadata: bool = True
    embed_thumbnail: bool = True
    download_lrc_lyrics: bool = False
    max_concurrent_downloads: int = 2
    enable_stream_cache: bool = True
    cache_max_mb: int = 1024

    # Desktop & Work Mode
    close_to_tray: bool = True
    minimize_to_tray: bool = False
    start_minimized: bool = False
    always_on_top: bool = False
    global_media_keys: bool = True
    boss_key_enabled: bool = True
    boss_key_shortcut: str = "Ctrl+Shift+M"
    low_power_mode: bool = False
    confirm_clear_queue: bool = True
    notifications_enabled: bool = True

    # Lyrics
    auto_karaoke_scroll: bool = True
    lyrics_font_size: str = "md"
    lyrics_show_timestamps: bool = False
    lyrics_offset_ms: int = 0

    # Network & Advanced
    proxy_url: str = ""
    request_timeout_sec: int = 12
    stream_retries: int = 2
    cookies_from_browser: str = "none"
    check_updates_on_launch: bool = True
    dismissed_update_version: str = ""

    def __post_init__(self) -> None:
        self.validate_and_clamp()

    def validate_and_clamp(self) -> None:
        if not isinstance(self.download_dir, Path):
            self.download_dir = Path(str(self.download_dir) or str(DEFAULT_DOWNLOAD_DIR))

        # Appearance
        self.theme = _choice(self.theme, VALID_THEMES, "discord_dark")
        acc = str(self.accent_color or "blurple").strip()
        if acc.lower() in VALID_ACCENTS:
            self.accent_color = acc.lower()
        elif _HEX_COLOR_RE.match(acc):
            self.accent_color = acc.lower()
        else:
            self.accent_color = "blurple"
        self.ui_density = _choice(self.ui_density, VALID_DENSITIES, "cozy")
        self.ui_scale = _clamp_float(self.ui_scale, 0.85, 1.25, 1.0, 2)
        self.rtl_mode = _choice(self.rtl_mode, VALID_RTL_MODES, "auto")
        self.reduced_motion = bool(self.reduced_motion)
        self.show_thumbnails = bool(self.show_thumbnails)
        self.show_visualizer = bool(self.show_visualizer)
        self.sidebar_collapsed = bool(self.sidebar_collapsed)

        # Audio & Playback
        self.audio_device = str(self.audio_device or "auto").strip() or "auto"
        self.volume_normalization = bool(self.volume_normalization)
        self.max_volume = _clamp_int(self.max_volume, 100, 130, 100)
        vol_step = _clamp_int(self.volume_step, 1, 25, 5)
        self.volume_step = vol_step if vol_step in (2, 5, 10) else 5
        self.playback_speed = _clamp_float(self.playback_speed, 0.5, 2.0, 1.0, 2)
        self.pitch_correction = bool(self.pitch_correction)
        self.crossfade_seconds = _clamp_float(self.crossfade_seconds, 0.0, 8.0, 0.0, 1)
        self.stream_quality = _choice(self.stream_quality, VALID_STREAM_QUALITIES, "best")
        self.readahead_seconds = _clamp_int(self.readahead_seconds, 15, 120, 45)
        self.auto_radio = bool(self.auto_radio)
        self.restore_session = bool(self.restore_session)
        self.autoplay_on_launch = bool(self.autoplay_on_launch)
        self.eq_enabled = bool(self.eq_enabled)
        self.eq_preset = str(self.eq_preset or "Flat").strip() or "Flat"
        self.eq_gains = _normalize_eq_gains(self.eq_gains)

        # Search & Sources
        self.enable_youtube = bool(self.enable_youtube)
        self.enable_yt_music = bool(self.enable_yt_music)
        self.enable_soundcloud = bool(self.enable_soundcloud)
        if not (self.enable_youtube or self.enable_yt_music or self.enable_soundcloud):
            self.enable_yt_music = True
        self.search_results_per_source = _clamp_int(self.search_results_per_source, 5, 25, 10)
        self.default_search_source = _choice(self.default_search_source, VALID_SEARCH_SOURCES, "all")
        self.search_deduplicate = bool(self.search_deduplicate)
        self.search_exclude_shorts = bool(self.search_exclude_shorts)
        self.search_exclude_live = bool(self.search_exclude_live)
        self.search_suggestions = bool(self.search_suggestions)
        self.quick_play_on_enter = bool(self.quick_play_on_enter)
        self.max_recent_searches = _clamp_int(self.max_recent_searches, 5, 30, 12)

        # Playlists & Imports
        self.playlist_match_strategy = _choice(self.playlist_match_strategy, VALID_MATCH_STRATEGIES, "ytmusic_first")
        self.playlist_prefer_studio = bool(self.playlist_prefer_studio)
        self.playlist_auto_sync = _choice(self.playlist_auto_sync, VALID_AUTO_SYNC, "manual")
        self.spotify_client_id = str(self.spotify_client_id or "").strip()
        self.spotify_client_secret = str(self.spotify_client_secret or "").strip()

        # Downloads & Storage
        self.audio_format = _choice(self.audio_format, VALID_AUDIO_FORMATS, "mp3")
        q = _clamp_int(self.audio_quality_kbps, 64, 320, 192)
        self.audio_quality_kbps = q if q in (128, 192, 256, 320) else 192
        tpl = str(self.download_filename_template or "{artist} - {title}").strip()
        self.download_filename_template = tpl or "{artist} - {title}"
        self.embed_metadata = bool(self.embed_metadata)
        self.embed_thumbnail = bool(self.embed_thumbnail)
        self.download_lrc_lyrics = bool(self.download_lrc_lyrics)
        self.max_concurrent_downloads = _clamp_int(self.max_concurrent_downloads, 1, 5, 2)
        self.enable_stream_cache = bool(self.enable_stream_cache)
        self.cache_max_mb = _clamp_int(self.cache_max_mb, 128, 10240, 1024)

        # Desktop & Work Mode
        self.close_to_tray = bool(self.close_to_tray)
        self.minimize_to_tray = bool(self.minimize_to_tray)
        self.start_minimized = bool(self.start_minimized)
        self.always_on_top = bool(self.always_on_top)
        self.global_media_keys = bool(self.global_media_keys)
        self.boss_key_enabled = bool(self.boss_key_enabled)
        self.boss_key_shortcut = str(self.boss_key_shortcut or "Ctrl+Shift+M").strip() or "Ctrl+Shift+M"
        self.low_power_mode = bool(self.low_power_mode)
        self.confirm_clear_queue = bool(self.confirm_clear_queue)
        self.notifications_enabled = bool(self.notifications_enabled)

        # Lyrics
        self.auto_karaoke_scroll = bool(self.auto_karaoke_scroll)
        self.lyrics_font_size = _choice(self.lyrics_font_size, VALID_LYRICS_SIZES, "md")
        self.lyrics_show_timestamps = bool(self.lyrics_show_timestamps)
        self.lyrics_offset_ms = _clamp_int(self.lyrics_offset_ms, -3000, 3000, 0)

        # Network & Advanced
        self.proxy_url = str(self.proxy_url or "").strip()
        self.request_timeout_sec = _clamp_int(self.request_timeout_sec, 5, 30, 12)
        self.stream_retries = _clamp_int(self.stream_retries, 1, 5, 2)
        self.cookies_from_browser = _choice(self.cookies_from_browser, VALID_COOKIES_BROWSERS, "none")
        self.check_updates_on_launch = bool(self.check_updates_on_launch)
        self.dismissed_update_version = str(self.dismissed_update_version or "").strip()

    @classmethod
    def from_dict(cls, data: dict[str, Any], default_dir: Path | None = None) -> "AppConfig":
        base_dir = default_dir or DEFAULT_DOWNLOAD_DIR
        raw_download_dir = Path(data.get("download_dir") or base_dir)
        # Only reset pytest temp paths; preserve user-chosen external/custom paths even if unmounted at launch.
        if "pytest" in str(raw_download_dir).lower() and base_dir.exists():
            raw_download_dir = base_dir

        kwargs: dict[str, Any] = {"download_dir": raw_download_dir}
        valid_names = {f.name for f in fields(cls)}
        for key, value in data.items():
            if key == "download_dir" or key not in valid_names:
                continue
            kwargs[key] = value
        return cls(**kwargs)

    @classmethod
    def load(cls) -> "AppConfig":
        default_dir = DEFAULT_DOWNLOAD_DIR
        config_file = get_config_file()
        if not config_file.exists():
            return cls(download_dir=default_dir)

        try:
            data = json.loads(config_file.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return cls(download_dir=default_dir)
        except (OSError, json.JSONDecodeError):
            return cls(download_dir=default_dir)

        return cls.from_dict(data, default_dir=default_dir)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        for f in fields(self):
            val = getattr(self, f.name)
            if isinstance(val, Path):
                payload[f.name] = str(val)
            elif isinstance(val, list):
                payload[f.name] = list(val)
            else:
                payload[f.name] = val
        return payload

    def update_from_dict(self, patch: dict[str, Any]) -> "AppConfig":
        valid_names = {f.name for f in fields(self)}
        for key, value in patch.items():
            if key not in valid_names:
                continue
            if key == "download_dir":
                setattr(self, key, Path(str(value)))
            else:
                setattr(self, key, value)
        self.validate_and_clamp()
        return self

    def reset_defaults(self, preserve_download_dir: bool = True) -> "AppConfig":
        keep_dir = self.download_dir if preserve_download_dir else DEFAULT_DOWNLOAD_DIR
        fresh = AppConfig(download_dir=keep_dir)
        for f in fields(self):
            setattr(self, f.name, getattr(fresh, f.name))
        self.validate_and_clamp()
        return self

    def export_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)

    def import_json(self, raw_json: str) -> "AppConfig":
        data = json.loads(raw_json)
        if not isinstance(data, dict):
            raise ValueError("Settings JSON must be an object.")
        return self.update_from_dict(data)

    def save(self) -> None:
        self.validate_and_clamp()
        app_dir = ensure_dir(get_app_dir())
        config_file = get_config_file()
        tmp_file = config_file.with_suffix(".json.tmp")
        tmp_file.write_text(self.export_json(), encoding="utf-8")
        tmp_file.replace(config_file)

    def ensure_download_dir(self) -> Path:
        try:
            ensure_dir(self.download_dir)
            return self.download_dir
        except OSError:
            fallback = _default_downloads_dir()
            ensure_dir(fallback)
            return fallback
