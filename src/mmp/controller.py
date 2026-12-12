from __future__ import annotations

import dataclasses
import json
import os
import re
import threading
import time
from concurrent.futures import Future
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .async_bridge import AsyncWorker
from .cache_manager import AudioCacheManager, is_manifest_stream_url
from .config import APP_DIR, PROJECT_ROOT, AppConfig, get_app_dir
from .downloader import (
    DownloadManager,
    DownloadService,
    DownloadStatus,
    DownloadTask,
    build_track_stem,
)
from .library import MusicLibrary
from .local_files import LocalFilesService
from .logging_config import get_logger
from .lyrics import LyricsService
from .models import Track
from .player import EQ_PRESETS, AudioPlayer, normalize_eq_gains
from .playlists import (
    ImportedPlaylist,
    PlaylistImporterService,
    TrackMatchResolver,
    detect_platform_url,
    export_playlist_json,
    export_playlist_m3u8,
    parse_m3u_content,
)
from .prefetch import PrefetchManager
from .queue_manager import PlaybackQueue, RepeatMode
from .search import ProviderSearchStatus, SearchOptions, SearchService, StreamExtractor
from .suggestions import SuggestionService
from .thumbnails import ThumbnailService
from .updater import UpdateCheckerService

logger = get_logger("controller")

DEFAULT_RECENT_SEARCHES_LIMIT = 12


class MMPController:
    """Headless application controller bridging all audio/data services to the WebView UI."""

    def __init__(
        self,
        *,
        config: AppConfig | None = None,
        library: MusicLibrary | None = None,
        player: AudioPlayer | None = None,
        search_service: SearchService | None = None,
        stream_extractor: StreamExtractor | None = None,
    ) -> None:
        self.config_model = config or AppConfig.load()
        self.config_model.ensure_download_dir()
        self.library = library or MusicLibrary(get_app_dir() / "library.db")
        self.cache_manager = AudioCacheManager(
            get_app_dir() / "cache",
            max_size_bytes=self.config_model.cache_max_mb * 1024 * 1024,
            proxy_url=self.config_model.proxy_url,
        )
        self.worker = AsyncWorker()
        self.search_service = search_service or SearchService(
            limit_per_source=self.config_model.search_results_per_source
        )
        self.suggestion_service = SuggestionService(proxy_url=self.config_model.proxy_url)
        self.stream_extractor = stream_extractor or StreamExtractor()
        self.playlist_importer = PlaylistImporterService(
            proxy_url=self.config_model.proxy_url,
            timeout_sec=float(self.config_model.request_timeout_sec),
        )
        self.match_resolver = TrackMatchResolver(self.search_service, self.library)
        self.local_files_service = LocalFilesService()
        self.lyrics_service = LyricsService(
            proxy_url=self.config_model.proxy_url,
            timeout_sec=float(min(8, self.config_model.request_timeout_sec)),
        )
        self.update_checker = UpdateCheckerService(
            current_version=__version__,
            proxy_url=self.config_model.proxy_url,
            timeout_sec=float(min(10, self.config_model.request_timeout_sec)),
        )
        self.latest_update: dict[str, Any] | None = None
        self.thumbnails = ThumbnailService(get_app_dir() / "thumbs")

        self.player = player or AudioPlayer(
            on_track_end=self._dispatch_player_track_end,
            on_track_error=self._dispatch_player_track_error,
        )
        self.queue = PlaybackQueue()
        self.prefetch_manager = PrefetchManager(
            self.queue, self.stream_extractor, self.worker, self.cache_manager
        )
        self.download_manager = DownloadManager(
            service_factory=self._make_download_service,
            worker=self.worker,
            max_concurrent=self.config_model.max_concurrent_downloads,
        )
        self.download_manager.add_listener(self._on_download_task_update)

        self._lock = threading.RLock()
        self._listeners: list[Callable[[str, dict[str, Any]], None]] = []
        self._desktop_hooks: dict[str, Callable[..., Any]] = {}

        # Runtime playback state
        self.current_track: Track | None = None
        self.current_stream_url: str | None = None
        self.playback_status: str = "idle"  # idle | resolving | loading | playing | paused | error
        self.playing_offline: bool = False
        self.play_generation: int = 0
        self._muted: bool = False
        self._volume: int = self._load_int_setting("volume", 70)
        self._pre_mute_volume: int = max(1, self._volume)
        self._pending_restore_position: float | None = None
        self._pending_restore_track_id: str | None = None
        self._track_retry_count: int = 0
        self._track_last_retry_pos: float = -1.0
        self._consecutive_error_count: int = 0
        self._fade_generation: int = 0
        self._last_prefetch_check: tuple[str | None, float] = (None, 0.0)
        self._is_closed: bool = False

        # Sleep / Focus timer
        self._sleep_timer: threading.Timer | None = None
        self._sleep_timer_end_of_track: bool = False
        self._sleep_timer_end_time: float | None = None
        self._sleep_timer_minutes: int | None = None

        # Search state
        self.recent_searches: list[str] = self._load_recent_searches()
        self._search_generation: int = 0
        self.last_search_results: list[Track] = []
        self.last_search_query: str = ""
        self.local_tracks: list[Track] = self.library.get_persisted_local_tracks()

        # Desktop state
        self.mini_player_mode: bool = False
        self.always_on_top: bool = self.config_model.always_on_top

        # Apply saved queue/player settings
        try:
            self.queue.set_repeat(RepeatMode(self.library.get_setting("repeat", "off") or "off"))
        except ValueError:
            self.queue.set_repeat(RepeatMode.OFF)
        self.queue.set_shuffle(self.library.get_setting("shuffle", "0") == "1")
        self._apply_config_to_services()
        self._restore_saved_session()
        self._schedule_startup_tasks()

        # Smart push tick thread (only emits ticks while actively playing)
        self._tick_stop = threading.Event()
        self._tick_wake = threading.Event()
        self._tick_thread = threading.Thread(target=self._tick_loop, name="mmp-tick", daemon=True)
        self._tick_thread.start()

    def _make_download_service(self) -> DownloadService:
        return DownloadService(
            self.config_model.ensure_download_dir(),
            self.config_model.audio_format,
            self.config_model.audio_quality_kbps,
            cache_manager=self.cache_manager,
            filename_template=self.config_model.download_filename_template,
            embed_metadata=self.config_model.embed_metadata,
            embed_thumbnail=self.config_model.embed_thumbnail,
            download_lrc_lyrics=self.config_model.download_lrc_lyrics,
            proxy_url=self.config_model.proxy_url,
            cookies_from_browser=self.config_model.cookies_from_browser,
        )

    def _load_int_setting(self, key: str, default: int) -> int:
        try:
            val = self.library.get_setting(key)
            return int(val) if val is not None else default
        except (TypeError, ValueError):
            return default

    def _load_recent_searches(self) -> list[str]:
        raw = self.library.get_setting("recent_searches")
        if not raw:
            return []
        try:
            items = json.loads(raw)
            if isinstance(items, list):
                cap = self.config_model.max_recent_searches
                return [str(x).strip() for x in items if str(x).strip()][:cap]
        except Exception:
            pass
        return []

    def _save_recent_searches(self) -> None:
        self.library.set_setting("recent_searches", json.dumps(self.recent_searches))

    def _apply_config_to_services(self) -> None:
        cfg = self.config_model
        prev_proxy = getattr(self.stream_extractor, "proxy_url", "")
        prev_cookies = getattr(self.stream_extractor, "cookies_from_browser", "none")

        self.search_service.limit_per_source = cfg.search_results_per_source
        self.search_service.proxy_url = cfg.proxy_url
        self.search_service.timeout_sec = float(cfg.request_timeout_sec)

        self.suggestion_service.proxy_url = cfg.proxy_url

        self.lyrics_service.proxy_url = cfg.proxy_url
        self.lyrics_service.timeout_sec = float(min(8, cfg.request_timeout_sec))

        self.update_checker.proxy_url = cfg.proxy_url
        self.update_checker.timeout_sec = float(min(10, cfg.request_timeout_sec))

        self.stream_extractor.stream_quality = cfg.stream_quality
        self.stream_extractor.proxy_url = cfg.proxy_url
        self.stream_extractor.cookies_from_browser = cfg.cookies_from_browser
        self.stream_extractor.socket_timeout = float(max(8, cfg.request_timeout_sec))
        if prev_proxy != cfg.proxy_url or prev_cookies != cfg.cookies_from_browser:
            self.stream_extractor.clear_cache()

        self.playlist_importer.proxy_url = cfg.proxy_url
        self.playlist_importer.timeout_sec = float(cfg.request_timeout_sec)
        self.playlist_importer.spotify_client_id = cfg.spotify_client_id
        self.playlist_importer.spotify_client_secret = cfg.spotify_client_secret

        self.cache_manager.max_size_bytes = cfg.cache_max_mb * 1024 * 1024
        self.cache_manager.proxy_url = cfg.proxy_url
        self.download_manager.set_max_concurrent(cfg.max_concurrent_downloads)

        if hasattr(self.player, "set_proxy_url"):
            self.player.set_proxy_url(cfg.proxy_url)
        self.player.set_max_volume(cfg.max_volume)
        self.player.set_volume(0 if self._muted else self._volume)
        self.player.set_loop(self.queue.repeat_mode == RepeatMode.ONE)
        self.player.set_volume_normalization(cfg.volume_normalization)
        self.player.set_speed(cfg.playback_speed, cfg.pitch_correction)
        self.player.set_readahead(cfg.readahead_seconds)
        self.player.set_audio_device(cfg.audio_device)
        if cfg.eq_enabled:
            self.player.set_equalizer(cfg.eq_gains)
        else:
            self.player.clear_equalizer()

    def _restore_saved_session(self) -> None:
        if not self.config_model.restore_session:
            return
        session = self.library.load_session()
        if not session:
            return
        raw_tracks = session.get("tracks") or []
        tracks = [Track.from_dict(item) for item in raw_tracks if isinstance(item, dict)]
        if not tracks:
            return
        idx = int(session.get("current_index") or 0)
        restored = self.queue.load_tracks(tracks, current_index=idx, apply_shuffle=False)
        if restored is not None:
            self.current_track = restored
            pos = float(session.get("position") or 0.0)
            if pos > 0:
                self._pending_restore_position = pos
                self._pending_restore_track_id = restored.id
                self.player._last_position = pos

    def _schedule_startup_tasks(self) -> None:
        if self.config_model.autoplay_on_launch and self.current_track is not None:
            def _auto_start() -> None:
                if not self._is_closed and self.playback_status == "idle" and self.current_track is not None:
                    self._begin_playback(self.current_track)

            t_play = threading.Timer(0.5, _auto_start)
            t_play.daemon = True
            t_play.start()

        playlists = self.library.list_playlists()
        to_sync = [
            p
            for p in playlists
            if p.source_url and (self.config_model.playlist_auto_sync == "on_launch" or p.auto_sync)
        ]
        if to_sync:
            def _bg_sync() -> None:
                for pl in to_sync:
                    if self._is_closed:
                        break
                    try:
                        self.sync_playlist(pl.id)
                    except Exception as exc:
                        logger.debug("Auto-sync skipped for %s: %s", pl.name, exc)

            t_sync = threading.Timer(2.0, lambda: threading.Thread(target=_bg_sync, name="mmp-autosync", daemon=True).start())
            t_sync.daemon = True
            t_sync.start()

        if self.config_model.check_updates_on_launch:
            def _bg_update_check() -> None:
                if self._is_closed:
                    return
                try:
                    info = self.update_checker.check_sync(force=False)
                    if self._is_closed:
                        return
                    if (
                        info.update_available
                        and info.latest_version
                        and info.latest_version != self.config_model.dismissed_update_version
                    ):
                        self.latest_update = info.to_dict()
                        self.emit("update_available", self.latest_update)
                except Exception as exc:
                    logger.debug("Startup update check skipped: %s", exc)

            t_upd = threading.Timer(
                3.5,
                lambda: threading.Thread(target=_bg_update_check, name="mmp-update-check", daemon=True).start(),
            )
            t_upd.daemon = True
            t_upd.start()

    def _dispatch_player_track_end(self) -> None:
        """Dispatch mpv end-file callback off libmpv's C event thread."""
        if self._is_closed:
            return
        threading.Thread(target=self._on_player_track_end, name="mmp-eof", daemon=True).start()

    def _dispatch_player_track_error(self, error_msg: str) -> None:
        """Dispatch mpv error callback off libmpv's C event thread."""
        if self._is_closed:
            return
        threading.Thread(target=self._on_player_track_error, args=(error_msg,), name="mmp-err", daemon=True).start()

    def register_desktop_hook(self, name: str, fn: Callable[..., Any]) -> None:
        self._desktop_hooks[name] = fn

    def call_desktop_hook(self, name: str, *args: Any, **kwargs: Any) -> Any:
        fn = self._desktop_hooks.get(name)
        if fn is None:
            return None
        return fn(*args, **kwargs)

    # ---------------- Event Bus ----------------

    def subscribe(self, listener: Callable[[str, dict[str, Any]], None]) -> None:
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def unsubscribe(self, listener: Callable[[str, dict[str, Any]], None]) -> None:
        with self._lock:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def emit(self, event_type: str, payload: dict[str, Any]) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(event_type, payload)
            except Exception as exc:
                logger.debug("Event listener error on %s: %s", event_type, exc)

    def toast(self, message: str, level: str = "info") -> None:
        self.emit("toast", {"message": message, "level": level})

    # ---------------- Tick Loop (0% CPU when paused/idle) ----------------

    def _tick_loop(self) -> None:
        while not self._tick_stop.is_set():
            is_playing = self.playback_status == "playing" and self.current_track is not None
            if not is_playing:
                self._tick_wake.wait(timeout=1.0)
                self._tick_wake.clear()
                continue

            try:
                st = self.player.state()
                tick_payload: dict[str, Any] = {
                    "position": round(st.position, 2),
                    "duration": round(st.duration or float(getattr(self.current_track, "duration", 0) or 0), 2),
                    "paused": st.paused,
                    "volume": st.volume,
                    "status": "paused" if st.paused else "playing",
                }
                if self._sleep_timer_end_time is not None or self._sleep_timer_end_of_track:
                    tick_payload["sleep_timer"] = self.get_sleep_timer_state()
                self.emit("playback_tick", tick_payload)
                if not st.paused and st.duration > 0 and (st.duration - st.position) < 30.0:
                    tid = self.current_track.id if self.current_track else None
                    last_id, last_at = self._last_prefetch_check
                    now = time.monotonic()
                    if tid != last_id or (now - last_at) >= 5.0:
                        self._last_prefetch_check = (tid, now)
                        self.prefetch_manager.check_prefetch()
                        # Also pre-resolve next external track in background if needed
                        next_tr = self.queue.peek_next()
                        if next_tr and next_tr.is_unresolved_external:
                            self.worker.submit(
                                self.match_resolver.resolve_playable(
                                    next_tr,
                                    strategy=self.config_model.playlist_match_strategy,
                                    prefer_studio=self.config_model.playlist_prefer_studio,
                                )
                            )
            except Exception:
                pass
            interval = 0.5 if self.config_model.low_power_mode else 0.25
            self._tick_stop.wait(timeout=interval)

    def _emit_playback_state(self) -> None:
        st = self.player.state()
        dur = st.duration or float(getattr(self.current_track, "duration", 0) or 0)
        pos = self._pending_restore_position if (self._pending_restore_position and self.playback_status in ("idle", "paused")) else st.position
        self.emit(
            "playback_state",
            {
                "track": self.current_track.to_dict() if self.current_track else None,
                "status": self.playback_status,
                "paused": self.playback_status != "playing",
                "position": round(float(pos or 0.0), 2),
                "duration": round(float(dur or 0.0), 2),
                "volume": 0 if self._muted else self._volume,
                "muted": self._muted,
                "repeat": self.queue.repeat_mode.value,
                "shuffle": self.queue.shuffle,
                "speed": self.config_model.playback_speed,
                "is_favorite": self.library.is_favorite(self.current_track.id) if self.current_track else False,
                "playing_offline": self.playing_offline,
                "sleep_timer": self.get_sleep_timer_state(),
            },
        )

    def _emit_queue_state(self) -> None:
        snap = self.queue.snapshot()
        self.emit(
            "queue_updated",
            {
                "tracks": [t.to_dict() for t in snap.tracks],
                "current_index": snap.current_index,
                "repeat": snap.repeat.value,
                "shuffle": snap.shuffle,
            },
        )

    def _emit_library_state(self) -> None:
        self.emit(
            "library_updated",
            {
                "favorite_ids": list(self.library.favorite_ids()),
                "favorites": [t.to_dict() for t in self.library.favorites()],
                "recent": [t.to_dict() for t in self.library.recent_plays(50)],
                "most_played": [t.to_dict() for t in self.library.most_played(50)],
                "playlists": [p.to_dict() for p in self.library.list_playlists()],
            },
        )

    def _emit_history_state(self) -> None:
        """Lightweight history broadcast on track start without triggering full playlist refetches."""
        self.emit(
            "history_updated",
            {
                "recent": [t.to_dict() for t in self.library.recent_plays(50)],
                "most_played": [t.to_dict() for t in self.library.most_played(50)],
            },
        )

    # ---------------- Full State Hydration ----------------

    def get_full_state(self) -> dict[str, Any]:
        st = self.player.state()
        snap = self.queue.snapshot()
        dur = st.duration or float(getattr(self.current_track, "duration", 0) or 0)
        pos = self._pending_restore_position if (self._pending_restore_position and self.playback_status == "idle") else st.position
        return {
            "version": __version__,
            "settings": self.config_model.to_dict(),
            "playback": {
                "track": self.current_track.to_dict() if self.current_track else None,
                "status": self.playback_status,
                "paused": self.playback_status != "playing",
                "position": round(float(pos or 0.0), 2),
                "duration": round(float(dur or 0.0), 2),
                "volume": 0 if self._muted else self._volume,
                "muted": self._muted,
                "repeat": snap.repeat.value,
                "shuffle": snap.shuffle,
                "speed": self.config_model.playback_speed,
                "is_favorite": self.library.is_favorite(self.current_track.id) if self.current_track else False,
                "playing_offline": self.playing_offline,
                "sleep_timer": self.get_sleep_timer_state(),
            },
            "queue": {
                "tracks": [t.to_dict() for t in snap.tracks],
                "current_index": snap.current_index,
                "repeat": snap.repeat.value,
                "shuffle": snap.shuffle,
            },
            "library": {
                "favorite_ids": list(self.library.favorite_ids()),
                "favorites": [t.to_dict() for t in self.library.favorites()],
                "recent": [t.to_dict() for t in self.library.recent_plays(50)],
                "most_played": [t.to_dict() for t in self.library.most_played(50)],
                "playlists": [p.to_dict() for p in self.library.list_playlists()],
            },
            "downloads": self.list_downloads(),
            "recent_searches": list(self.recent_searches),
            "eq": self.get_eq_state(),
            "local_folders": self.library.list_local_folders(),
            "local_tracks": [t.to_dict() for t in self.local_tracks],
            "desktop": {
                "mini_player": self.mini_player_mode,
                "always_on_top": self.always_on_top,
            },
            "update": self.latest_update,
        }

    # ---------------- Search & Suggestions ----------------

    def search(self, query: str, *, refresh: bool = False, options_dict: dict[str, Any] | None = None) -> dict[str, Any]:
        clean = (query or "").strip()
        if not clean:
            return {"results": [], "query": ""}

        # Remember query in recent searches (skip direct URLs)
        if not clean.startswith(("http://", "https://")):
            self.recent_searches = [q for q in self.recent_searches if q.casefold() != clean.casefold()]
            self.recent_searches.insert(0, clean)
            self.recent_searches = self.recent_searches[: self.config_model.max_recent_searches]
            self._save_recent_searches()
            self.emit("recent_searches_updated", {"recent_searches": list(self.recent_searches)})

        # Check if user pasted a Spotify/Deezer/Apple/YT/SC playlist link
        detected = detect_platform_url(clean)
        if detected is not None:
            return {
                "query": clean,
                "detected_playlist": {
                    "platform": detected[0],
                    "kind": detected[1],
                    "url": clean,
                },
                "results": [],
            }

        opts_dict = options_dict or {}
        enabled_sources: list[str] = []
        source_filter = str(opts_dict.get("source") or self.config_model.default_search_source).lower()
        if source_filter == "ytmusic":
            enabled_sources = ["YouTube Music"]
        elif source_filter == "youtube":
            enabled_sources = ["YouTube"]
        elif source_filter == "soundcloud":
            enabled_sources = ["SoundCloud"]
        else:
            if self.config_model.enable_yt_music:
                enabled_sources.append("YouTube Music")
            if self.config_model.enable_youtube:
                enabled_sources.append("YouTube")
            if self.config_model.enable_soundcloud:
                enabled_sources.append("SoundCloud")

        search_opts = SearchOptions(
            sources=tuple(enabled_sources or ["YouTube Music"]),
            search_type=str(opts_dict.get("search_type") or "all"),
            duration_filter=str(opts_dict.get("duration_filter") or "any"),
            sort_by=str(opts_dict.get("sort_by") or "relevance"),
            exclude_shorts=bool(opts_dict.get("exclude_shorts", self.config_model.search_exclude_shorts)),
            exclude_live=bool(opts_dict.get("exclude_live", self.config_model.search_exclude_live)),
            deduplicate=bool(opts_dict.get("deduplicate", self.config_model.search_deduplicate)),
            limit_per_source=self.config_model.search_results_per_source,
            page=max(1, int(opts_dict.get("page") or 1)),
            proxy_url=self.config_model.proxy_url,
            timeout_sec=float(self.config_model.request_timeout_sec),
        )

        with self._lock:
            self._search_generation += 1
            gen = self._search_generation

        self.last_search_query = clean

        def on_partial(tracks: list[Track]) -> None:
            if gen != self._search_generation:
                return
            self.emit(
                "search_partial",
                {"generation": gen, "query": clean, "results": [t.to_dict() for t in tracks]},
            )

        def on_status(status: ProviderSearchStatus) -> None:
            if gen != self._search_generation:
                return
            self.emit(
                "search_provider_status",
                {
                    "generation": gen,
                    "provider": status.provider,
                    "state": status.state,
                    "duration_ms": round(status.duration_seconds * 1000, 1),
                    "count": status.result_count,
                    "error": status.error,
                },
            )

        fut = self.worker.submit(
            self.search_service.search(
                clean,
                refresh=refresh,
                options=search_opts,
                on_partial=on_partial,
                on_provider_status=on_status,
            )
        )
        tracks = fut.result(timeout=max(15, self.config_model.request_timeout_sec + 8))
        self.last_search_results = tracks
        return {"generation": gen, "query": clean, "results": [t.to_dict() for t in tracks]}

    def get_suggestions(self, query: str) -> list[str]:
        if not self.config_model.search_suggestions or len((query or "").strip()) < 2:
            return []
        try:
            fut = self.worker.submit(self.suggestion_service.get_suggestions(query, max_results=6))
            return fut.result(timeout=3.0)
        except Exception:
            return []

    def clear_recent_searches(self) -> None:
        self.recent_searches = []
        self._save_recent_searches()
        self.emit("recent_searches_updated", {"recent_searches": []})

    # ---------------- Playback & Queue Lifecycle ----------------

    def play_track(self, track: Track, *, replace_queue_with: list[Track] | None = None, queue_index: int = 0) -> None:
        if replace_queue_with is not None:
            loaded = self.queue.load_tracks(replace_queue_with, current_index=queue_index, apply_shuffle=True)
            if loaded is not None:
                track = loaded
        else:
            self.queue.play_now(track)
        self._track_retry_count = 0
        self._track_last_retry_pos = -1.0
        self._consecutive_error_count = 0
        self._begin_playback(track)
        self._emit_queue_state()

    def _begin_playback(self, track: Track, *, is_retry: bool = False) -> None:
        with self._lock:
            self.play_generation += 1
            gen = self.play_generation
            self.current_track = track
            self.current_stream_url = None
            self.playing_offline = False
            if not is_retry:
                self._track_retry_count = 0
                self._track_last_retry_pos = -1.0

        # Fast path 0: already downloaded offline audio file (works 100% offline, even for Spotify/Deezer tracks!)
        downloaded_file = self.find_downloaded_file(track)
        if downloaded_file is not None:
            self.playing_offline = True
            self._start_playing_stream(
                str(downloaded_file),
                {},
                track,
                is_retry=is_retry,
                is_local_file=True,
            )
            return

        # Resolve external platform tracks (Spotify/Deezer/Apple) to ad-free stream track first
        if track.is_unresolved_external:
            source_key = track.external_id or track.webpage_url or track.id
            cached_resolved = self.library.get_resolved_source(source_key)
            if cached_resolved is not None and not cached_resolved.is_unresolved_external:
                exp_dur = float(cached_resolved.duration or track.duration or 0.0)
                cached_audio = self.cache_manager.get_cached_audio(cached_resolved.id, expected_duration=exp_dur)
                if cached_audio is not None:
                    merged = dataclasses.replace(
                        cached_resolved,
                        thumbnail_url=track.thumbnail_url or cached_resolved.thumbnail_url,
                        external_id=source_key,
                    )
                    self.current_track = merged
                    self.playing_offline = True
                    self._start_playing_stream(str(cached_audio), {}, merged, is_retry=is_retry)
                    return

            self.playback_status = "resolving"
            self._emit_playback_state()
            self.worker.submit(
                self.match_resolver.resolve_playable(
                    track,
                    strategy=self.config_model.playlist_match_strategy,
                    prefer_studio=self.config_model.playlist_prefer_studio,
                ),
                lambda fut, g=gen, orig=track, r=is_retry: self._on_external_resolved(fut, g, orig, is_retry=r),
            )
            return

        self._continue_playback(track, gen, is_retry=is_retry)

    def _on_external_resolved(self, future: Future, generation: int, original: Track, *, is_retry: bool = False) -> None:
        if generation != self.play_generation or self._is_closed:
            return
        try:
            resolved = future.result()
        except Exception as exc:
            logger.warning("External match resolution failed for %s: %s", original.title, exc)
            if self._try_auto_skip_on_error(original, f"No ad-free match found for {original.title}") is True:
                return
            self.playback_status = "error"
            self.toast(f"No ad-free match found for {original.title}", "error")
            self._emit_playback_state()
            return
        # Keep original album art / external_id for rematching while playing resolved URL
        merged = dataclasses.replace(
            resolved,
            thumbnail_url=original.thumbnail_url or resolved.thumbnail_url,
            external_id=original.external_id or original.webpage_url,
        )
        self.current_track = merged
        self._continue_playback(merged, generation, is_retry=is_retry)

    def _continue_playback(self, track: Track, generation: int, *, is_retry: bool = False) -> None:
        if generation != self.play_generation or self._is_closed:
            return

        expected_dur = float(track.duration) if track.duration else 0.0
        # Fast path 1: Local or downloaded file
        if track.id.startswith("local:") or track.webpage_url.startswith("local:") or (track.source or "").lower() == "local":
            local_path = track.webpage_url[6:] if track.webpage_url.startswith("local:") else track.webpage_url
            self.playing_offline = True
            self._start_playing_stream(local_path, {}, track, is_retry=is_retry, is_local_file=True)
            return

        # Fast path 2: Disk cache
        if not is_retry:
            cached_path = self.cache_manager.get_cached_audio(track.id, expected_duration=expected_dur)
            if cached_path is not None:
                self.playing_offline = True
                self._start_playing_stream(str(cached_path), {}, track, is_retry=is_retry)
                return
            cached_stream = self.stream_extractor.get_cached_stream(track.webpage_url)
            if cached_stream is not None:
                self._start_playing_stream(cached_stream.url, cached_stream.headers, track, is_retry=is_retry)
                return

        self.player.stop()
        self.playback_status = "loading"
        self._emit_playback_state()
        self.worker.submit(
            self.stream_extractor.get_audio_stream(track.webpage_url),
            lambda future, g=generation, r=is_retry: self._apply_stream(future, g, is_retry=r),
        )

    def _apply_stream(self, future: Future, generation: int, *, is_retry: bool = False) -> None:
        if generation != self.play_generation or self._is_closed:
            return
        try:
            stream = future.result()
        except Exception as exc:
            logger.error("Stream extraction failed: %s", exc)
            if self.current_track is not None and self._try_auto_skip_on_error(
                self.current_track, f"Unavailable track skipped: {self.current_track.title}"
            ) is True:
                return
            self.playback_status = "error"
            self.toast(f"Playback failed: {str(exc)[:80]}", "error")
            self._emit_playback_state()
            return

        if self.current_track is not None:
            if (not self.current_track.duration or self.current_track.duration <= 0) and stream.duration:
                try:
                    self.current_track = dataclasses.replace(self.current_track, duration=int(stream.duration))
                except Exception:
                    pass
            self._start_playing_stream(stream.url, stream.headers, self.current_track, is_retry=is_retry)

    def _start_playing_stream(
        self,
        stream_url: str,
        headers: dict[str, str],
        track: Track,
        *,
        is_retry: bool = False,
        is_local_file: bool = False,
    ) -> None:
        self.current_stream_url = stream_url
        restore_pos = self._pending_restore_position
        restore_tid = self._pending_restore_track_id
        self._pending_restore_position = None
        self._pending_restore_track_id = None
        start_pos = restore_pos if (restore_pos and restore_pos > 0 and (restore_tid is None or restore_tid == track.id)) else 0.0

        expected_dur = float(track.duration) if track.duration else 0.0
        is_local = is_local_file or track.id.startswith("local:") or (track.source or "").lower() == "local"

        # Soft crossfade fade-in when enabled (cancellable on manual volume/mute/track change)
        target_vol = 0 if self._muted else self._volume
        cf = float(self.config_model.crossfade_seconds or 0.0)
        fade_gen = getattr(self, "_fade_generation", 0) + 1
        self._fade_generation = fade_gen
        if cf > 0.2 and not is_retry and target_vol > 5:
            self.player.set_volume(max(5, int(target_vol * 0.25)))

        self.player.play(
            stream_url,
            headers,
            start_pos=start_pos,
            expected_duration=expected_dur,
            is_local_file=is_local,
        )
        if cf > 0.2 and not is_retry and target_vol > 5:
            threading.Thread(
                target=self.player.fade_volume,
                args=(max(5, int(target_vol * 0.25)), target_vol, min(2.0, cf)),
                kwargs={"cancel_check": lambda g=fade_gen: g != getattr(self, "_fade_generation", 0) or self._muted},
                daemon=True,
            ).start()

        self._consecutive_error_count = 0
        self.playback_status = "playing"
        self._tick_wake.set()

        if not is_retry:
            try:
                self.library.record_play(track)
            except Exception as exc:
                logger.warning("Could not record play: %s", exc)

        self._emit_playback_state()
        self._emit_history_state()
        self.prefetch_manager.check_prefetch()

        tray_hook = self._desktop_hooks.get("tray_tooltip")
        if tray_hook:
            tray_hook(f"Voltra — {track.artist} - {track.title}")

        if (
            self.config_model.enable_stream_cache
            and stream_url.startswith(("http://", "https://"))
            and not is_manifest_stream_url(stream_url)
        ):
            gen = self.play_generation
            tid = track.id
            tdur = float(track.duration) if track.duration else 0.0
            timer = threading.Timer(
                1.5,
                lambda: (
                    self.cache_manager.cache_stream_in_background(tid, stream_url, headers, expected_duration=tdur)
                    if (not self._is_closed and self.play_generation == gen and self.current_track and self.current_track.id == tid)
                    else None
                ),
            )
            timer.daemon = True
            timer.start()

    def _try_auto_skip_on_error(self, failed_track: Track, reason_toast: str) -> bool:
        """Advance to the next queued track on terminal failure (up to 3 consecutive skips)."""
        err_count = getattr(self, "_consecutive_error_count", None)
        queue = getattr(self, "queue", None)
        if not isinstance(err_count, int) or queue is None:
            return False
        if err_count >= 3 or queue.repeat_mode == RepeatMode.ONE:
            return False
        if queue.peek_next() is None:
            return False
        nxt = queue.advance(ignore_repeat_one=True)
        if nxt is None or nxt.id == failed_track.id:
            return False
        self._consecutive_error_count = err_count + 1
        self.toast(reason_toast, "info")
        self._begin_playback(nxt)
        self._emit_queue_state()
        return True

    def _on_player_track_error(self, error_msg: str) -> None:
        if self._is_closed:
            return
        logger.warning("AudioPlayer reported playback error: %s", error_msg)
        if self.current_track is not None and not self.current_track.id.startswith("local:"):
            last_pos = getattr(self.player, "_last_position", 0.0)
            if last_pos >= (self._track_last_retry_pos + 4.0):
                self._track_retry_count = 0
            max_retries = self.config_model.stream_retries
            if self._track_retry_count < max_retries:
                self._track_retry_count += 1
                self._track_last_retry_pos = last_pos
                if last_pos > 0.0:
                    self._pending_restore_position = last_pos
                    self._pending_restore_track_id = self.current_track.id
                self.stream_extractor.invalidate_stream(self.current_track.webpage_url)
                self.cache_manager.remove_cached_audio(self.current_track.id)
                self._begin_playback(self.current_track, is_retry=True)
                return
        if self.current_track is not None and self._try_auto_skip_on_error(
            self.current_track, f"Skipped unplayable track: {self.current_track.title}"
        ) is True:
            return
        self.current_stream_url = None
        self.playback_status = "error"
        self.toast("Playback error. Press Play to retry.", "error")
        self._emit_playback_state()

    def _on_player_track_end(self) -> None:
        if self._is_closed:
            return
        is_local = bool(
            self.current_track
            and (self.current_track.id.startswith("local:") or (self.current_track.source or "").lower() == "local")
        )
        if not is_local and self.current_track and self.current_track.duration and self.current_track.duration > 10:
            last_pos = getattr(self.player, "_last_position", 0.0)
            expected_dur = float(self.current_track.duration)
            if last_pos < max(0.0, expected_dur - 4.0) and last_pos < (expected_dur * 0.95):
                self.cache_manager.remove_cached_audio(self.current_track.id)
                self._on_player_track_error("Stream connection dropped prematurely")
                return

        if self._sleep_timer_end_of_track:
            self.cancel_sleep_timer()
            self.player.stop()
            self.playback_status = "paused"
            self.toast("Sleep timer: stopped at end of track.")
            self._emit_playback_state()
            return

        if self.queue.repeat_mode == RepeatMode.ONE and self.current_track is not None:
            self._begin_playback(self.current_track)
            return

        next_track = self.queue.advance()
        if next_track is not None:
            self._begin_playback(next_track)
            self._emit_queue_state()
            return

        if self.config_model.auto_radio and self.current_track is not None:
            gen = self.play_generation
            self.toast("Auto-Radio: finding similar tracks...")
            self.worker.submit(
                self.search_service.get_related_tracks(self.current_track, limit=8),
                lambda fut, g=gen: self._on_auto_radio_results(fut, g),
            )
            return

        self.playback_status = "idle"
        self.toast("Queue finished.")
        self._emit_playback_state()

    def _on_auto_radio_results(self, future: Future, generation: int | None = None) -> None:
        if self._is_closed:
            return
        if generation is not None and generation != self.play_generation:
            return
        try:
            related = future.result()
        except Exception:
            related = []
        if self._is_closed or (generation is not None and generation != self.play_generation):
            return
        if not related:
            self.playback_status = "idle"
            self._emit_playback_state()
            return
        for tr in related:
            self.queue.add(tr)
        first = self.queue.advance()
        self._emit_queue_state()
        if first is not None:
            self.toast(f"Radio playing: {first.title}")
            self._begin_playback(first)

    def toggle_pause(self) -> None:
        if self.current_stream_url is None or self.player.is_idle():
            target = self.current_track or self.queue.current
            if target is not None:
                last_pos = getattr(self.player, "_last_position", 0.0)
                if last_pos > 0.0:
                    self._pending_restore_position = last_pos
                    self._pending_restore_track_id = target.id
                self.stream_extractor.invalidate_stream(target.webpage_url)
                self._begin_playback(target, is_retry=True)
                return
        paused = self.player.toggle_pause()
        self.playback_status = "paused" if paused else "playing"
        if not paused:
            self._tick_wake.set()
        self._emit_playback_state()

    def pause(self) -> None:
        if self.playback_status == "playing":
            self.toggle_pause()

    def stop(self) -> None:
        self._fade_generation = getattr(self, "_fade_generation", 0) + 1
        self.player.stop()
        self.current_stream_url = None
        self.playback_status = "idle"
        self._emit_playback_state()

    def next_track(self) -> None:
        nxt = self.queue.advance(ignore_repeat_one=True)
        if nxt is None:
            self.toast("End of queue.")
            return
        self._begin_playback(nxt)
        self._emit_queue_state()

    def prev_track(self) -> None:
        if self.queue.current is not None and self.player.state().position > 3.0:
            self.seek(0.0)
            return
        prev = self.queue.step_back()
        if prev is None:
            return
        self._begin_playback(prev)
        self._emit_queue_state()

    def seek(self, seconds: float) -> None:
        self.player.seek_absolute(max(0.0, float(seconds)), force=True)
        self._emit_playback_state()

    def set_volume(self, volume: int) -> None:
        self._fade_generation = getattr(self, "_fade_generation", 0) + 1
        vol = max(0, min(self.config_model.max_volume, int(volume)))
        self._volume = vol
        if vol > 0:
            self._muted = False
            self._pre_mute_volume = vol
        self.player.set_volume(vol)
        self.library.set_setting("volume", str(vol))
        self._emit_playback_state()

    def toggle_mute(self) -> None:
        self._fade_generation = getattr(self, "_fade_generation", 0) + 1
        if self._muted:
            self._muted = False
            vol = max(1, self._pre_mute_volume)
            self._volume = vol
            self.player.set_volume(vol)
        else:
            self._muted = True
            if self._volume > 0:
                self._pre_mute_volume = self._volume
            self.player.set_volume(0)
        self._emit_playback_state()

    def toggle_shuffle(self) -> None:
        self.queue.set_shuffle(not self.queue.shuffle)
        self.library.set_setting("shuffle", "1" if self.queue.shuffle else "0")
        self._emit_playback_state()
        self._emit_queue_state()

    def cycle_repeat(self) -> str:
        mode = self.queue.cycle_repeat()
        self.player.set_loop(mode == RepeatMode.ONE)
        self.library.set_setting("repeat", mode.value)
        self._emit_playback_state()
        self._emit_queue_state()
        return mode.value

    def set_speed(self, speed: float) -> None:
        self.config_model.playback_speed = speed
        self.config_model.validate_and_clamp()
        self.config_model.save()
        self.player.set_speed(self.config_model.playback_speed, self.config_model.pitch_correction)
        self._emit_playback_state()
        self.emit("settings_updated", {"settings": self.config_model.to_dict()})

    # ---------------- Queue Manipulation ----------------

    def queue_add(self, track: Track) -> None:
        was_empty = len(self.queue) == 0 and self.current_track is None
        self.queue.add(track)
        self._emit_queue_state()
        self.toast(f"Added to queue: {track.title}")
        if was_empty:
            first = self.queue.advance()
            if first:
                self._begin_playback(first)

    def queue_play_next(self, track: Track) -> None:
        was_empty = len(self.queue) == 0 and self.current_track is None
        self.queue.play_next(track)
        self._emit_queue_state()
        self.toast(f"Playing next: {track.title}")
        if was_empty:
            self._begin_playback(track)

    def queue_remove(self, index: int) -> None:
        snap_before = self.queue.snapshot()
        was_current = index == snap_before.current_index
        was_playing = self.playback_status in ("playing", "loading", "resolving")
        if self.queue.remove_at(index):
            if was_current:
                replacement = self.queue.current
                if replacement is None:
                    self.stop()
                    self.current_track = None
                    self._emit_playback_state()
                elif was_playing:
                    self._begin_playback(replacement)
                else:
                    self.stop()
                    self.current_track = replacement
                    self._emit_playback_state()
            self._emit_queue_state()

    def queue_reorder(self, from_index: int, to_index: int) -> None:
        if self.queue.reorder(from_index, to_index):
            self._emit_queue_state()

    def queue_jump(self, index: int) -> None:
        target = self.queue.jump_to(index)
        if target is not None:
            self._begin_playback(target)
            self._emit_queue_state()

    def queue_clear(self) -> None:
        self.queue.clear()
        self.stop()
        self.current_track = None
        self._emit_queue_state()
        self._emit_playback_state()

    def save_queue_as_playlist(self, name: str) -> dict[str, Any]:
        snap = self.queue.snapshot()
        pl = self.library.create_playlist(name=name or "Queue Mix")
        self.library.add_tracks_to_playlist(pl.id, list(snap.tracks))
        self._emit_library_state()
        return self.library.get_playlist(pl.id).to_dict()  # type: ignore[union-attr]

    # ---------------- Sleep Timer ----------------

    def get_sleep_timer_state(self) -> dict[str, Any]:
        remaining = 0
        if self._sleep_timer_end_time is not None:
            remaining = max(0, int(round(self._sleep_timer_end_time - time.monotonic())))
        return {
            "active": self._sleep_timer_end_of_track or self._sleep_timer_end_time is not None,
            "end_of_track": self._sleep_timer_end_of_track,
            "minutes": self._sleep_timer_minutes,
            "remaining_seconds": remaining,
        }

    def set_sleep_timer(self, *, minutes: int | None = None, end_of_track: bool = False) -> dict[str, Any]:
        self.cancel_sleep_timer(emit=False)
        if end_of_track:
            self._sleep_timer_end_of_track = True
            self.toast("Sleep timer set: End of current track.")
        elif minutes and minutes > 0:
            self._sleep_timer_minutes = int(minutes)
            self._sleep_timer_end_time = time.monotonic() + (minutes * 60)
            t = threading.Timer(minutes * 60, self._on_sleep_timer_fire)
            t.daemon = True
            t.start()
            self._sleep_timer = t
            self.toast(f"Sleep timer set for {minutes} min.")
        self._emit_playback_state()
        return self.get_sleep_timer_state()

    def cancel_sleep_timer(self, emit: bool = True) -> dict[str, Any]:
        if self._sleep_timer is not None:
            self._sleep_timer.cancel()
            self._sleep_timer = None
        self._sleep_timer_end_of_track = False
        self._sleep_timer_end_time = None
        self._sleep_timer_minutes = None
        if emit:
            self._emit_playback_state()
        return self.get_sleep_timer_state()

    def _on_sleep_timer_fire(self) -> None:
        self.cancel_sleep_timer(emit=False)
        self.player.stop()
        self.playback_status = "paused"
        self.toast("Sleep timer finished — playback paused.")
        self._emit_playback_state()

    # ---------------- Favorites & Playlists ----------------

    def toggle_favorite(self, track: Track) -> bool:
        now_fav = not self.library.is_favorite(track.id)
        self.library.set_favorite(track, now_fav)
        self._emit_library_state()
        self._emit_playback_state()
        self.toast(("Saved to Favorites: " if now_fav else "Removed from Favorites: ") + track.title)
        return now_fav

    def create_playlist(self, name: str, description: str = "") -> dict[str, Any]:
        pl = self.library.create_playlist(name=name, description=description)
        self._emit_library_state()
        return pl.to_dict()

    def update_playlist(self, playlist_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        pl = self.library.update_playlist(
            playlist_id,
            name=patch.get("name"),
            description=patch.get("description"),
            cover_url=patch.get("cover_url"),
            pinned=patch.get("pinned"),
            auto_sync=patch.get("auto_sync"),
        )
        if pl is not None:
            self._emit_library_state()
            return pl.to_dict()
        return None

    def delete_playlist(self, playlist_id: str) -> bool:
        ok = self.library.delete_playlist(playlist_id)
        if ok:
            self._emit_library_state()
        return ok

    def get_playlist_detail(self, playlist_id: str) -> dict[str, Any] | None:
        pl = self.library.get_playlist(playlist_id)
        if pl is None:
            return None
        tracks = self.library.get_playlist_tracks(playlist_id)
        return {
            "playlist": pl.to_dict(),
            "tracks": [t.to_dict() for t in tracks],
        }

    def add_to_playlist(self, playlist_id: str, tracks: list[Track]) -> int:
        added = self.library.add_tracks_to_playlist(playlist_id, tracks)
        self._emit_library_state()
        return added

    def remove_from_playlist(self, playlist_id: str, position: int) -> bool:
        ok = self.library.remove_playlist_track(playlist_id, position)
        if ok:
            self._emit_library_state()
        return ok

    def reorder_playlist(self, playlist_id: str, from_index: int, to_index: int) -> bool:
        ok = self.library.reorder_playlist_track(playlist_id, from_index, to_index)
        if ok:
            self._emit_library_state()
        return ok

    def import_playlist_from_url(self, url: str) -> dict[str, Any]:
        fut = self.worker.submit(self.playlist_importer.import_url(url))
        imported: ImportedPlaylist = fut.result(timeout=max(20, self.config_model.request_timeout_sec + 10))
        existing = self.library.find_playlist_by_source_url(imported.source_url)
        if existing is not None:
            self.library.replace_playlist_tracks(existing.id, imported.tracks)
            pl = self.library.update_playlist(
                existing.id,
                name=imported.name,
                description=imported.description,
                cover_url=imported.cover_url,
                last_synced_at=time.time(),
            )
        else:
            pl = self.library.create_playlist(
                name=imported.name,
                description=imported.description,
                cover_url=imported.cover_url,
                source_platform=imported.source_platform,
                source_url=imported.source_url,
            )
            self.library.add_tracks_to_playlist(pl.id, imported.tracks)
            pl = self.library.get_playlist(pl.id)
        self._emit_library_state()
        assert pl is not None
        if imported.truncated and imported.source_platform == "spotify":
            self.toast(
                f"Imported first {len(imported.tracks)} tracks of '{pl.name}' (Spotify embed limit). Add Spotify API keys in Settings for full playlists.",
                "info",
            )
        else:
            self.toast(f"Imported '{pl.name}' ({len(imported.tracks)} tracks)")
        return {
            "playlist": pl.to_dict(),
            "tracks": [t.to_dict() for t in imported.tracks],
            "truncated": imported.truncated,
        }

    def import_playlist_from_file_content(self, content: str, filename: str = "playlist.m3u8") -> dict[str, Any]:
        if filename.lower().endswith(".json"):
            data = json.loads(content)
            name = str(data.get("name") or Path(filename).stem)
            desc = str(data.get("description") or "")
            tracks = [Track.from_dict(item) for item in (data.get("tracks") or []) if isinstance(item, dict)]
            pl = self.library.create_playlist(name=name, description=desc, source_platform="json")
            self.library.add_tracks_to_playlist(pl.id, tracks)
        else:
            imported = parse_m3u_content(content, name=Path(filename).stem)
            pl = self.library.create_playlist(name=imported.name, source_platform="m3u")
            self.library.add_tracks_to_playlist(pl.id, imported.tracks)
            tracks = imported.tracks
        self._emit_library_state()
        detail = self.get_playlist_detail(pl.id)
        assert detail is not None
        self.toast(f"Imported '{pl.name}' ({len(tracks)} tracks)")
        return detail

    def sync_playlist(self, playlist_id: str) -> dict[str, Any]:
        pl = self.library.get_playlist(playlist_id)
        if pl is None or not pl.source_url:
            raise ValueError("This playlist has no external source URL to sync.")
        return self.import_playlist_from_url(pl.source_url)

    def export_playlist(self, playlist_id: str, fmt: str = "m3u8") -> tuple[str, str]:
        detail = self.get_playlist_detail(playlist_id)
        if detail is None:
            raise ValueError("Playlist not found")
        name = detail["playlist"]["name"]
        desc = detail["playlist"]["description"]
        tracks = [Track.from_dict(t) for t in detail["tracks"]]
        safe_name = re.sub(r'[<>:"/\\|?*]', "_", name).strip() or "playlist"
        if fmt.lower() == "json":
            return f"{safe_name}.json", export_playlist_json(name, desc, tracks)
        return f"{safe_name}.m3u8", export_playlist_m3u8(name, tracks)

    def get_rematch_candidates(self, track: Track) -> list[dict[str, Any]]:
        fut = self.worker.submit(
            self.match_resolver.find_alternatives(
                track,
                strategy=self.config_model.playlist_match_strategy,
                prefer_studio=self.config_model.playlist_prefer_studio,
                limit=8,
            )
        )
        cands = fut.result(timeout=15)
        return [c.to_dict() for c in cands]

    def select_rematch(self, source_key: str, chosen: Track) -> dict[str, Any]:
        self.library.save_resolved_source(source_key, chosen, confidence=1.0)
        self.toast(f"Match updated: {chosen.title} ({chosen.source})")
        return chosen.to_dict()

    # ---------------- Downloads & Offline Resolution ----------------

    _AUDIO_EXTS = (".mp3", ".m4a", ".opus", ".flac", ".wav", ".ogg")
    _BRACKET_ID_RE = re.compile(r"\[([A-Za-z0-9._-]{1,64})\]$")

    def _scan_bracket_id_files(self) -> dict[str, Path]:
        dl_dir = self.config_model.ensure_download_dir()
        found: dict[str, Path] = {}
        try:
            for p in dl_dir.iterdir():
                if not p.is_file() or p.suffix.lower() not in self._AUDIO_EXTS or p.stat().st_size <= 4096:
                    continue
                m = self._BRACKET_ID_RE.search(p.stem)
                if m:
                    found[m.group(1)] = p
        except OSError:
            pass
        return found

    def find_downloaded_file(self, track: Track) -> Path | None:
        """Return local downloaded audio Path if this track (or its resolved match) is already downloaded."""
        candidates: list[str] = [track.id]
        if track.external_id and track.external_id not in candidates:
            candidates.append(track.external_id)
        if track.webpage_url and track.webpage_url not in candidates:
            candidates.append(track.webpage_url)

        resolved: Track | None = None
        if track.is_unresolved_external or track.external_id:
            source_key = track.external_id or track.webpage_url or track.id
            resolved = self.library.get_resolved_source(source_key)
            if resolved is not None and resolved.id not in candidates:
                candidates.append(resolved.id)

        for key in candidates:
            saved = self.library.get_downloaded_path(key)
            if saved:
                return Path(saved)

        # Fallback: auto-discover files in download_dir named `<title> [<id>].ext`
        bracket_files = self._scan_bracket_id_files()
        for key in candidates:
            safe_id = "".join(c for c in key if c.isalnum() or c in "._-").strip()[:48]
            matched = bracket_files.get(key) or bracket_files.get(safe_id)
            if matched is not None and matched.is_file():
                self.library.record_download(track.id, str(matched))
                if track.external_id:
                    self.library.record_download(track.external_id, str(matched))
                if resolved is not None:
                    self.library.record_download(resolved.id, str(matched))
                return matched
        return None

    def get_downloaded_ids(self) -> list[str]:
        """Return all track IDs / external IDs that currently have an offline audio file on disk."""
        dl_map = self.library.all_downloaded_map()
        ids: set[str] = set(dl_map.keys())
        bracket_files = self._scan_bracket_id_files()
        ids.update(bracket_files.keys())

        reverse_map = self.library.all_resolved_reverse_map()
        for resolved_id in list(ids):
            for ext_key in reverse_map.get(resolved_id, ()):
                ids.add(ext_key)
        return sorted(ids)

    def _serialize_task(self, task: DownloadTask) -> dict[str, Any]:
        return {
            "track": task.track.to_dict(),
            "status": task.status.value,
            "percent": round(float(task.progress.percent), 1),
            "speed": task.progress.speed_label,
            "eta": task.progress.eta_label,
            "filename": task.progress.filename or (task.result_path.name if task.result_path else ""),
            "result_path": str(task.result_path) if task.result_path else None,
            "error": task.error,
        }

    def _on_download_task_update(self, task: DownloadTask) -> None:
        if task.status == DownloadStatus.COMPLETED and task.result_path and task.result_path.is_file():
            try:
                self.library.record_download(task.track.id, str(task.result_path))
                if task.track.external_id:
                    self.library.record_download(task.track.external_id, str(task.result_path))
            except Exception as exc:
                logger.debug("Could not record download mapping: %s", exc)
        self.emit("download_updated", self._serialize_task(task))
        if task.status in (DownloadStatus.COMPLETED, DownloadStatus.FAILED, DownloadStatus.CANCELLED):
            self.emit("downloads_updated", self.list_downloads())

    def start_download(self, track: Track) -> dict[str, Any]:
        existing = self.find_downloaded_file(track)
        if existing is not None:
            self.library.record_download(track.id, str(existing))
            if track.external_id:
                self.library.record_download(track.external_id, str(existing))
            self.emit("downloads_updated", self.list_downloads())
            return {
                "track": track.to_dict(),
                "status": "completed",
                "percent": 100.0,
                "speed": "Offline",
                "eta": "",
                "filename": existing.name,
                "result_path": str(existing),
                "error": None,
            }

        if track.is_unresolved_external:
            source_key = track.external_id or track.webpage_url or track.id
            fut = self.worker.submit(
                self.match_resolver.resolve_playable(
                    track,
                    strategy=self.config_model.playlist_match_strategy,
                    prefer_studio=self.config_model.playlist_prefer_studio,
                )
            )
            resolved = fut.result(timeout=15)
            track = dataclasses.replace(
                resolved,
                external_id=source_key,
                thumbnail_url=track.thumbnail_url or resolved.thumbnail_url,
            )
        task = self.download_manager.enqueue(track)
        return self._serialize_task(task)

    def start_batch_download(self, tracks: list[Track]) -> list[dict[str, Any]]:
        missing: list[Track] = []
        skipped = 0
        for tr in tracks:
            if self.find_downloaded_file(tr) is not None:
                skipped += 1
            else:
                missing.append(tr)

        if skipped > 0:
            self.emit("downloads_updated", self.list_downloads())

        if not missing:
            self.toast("All tracks in this selection are already downloaded offline!", "success")
            return self.list_downloads()["tasks"]

        self.toast(
            f"Downloading {len(missing)} tracks" + (f" ({skipped} already offline)" if skipped else ""),
            "info",
        )

        def _bg() -> None:
            for tr in missing:
                try:
                    self.start_download(tr)
                except Exception as exc:
                    logger.warning("Batch download skip %s: %s", tr.title, exc)

        threading.Thread(target=_bg, daemon=True).start()
        return self.list_downloads()["tasks"]

    def list_downloads(self) -> dict[str, Any]:
        tasks = [self._serialize_task(t) for t in self.download_manager.all_tasks()]
        dl_dir = self.config_model.ensure_download_dir()
        files: list[dict[str, Any]] = []
        audio_exts = set(self._AUDIO_EXTS)
        try:
            for p in sorted(dl_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
                if p.is_file() and p.suffix.lower() in audio_exts:
                    st = p.stat()
                    files.append(
                        {
                            "name": p.name,
                            "stem": p.stem,
                            "path": str(p),
                            "size_mb": round(st.st_size / (1024 * 1024), 2),
                            "modified_at": st.st_mtime,
                            "ext": p.suffix.lstrip(".").lower(),
                        }
                    )
        except OSError:
            pass
        return {
            "tasks": tasks,
            "files": files,
            "download_dir": str(dl_dir),
            "downloaded_ids": self.get_downloaded_ids(),
        }

    # ---------------- Lyrics ----------------

    def get_current_lyrics(self) -> dict[str, Any]:
        track = self.current_track
        if track is None:
            return {"track_id": None, "synced": [], "plain": None}
        try:
            fut = self.worker.submit(self.lyrics_service.get_lyrics(track))
            data = fut.result(timeout=6.0)
            return {
                "track_id": track.id,
                "synced": [{"timestamp": ln.timestamp, "text": ln.text} for ln in data.synced],
                "plain": data.plain,
            }
        except Exception:
            return {"track_id": track.id, "synced": [], "plain": None}

    # ---------------- Local Files ----------------

    def scan_local_files(self, probe_duration: bool = True) -> list[dict[str, Any]]:
        folders = [f["path"] for f in self.library.list_local_folders() if f.get("enabled", True)]
        cached = self.library.load_local_tracks_cache()
        tracks, records = self.local_files_service.scan_folders_with_cache(
            folders, probe_duration=probe_duration, cached_by_path=cached
        )
        self.local_tracks = tracks
        self.library.save_local_tracks_cache(records)
        for f in folders:
            self.library.mark_folder_scanned(f)
        out = [t.to_dict() for t in self.local_tracks]
        self.emit("local_files_updated", {"tracks": out, "folders": self.library.list_local_folders()})
        return out

    def add_local_folder(self, folder_path: str) -> list[dict[str, Any]]:
        self.library.add_local_folder(folder_path)
        return self.scan_local_files(probe_duration=True)

    def remove_local_folder(self, folder_path: str) -> list[dict[str, Any]]:
        self.library.remove_local_folder(folder_path)
        return self.scan_local_files(probe_duration=False)

    # ---------------- Settings, EQ, Cache & Diagnostics ----------------

    def _sync_desktop_and_emit_settings(
        self,
        prev_tray_keys: tuple[bool, bool, str],
        prev_on_top: bool,
    ) -> dict[str, Any]:
        new_tray_keys = (
            self.config_model.global_media_keys,
            self.config_model.boss_key_enabled,
            self.config_model.boss_key_shortcut,
        )
        if new_tray_keys != prev_tray_keys:
            self.call_desktop_hook(
                "reconfigure_hotkeys",
                media_keys_enabled=self.config_model.global_media_keys,
                boss_key_enabled=self.config_model.boss_key_enabled,
                boss_key_shortcut=self.config_model.boss_key_shortcut,
            )
        if self.config_model.always_on_top != prev_on_top:
            self.always_on_top = self.config_model.always_on_top
            self.call_desktop_hook("set_always_on_top", self.always_on_top)

        data = self.config_model.to_dict()
        self.emit("settings_updated", {"settings": data})
        self.emit("eq_updated", self.get_eq_state())
        return data

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        prev_tray_keys = (
            self.config_model.global_media_keys,
            self.config_model.boss_key_enabled,
            self.config_model.boss_key_shortcut,
        )
        prev_on_top = self.config_model.always_on_top
        self.config_model.update_from_dict(patch)
        self.config_model.save()
        self._apply_config_to_services()
        return self._sync_desktop_and_emit_settings(prev_tray_keys, prev_on_top)

    def import_settings_json(self, raw_json: str) -> dict[str, Any]:
        prev_tray_keys = (
            self.config_model.global_media_keys,
            self.config_model.boss_key_enabled,
            self.config_model.boss_key_shortcut,
        )
        prev_on_top = self.config_model.always_on_top
        self.config_model.import_json(raw_json)
        self.config_model.save()
        self._apply_config_to_services()
        return self._sync_desktop_and_emit_settings(prev_tray_keys, prev_on_top)

    def reset_settings(self) -> dict[str, Any]:
        prev_tray_keys = (
            self.config_model.global_media_keys,
            self.config_model.boss_key_enabled,
            self.config_model.boss_key_shortcut,
        )
        prev_on_top = self.config_model.always_on_top
        self.config_model.reset_defaults(preserve_download_dir=True)
        self.config_model.save()
        self._apply_config_to_services()
        return self._sync_desktop_and_emit_settings(prev_tray_keys, prev_on_top)

    def get_eq_state(self) -> dict[str, Any]:
        return {
            "enabled": self.config_model.eq_enabled,
            "preset": self.config_model.eq_preset,
            "gains": list(self.config_model.eq_gains),
            "builtin_presets": {k: list(v) for k, v in EQ_PRESETS.items()},
            "custom_presets": self.library.list_custom_eq_presets(),
        }

    def set_eq(self, *, enabled: bool | None = None, preset: str | None = None, gains: list[float] | None = None) -> dict[str, Any]:
        if enabled is not None:
            self.config_model.eq_enabled = bool(enabled)
        if preset is not None:
            self.config_model.eq_preset = preset
            if preset in EQ_PRESETS:
                self.config_model.eq_gains = list(EQ_PRESETS[preset])
            else:
                custom = self.library.list_custom_eq_presets()
                if preset in custom:
                    self.config_model.eq_gains = normalize_eq_gains(custom[preset])
        if gains is not None:
            self.config_model.eq_gains = normalize_eq_gains(gains)
            if preset is None:
                self.config_model.eq_preset = "Custom"
        self.config_model.save()
        if self.config_model.eq_enabled:
            self.player.set_equalizer(self.config_model.eq_gains)
        else:
            self.player.clear_equalizer()
        state = self.get_eq_state()
        self.emit("eq_updated", state)
        self.emit("settings_updated", {"settings": self.config_model.to_dict()})
        return state

    def clear_cache(self, target: str = "all") -> dict[str, Any]:
        if target in ("audio", "all"):
            self.cache_manager.clear()
            self.stream_extractor.clear_cache()
        if target in ("thumbs", "all"):
            for p in self.thumbnails.cache_dir.glob("*"):
                if p.is_file():
                    try:
                        p.unlink(missing_ok=True)
                    except OSError:
                        pass
        if target in ("search", "all"):
            self.search_service.clear_cache()
        self.toast(f"Cleared {target} cache.")
        return self.get_diagnostics()

    # ---------------- Updates ----------------

    def check_for_updates(self, *, force: bool = True) -> dict[str, Any]:
        info = self.update_checker.check_sync(force=force)
        payload = info.to_dict()
        if info.update_available:
            self.latest_update = payload
            self.emit("update_available", payload)
        else:
            self.latest_update = None
            self.emit("update_available", payload)
        return payload

    def dismiss_update(self, version: str) -> None:
        clean = str(version or "").strip()
        if clean:
            self.config_model.dismissed_update_version = clean
            self.config_model.save()
        self.latest_update = None
        self.emit("update_dismissed", {"version": clean})
        self.emit("settings_updated", {"settings": self.config_model.to_dict()})

    # ---------------- Diagnostics & Lifecycle ----------------

    def get_diagnostics(self) -> dict[str, Any]:
        rss_mb = 0.0
        try:
            import psutil

            rss_mb = round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1)
        except Exception:
            pass

        audio_cache_mb = float(self.cache_manager.stats().get("total_mb", 0.0))
        thumb_bytes = sum(p.stat().st_size for p in self.thumbnails.cache_dir.glob("*") if p.is_file())
        thumb_mb = round(thumb_bytes / (1024 * 1024), 2)
        return {
            "version": __version__,
            "ram_mb": rss_mb,
            "audio_cache_mb": audio_cache_mb,
            "audio_cache_limit_mb": self.config_model.cache_max_mb,
            "thumb_cache_mb": thumb_mb,
            "config_dir": str(get_app_dir()),
            "download_dir": str(self.config_model.download_dir),
            "library": self.library.get_library_stats(),
        }

    def save_session_snapshot(self) -> None:
        try:
            snap = self.queue.snapshot()
            pos = self.player.state().position
            self.library.save_session(list(snap.tracks), snap.current_index, float(pos or 0.0))
        except Exception as exc:
            logger.debug("Could not save session snapshot: %s", exc)

    def shutdown(self) -> None:
        if self._is_closed:
            return
        self._is_closed = True
        self.save_session_snapshot()
        self.cancel_sleep_timer(emit=False)
        self._tick_stop.set()
        self._tick_wake.set()
        try:
            self.player.shutdown()
        except Exception:
            pass
        try:
            self.worker.stop()
        except Exception:
            pass
        try:
            self.library.close()
        except Exception:
            pass
