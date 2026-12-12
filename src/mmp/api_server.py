from __future__ import annotations

import asyncio
import hashlib
import json
import mimetypes
import os
import secrets
import socket
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

import tornado.httpserver
import tornado.ioloop
import tornado.web
import tornado.websocket

from .config import get_app_dir
from .controller import MMPController
from .logging_config import get_logger
from .models import Track
from .net import open_url
from .platform_win32 import os_start_file, show_in_explorer
from .search import USER_AGENT

logger = get_logger("api_server")


def resolve_web_dist_dir() -> Path:
    candidates = [Path(__file__).resolve().parent / "web_dist"]
    if hasattr(sys, "_MEIPASS"):
        candidates.insert(0, Path(sys._MEIPASS) / "web_dist")
    for p in candidates:
        if p.exists():
            return p
    return candidates[-1]


class BaseApiHandler(tornado.web.RequestHandler):
    def initialize(self, controller: MMPController, auth_token: str) -> None:
        self.controller = controller
        self.auth_token = auth_token

    def set_default_headers(self) -> None:
        self.set_header("Access-Control-Allow-Origin", "*")
        self.set_header("Access-Control-Allow-Headers", "Content-Type, X-MMP-Token")
        self.set_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")

    def options(self, *_args: Any) -> None:
        self.set_status(204)
        self.finish()

    def prepare(self) -> None:
        if self.request.method == "OPTIONS":
            return
        header_tok = self.request.headers.get("X-MMP-Token", "")
        query_tok = self.get_query_argument("token", default="")
        if not secrets.compare_digest(header_tok or query_tok, self.auth_token):
            self.set_status(401)
            self.write({"error": "Unauthorized"})
            self.finish()

    def json_body(self) -> dict[str, Any]:
        if not self.request.body:
            return {}
        try:
            data = json.loads(self.request.body.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def send_json(self, payload: Any, status: int = 200) -> None:
        self.set_status(status)
        self.set_header("Content-Type", "application/json; charset=utf-8")
        self.write(json.dumps(payload, ensure_ascii=False))


class StateHandler(BaseApiHandler):
    async def get(self) -> None:
        data = await asyncio.to_thread(self.controller.get_full_state)
        self.send_json(data)


class DiagnosticsHandler(BaseApiHandler):
    async def get(self) -> None:
        data = await asyncio.to_thread(self.controller.get_diagnostics)
        self.send_json(data)


class AudioDevicesHandler(BaseApiHandler):
    async def get(self) -> None:
        devices = await asyncio.to_thread(self.controller.player.list_audio_devices)
        self.send_json({"devices": devices})


class SearchHandler(BaseApiHandler):
    async def post(self) -> None:
        body = self.json_body()
        query = str(body.get("query") or "")
        refresh = bool(body.get("refresh", False))
        options = body.get("options") if isinstance(body.get("options"), dict) else None
        try:
            res = await asyncio.to_thread(self.controller.search, query, refresh=refresh, options_dict=options)
            self.send_json(res)
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=500)


class SuggestionsHandler(BaseApiHandler):
    async def get(self) -> None:
        q = self.get_query_argument("q", default="")
        items = await asyncio.to_thread(self.controller.get_suggestions, q)
        self.send_json({"suggestions": items})


class RecentSearchesHandler(BaseApiHandler):
    def get(self) -> None:
        self.send_json({"recent_searches": list(self.controller.recent_searches)})

    def delete(self) -> None:
        self.controller.clear_recent_searches()
        self.send_json({"recent_searches": []})


class PlaybackActionHandler(BaseApiHandler):
    async def post(self, action: str) -> None:
        body = self.json_body()
        try:
            if action == "play":
                track_dict = body.get("track")
                if not isinstance(track_dict, dict):
                    self.send_json({"error": "Missing track"}, status=400)
                    return
                track = Track.from_dict(track_dict)
                raw_queue = body.get("queue")
                queue_tracks = (
                    [Track.from_dict(t) for t in raw_queue if isinstance(t, dict)]
                    if isinstance(raw_queue, list)
                    else None
                )
                idx = int(body.get("index") or 0)
                await asyncio.to_thread(
                    self.controller.play_track, track, replace_queue_with=queue_tracks, queue_index=idx
                )
            elif action == "pause":
                await asyncio.to_thread(self.controller.pause)
            elif action == "toggle":
                await asyncio.to_thread(self.controller.toggle_pause)
            elif action == "stop":
                await asyncio.to_thread(self.controller.stop)
            elif action == "next":
                await asyncio.to_thread(self.controller.next_track)
            elif action == "prev":
                await asyncio.to_thread(self.controller.prev_track)
            elif action == "seek":
                pos = float(body.get("position") or 0.0)
                await asyncio.to_thread(self.controller.seek, pos)
            elif action == "volume":
                vol = int(body.get("volume") or 0)
                await asyncio.to_thread(self.controller.set_volume, vol)
            elif action == "mute":
                await asyncio.to_thread(self.controller.toggle_mute)
            elif action == "shuffle":
                await asyncio.to_thread(self.controller.toggle_shuffle)
            elif action == "repeat":
                await asyncio.to_thread(self.controller.cycle_repeat)
            elif action == "speed":
                spd = float(body.get("speed") or 1.0)
                await asyncio.to_thread(self.controller.set_speed, spd)
            elif action == "sleep-timer":
                if body.get("cancel"):
                    res = self.controller.cancel_sleep_timer()
                else:
                    mins = body.get("minutes")
                    eot = bool(body.get("end_of_track", False))
                    res = self.controller.set_sleep_timer(minutes=int(mins) if mins else None, end_of_track=eot)
                self.send_json({"sleep_timer": res})
                return
            else:
                self.send_json({"error": f"Unknown playback action: {action}"}, status=404)
                return
            self.send_json({"ok": True})
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=500)


class QueueHandler(BaseApiHandler):
    def get(self) -> None:
        snap = self.controller.queue.snapshot()
        self.send_json(
            {
                "tracks": [t.to_dict() for t in snap.tracks],
                "current_index": snap.current_index,
                "repeat": snap.repeat.value,
                "shuffle": snap.shuffle,
            }
        )


class QueueActionHandler(BaseApiHandler):
    async def post(self, action: str) -> None:
        body = self.json_body()
        try:
            if action == "add":
                tr = Track.from_dict(body.get("track") or {})
                await asyncio.to_thread(self.controller.queue_add, tr)
            elif action == "play-next":
                tr = Track.from_dict(body.get("track") or {})
                await asyncio.to_thread(self.controller.queue_play_next, tr)
            elif action == "remove":
                await asyncio.to_thread(self.controller.queue_remove, int(body.get("index", -1)))
            elif action == "reorder":
                await asyncio.to_thread(
                    self.controller.queue_reorder,
                    int(body.get("from_index", -1)),
                    int(body.get("to_index", -1)),
                )
            elif action == "jump":
                await asyncio.to_thread(self.controller.queue_jump, int(body.get("index", -1)))
            elif action == "clear":
                await asyncio.to_thread(self.controller.queue_clear)
            elif action == "save-as-playlist":
                pl = await asyncio.to_thread(self.controller.save_queue_as_playlist, str(body.get("name") or "Queue Mix"))
                self.send_json({"playlist": pl})
                return
            else:
                self.send_json({"error": f"Unknown queue action: {action}"}, status=404)
                return
            self.send_json({"ok": True})
        except (ValueError, TypeError) as exc:
            self.send_json({"error": f"Invalid parameters: {exc}"}, status=400)


class PlaylistsHandler(BaseApiHandler):
    def get(self) -> None:
        pls = [p.to_dict() for p in self.controller.library.list_playlists()]
        self.send_json({"playlists": pls})

    def post(self) -> None:
        body = self.json_body()
        name = str(body.get("name") or "New Playlist")
        desc = str(body.get("description") or "")
        pl = self.controller.create_playlist(name, desc)
        self.send_json({"playlist": pl}, status=201)


class PlaylistDetailHandler(BaseApiHandler):
    def get(self, playlist_id: str) -> None:
        detail = self.controller.get_playlist_detail(playlist_id)
        if detail is None:
            self.send_json({"error": "Playlist not found"}, status=404)
            return
        self.send_json(detail)

    def patch(self, playlist_id: str) -> None:
        body = self.json_body()
        pl = self.controller.update_playlist(playlist_id, body)
        if pl is None:
            self.send_json({"error": "Playlist not found"}, status=404)
            return
        self.send_json({"playlist": pl})

    def delete(self, playlist_id: str) -> None:
        ok = self.controller.delete_playlist(playlist_id)
        if not ok:
            self.send_json({"error": "Playlist not found"}, status=404)
            return
        self.send_json({"ok": True})


class PlaylistTracksHandler(BaseApiHandler):
    def post(self, playlist_id: str) -> None:
        body = self.json_body()
        raw = body.get("tracks") or ([body["track"]] if isinstance(body.get("track"), dict) else [])
        tracks = [Track.from_dict(t) for t in raw if isinstance(t, dict)]
        added = self.controller.add_to_playlist(playlist_id, tracks)
        self.send_json({"added": added})


class PlaylistTrackItemHandler(BaseApiHandler):
    def delete(self, playlist_id: str, position: str) -> None:
        ok = self.controller.remove_from_playlist(playlist_id, int(position))
        self.send_json({"ok": ok})


class PlaylistActionHandler(BaseApiHandler):
    async def post(self, playlist_id: str, action: str) -> None:
        body = self.json_body()
        if action == "reorder":
            ok = self.controller.reorder_playlist(
                playlist_id, int(body.get("from_index", -1)), int(body.get("to_index", -1))
            )
            self.send_json({"ok": ok})
        elif action == "sync":
            try:
                res = await asyncio.to_thread(self.controller.sync_playlist, playlist_id)
                self.send_json(res)
            except Exception as exc:
                self.send_json({"error": str(exc)}, status=400)
        else:
            self.send_json({"error": "Unknown playlist action"}, status=404)


class PlaylistExportHandler(BaseApiHandler):
    def get(self, playlist_id: str) -> None:
        fmt = self.get_query_argument("format", default="m3u8")
        try:
            fname, content = self.controller.export_playlist(playlist_id, fmt=fmt)
            ascii_fallback = "".join(c if 32 <= ord(c) < 127 and c not in '"\\' else "_" for c in fname).strip() or f"playlist.{fmt}"
            utf8_encoded = urllib.parse.quote(fname, safe="")
            self.set_header("Content-Type", "application/json; charset=utf-8" if fmt.lower() == "json" else "text/plain; charset=utf-8")
            self.set_header(
                "Content-Disposition",
                f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{utf8_encoded}",
            )
            self.write(content)
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=404)


class PlaylistImportHandler(BaseApiHandler):
    async def post(self) -> None:
        body = self.json_body()
        url = str(body.get("url") or "").strip()
        content = body.get("content")
        filename = str(body.get("filename") or "playlist.m3u8")
        try:
            if url:
                res = await asyncio.to_thread(self.controller.import_playlist_from_url, url)
                self.send_json(res, status=201)
            elif isinstance(content, str) and content.strip():
                res = await asyncio.to_thread(self.controller.import_playlist_from_file_content, content, filename)
                self.send_json(res, status=201)
            else:
                self.send_json({"error": "Provide a playlist URL or file content."}, status=400)
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=400)


class RematchHandler(BaseApiHandler):
    async def post(self, action: str) -> None:
        body = self.json_body()
        if action == "candidates":
            tr = Track.from_dict(body.get("track") or {})
            cands = await asyncio.to_thread(self.controller.get_rematch_candidates, tr)
            self.send_json({"candidates": cands})
        elif action == "select":
            source_key = str(body.get("source_key") or "")
            chosen = Track.from_dict(body.get("track") or {})
            res = await asyncio.to_thread(self.controller.select_rematch, source_key, chosen)
            self.send_json({"track": res})
        else:
            self.send_json({"error": "Unknown rematch action"}, status=404)


class LibraryHandler(BaseApiHandler):
    def get(self) -> None:
        self.send_json(
            {
                "favorite_ids": list(self.controller.library.favorite_ids()),
                "favorites": [t.to_dict() for t in self.controller.library.favorites()],
                "recent": [t.to_dict() for t in self.controller.library.recent_plays(50)],
                "most_played": [t.to_dict() for t in self.controller.library.most_played(50)],
                "playlists": [p.to_dict() for p in self.controller.library.list_playlists()],
            }
        )


class FavoritesToggleHandler(BaseApiHandler):
    def post(self) -> None:
        body = self.json_body()
        tr = Track.from_dict(body.get("track") or {})
        fav = self.controller.toggle_favorite(tr)
        self.send_json({"is_favorite": fav})


class DownloadsHandler(BaseApiHandler):
    def get(self) -> None:
        self.send_json(self.controller.list_downloads())


class DownloadActionHandler(BaseApiHandler):
    async def post(self, action: str) -> None:
        body = self.json_body()
        try:
            if action == "start":
                tr = Track.from_dict(body.get("track") or {})
                res = await asyncio.to_thread(self.controller.start_download, tr)
                self.send_json({"task": res})
            elif action == "batch":
                raw = body.get("tracks") or []
                tracks = [Track.from_dict(t) for t in raw if isinstance(t, dict)]
                res = await asyncio.to_thread(self.controller.start_batch_download, tracks)
                self.send_json({"tasks": res})
            elif action == "cancel":
                ok = self.controller.download_manager.cancel(str(body.get("track_id") or ""))
                self.send_json({"ok": ok})
            elif action == "retry":
                task = self.controller.download_manager.retry(str(body.get("track_id") or ""))
                self.send_json({"ok": task is not None})
            elif action == "clear":
                self.controller.download_manager.clear_finished()
                snapshot = self.controller.list_downloads()
                self.controller.emit("downloads_updated", snapshot)
                self.send_json({"ok": True, "downloads": snapshot})
            elif action == "open-folder":
                os_start_file(self.controller.config_model.ensure_download_dir())
                self.send_json({"ok": True})
            elif action == "show-file":
                ok = show_in_explorer(str(body.get("path") or ""))
                self.send_json({"ok": ok})
            elif action == "delete-file":
                target = Path(str(body.get("path") or "")).resolve()
                dl_dir = self.controller.config_model.ensure_download_dir().resolve()
                if target.is_file() and dl_dir in target.parents:
                    target.unlink(missing_ok=True)
                    self.controller.library.remove_download_by_path(str(target))
                    self.controller.emit("downloads_updated", self.controller.list_downloads())
                    self.send_json({"ok": True})
                else:
                    self.send_json({"error": "File not inside downloads folder"}, status=400)
            else:
                self.send_json({"error": "Unknown download action"}, status=404)
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=400)


class LyricsHandler(BaseApiHandler):
    async def get(self) -> None:
        data = await asyncio.to_thread(self.controller.get_current_lyrics)
        self.send_json(data)


class LocalFilesHandler(BaseApiHandler):
    async def get(self) -> None:
        folders = self.controller.library.list_local_folders()
        if not self.controller.local_tracks and folders:
            await asyncio.to_thread(self.controller.scan_local_files, False)
        self.send_json(
            {
                "folders": folders,
                "tracks": [t.to_dict() for t in self.controller.local_tracks],
            }
        )


class LocalFilesActionHandler(BaseApiHandler):
    async def post(self, action: str) -> None:
        body = self.json_body()
        if action == "add-folder":
            path = str(body.get("path") or "").strip()
            if not path:
                self.send_json({"error": "Missing folder path"}, status=400)
                return
            tracks = await asyncio.to_thread(self.controller.add_local_folder, path)
            self.send_json({"tracks": tracks, "folders": self.controller.library.list_local_folders()})
        elif action == "remove-folder":
            path = str(body.get("path") or "").strip()
            tracks = await asyncio.to_thread(self.controller.remove_local_folder, path)
            self.send_json({"tracks": tracks, "folders": self.controller.library.list_local_folders()})
        elif action == "scan":
            tracks = await asyncio.to_thread(self.controller.scan_local_files, True)
            self.send_json({"tracks": tracks, "folders": self.controller.library.list_local_folders()})
        else:
            self.send_json({"error": "Unknown local files action"}, status=404)


class SettingsHandler(BaseApiHandler):
    def get(self) -> None:
        self.send_json({"settings": self.controller.config_model.to_dict()})

    def patch(self) -> None:
        body = self.json_body()
        data = self.controller.update_settings(body)
        self.send_json({"settings": data})


class SettingsActionHandler(BaseApiHandler):
    def post(self, action: str) -> None:
        if action == "reset":
            data = self.controller.reset_settings()
            self.send_json({"settings": data})
        elif action == "import":
            body = self.json_body()
            raw = body.get("json")
            try:
                if isinstance(raw, str):
                    data = self.controller.import_settings_json(raw)
                elif isinstance(body.get("settings"), dict):
                    data = self.controller.update_settings(body["settings"])
                else:
                    self.send_json({"error": "Missing settings JSON payload"}, status=400)
                    return
                self.send_json({"settings": data})
            except Exception as exc:
                self.send_json({"error": str(exc)}, status=400)
        else:
            self.send_json({"error": "Unknown settings action"}, status=404)


class EqHandler(BaseApiHandler):
    def get(self) -> None:
        self.send_json(self.controller.get_eq_state())

    def post(self) -> None:
        body = self.json_body()
        state = self.controller.set_eq(
            enabled=body.get("enabled"),
            preset=body.get("preset"),
            gains=body.get("gains"),
        )
        self.send_json(state)


class EqPresetHandler(BaseApiHandler):
    def post(self) -> None:
        body = self.json_body()
        name = str(body.get("name") or "").strip()
        gains = body.get("gains") or self.controller.config_model.eq_gains
        if not name:
            self.send_json({"error": "Preset name is required"}, status=400)
            return
        self.controller.library.save_custom_eq_preset(name, gains)
        state = self.controller.set_eq(preset=name)
        self.send_json(state)

    def delete(self, name: str = "") -> None:
        decoded = urllib.parse.unquote(name)
        self.controller.library.delete_custom_eq_preset(decoded)
        state = self.controller.get_eq_state()
        self.controller.emit("eq_updated", state)
        self.send_json(state)


class CacheClearHandler(BaseApiHandler):
    async def post(self) -> None:
        body = self.json_body()
        target = str(body.get("target") or "all")
        diag = await asyncio.to_thread(self.controller.clear_cache, target)
        self.send_json({"diagnostics": diag})


class UpdatesHandler(BaseApiHandler):
    async def get(self) -> None:
        force = self.get_query_argument("force", default="1") not in ("0", "false", "False")
        data = await asyncio.to_thread(self.controller.check_for_updates, force=force)
        self.send_json(data)

    def post(self) -> None:
        body = self.json_body()
        version = str(body.get("version") or "").strip()
        self.controller.dismiss_update(version)
        self.send_json({"ok": True})


class DesktopActionHandler(BaseApiHandler):
    async def post(self, action: str) -> None:
        body = self.json_body()
        if action == "pick-folder":
            selected = await asyncio.to_thread(self.controller.call_desktop_hook, "pick_folder", body.get("initial"))
            self.send_json({"path": selected})
        elif action == "pick-file":
            res = await asyncio.to_thread(self.controller.call_desktop_hook, "pick_file")
            self.send_json(res or {"path": None, "content": None})
        elif action == "open-config-dir":
            os_start_file(get_app_dir())
            self.send_json({"ok": True})
        elif action == "mini-player":
            enabled = body.get("enabled")
            state = await asyncio.to_thread(self.controller.call_desktop_hook, "set_mini_player", enabled)
            self.controller.mini_player_mode = bool(state)
            self.controller.emit("desktop_updated", {"mini_player": self.controller.mini_player_mode, "always_on_top": self.controller.always_on_top})
            self.send_json({"mini_player": self.controller.mini_player_mode})
        elif action == "always-on-top":
            enabled = bool(body.get("enabled"))
            self.controller.always_on_top = enabled
            await asyncio.to_thread(self.controller.call_desktop_hook, "set_always_on_top", enabled)
            self.controller.emit("desktop_updated", {"mini_player": self.controller.mini_player_mode, "always_on_top": self.controller.always_on_top})
            self.send_json({"always_on_top": enabled})
        elif action == "boss-hide":
            await asyncio.to_thread(self.controller.call_desktop_hook, "toggle_boss_hide")
            self.send_json({"ok": True})
        elif action == "quit":
            self.send_json({"ok": True})
            threading.Timer(0.06, self.controller.call_desktop_hook, args=("quit_app",)).start()
        elif action == "open-url":
            raw_url = str(body.get("url") or "").strip()
            if raw_url.startswith(("https://", "http://")):
                webbrowser.open(raw_url)
                self.send_json({"ok": True})
            else:
                self.send_json({"error": "Only http(s) URLs are allowed"}, status=400)
        else:
            self.send_json({"error": "Unknown desktop action"}, status=404)


class ThumbnailProxyHandler(BaseApiHandler):
    """Lightweight disk-cached thumbnail proxy to avoid Referer/CORS blocks."""

    async def get(self) -> None:
        url = self.get_query_argument("url", default="")
        if not url.startswith(("http://", "https://")):
            self.set_status(400)
            self.finish()
            return
        cache_dir = self.controller.thumbnails.cache_dir
        key = hashlib.sha1(url.encode("utf-8")).hexdigest()[:24]
        cached_path = cache_dir / f"raw_{key}.img"

        def _fetch() -> tuple[bytes, str]:
            if cached_path.is_file() and cached_path.stat().st_size > 100:
                return cached_path.read_bytes(), "image/jpeg"
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with open_url(req, timeout=5.0, proxy_url=self.controller.config_model.proxy_url) as resp:
                data = resp.read(1_000_000)
                ctype = resp.headers.get("Content-Type") or "image/jpeg"
            if data:
                try:
                    cached_path.write_bytes(data)
                except OSError:
                    pass
            return data, ctype

        try:
            data, ctype = await asyncio.to_thread(_fetch)
            self.set_header("Content-Type", ctype)
            self.set_header("Cache-Control", "public, max-age=86400")
            self.write(data)
        except Exception:
            self.set_status(404)
        self.finish()


class EventsWebSocketHandler(tornado.websocket.WebSocketHandler):
    def initialize(self, server: "LocalApiServer", auth_token: str) -> None:
        self.server = server
        self.auth_token = auth_token

    def check_origin(self, origin: str) -> bool:
        return True

    def open(self) -> None:
        tok = self.get_query_argument("token", default="")
        if not secrets.compare_digest(tok, self.auth_token):
            self.close(code=4001, reason="Unauthorized")
            return
        self.server.register_ws(self)
        try:
            self.write_message(
                json.dumps({"type": "hydrate", "payload": self.server.controller.get_full_state()}, ensure_ascii=False)
            )
        except Exception:
            pass

    def on_close(self) -> None:
        self.server.unregister_ws(self)


class SpaStaticHandler(tornado.web.RequestHandler):
    def initialize(self, dist_dir: Path) -> None:
        self.dist_dir = dist_dir

    def get(self, path: str = "") -> None:
        clean = (path or "").lstrip("/")
        if not clean:
            clean = "index.html"
        target = (self.dist_dir / clean).resolve()
        dist_root = self.dist_dir.resolve()
        if dist_root not in target.parents and target != dist_root / "index.html":
            target = dist_root / "index.html"
        if not target.is_file():
            target = dist_root / "index.html"
        if not target.is_file():
            self.set_status(404)
            self.write("Frontend bundle not found. Run `npm run build` inside `frontend/`.")
            return
        mime, _ = mimetypes.guess_type(str(target))
        self.set_header("Content-Type", mime or "application/octet-stream")
        if clean.startswith("assets/"):
            self.set_header("Cache-Control", "public, max-age=31536000, immutable")
        self.write(target.read_bytes())


class LocalApiServer:
    """Runs Tornado REST + WebSocket + SPA server on 127.0.0.1."""

    def __init__(
        self,
        controller: MMPController,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        auth_token: str | None = None,
        dist_dir: Path | None = None,
    ) -> None:
        self.controller = controller
        self.host = host
        self.requested_port = port
        self.port = port
        self.auth_token = auth_token or secrets.token_urlsafe(24)
        self.dist_dir = dist_dir or resolve_web_dist_dir()
        self._ws_clients: set[EventsWebSocketHandler] = set()
        self._ws_lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._http_server: tornado.httpserver.HTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._controller_listener = self._on_controller_event

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def app_url(self) -> str:
        return f"{self.base_url}/?token={urllib.parse.quote(self.auth_token)}"

    def make_app(self) -> tornado.web.Application:
        auth_kw = {"controller": self.controller, "auth_token": self.auth_token}
        return tornado.web.Application(
            [
                (r"/ws", EventsWebSocketHandler, {"server": self, "auth_token": self.auth_token}),
                (r"/api/state", StateHandler, auth_kw),
                (r"/api/diagnostics", DiagnosticsHandler, auth_kw),
                (r"/api/audio-devices", AudioDevicesHandler, auth_kw),
                (r"/api/search", SearchHandler, auth_kw),
                (r"/api/suggestions", SuggestionsHandler, auth_kw),
                (r"/api/recent-searches", RecentSearchesHandler, auth_kw),
                (r"/api/playback/([a-z-]+)", PlaybackActionHandler, auth_kw),
                (r"/api/queue", QueueHandler, auth_kw),
                (r"/api/queue/([a-z-]+)", QueueActionHandler, auth_kw),
                (r"/api/playlists", PlaylistsHandler, auth_kw),
                (r"/api/playlists/import", PlaylistImportHandler, auth_kw),
                (r"/api/playlists/([^/]+)", PlaylistDetailHandler, auth_kw),
                (r"/api/playlists/([^/]+)/tracks", PlaylistTracksHandler, auth_kw),
                (r"/api/playlists/([^/]+)/tracks/(\d+)", PlaylistTrackItemHandler, auth_kw),
                (r"/api/playlists/([^/]+)/export", PlaylistExportHandler, auth_kw),
                (r"/api/playlists/([^/]+)/([a-z-]+)", PlaylistActionHandler, auth_kw),
                (r"/api/tracks/rematch-(candidates|select)", RematchHandler, auth_kw),
                (r"/api/library", LibraryHandler, auth_kw),
                (r"/api/favorites/toggle", FavoritesToggleHandler, auth_kw),
                (r"/api/downloads", DownloadsHandler, auth_kw),
                (r"/api/downloads/([a-z-]+)", DownloadActionHandler, auth_kw),
                (r"/api/lyrics/current", LyricsHandler, auth_kw),
                (r"/api/local-files", LocalFilesHandler, auth_kw),
                (r"/api/local-files/([a-z-]+)", LocalFilesActionHandler, auth_kw),
                (r"/api/settings", SettingsHandler, auth_kw),
                (r"/api/settings/([a-z-]+)", SettingsActionHandler, auth_kw),
                (r"/api/eq", EqHandler, auth_kw),
                (r"/api/eq/presets", EqPresetHandler, auth_kw),
                (r"/api/eq/presets/(.+)", EqPresetHandler, auth_kw),
                (r"/api/cache/clear", CacheClearHandler, auth_kw),
                (r"/api/updates/(?:check|dismiss)", UpdatesHandler, auth_kw),
                (r"/api/desktop/([a-z-]+)", DesktopActionHandler, auth_kw),
                (r"/api/thumb", ThumbnailProxyHandler, auth_kw),
                (r"/(.*)", SpaStaticHandler, {"dist_dir": self.dist_dir}),
            ]
        )

    def start(self) -> None:
        if self._thread is not None:
            return
        self.controller.subscribe(self._controller_listener)
        self._thread = threading.Thread(target=self._run_server, name="mmp-api", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5.0)

    def _run_server(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        app = self.make_app()
        server = tornado.httpserver.HTTPServer(app)
        sockets = tornado.netutil.bind_sockets(self.requested_port, address=self.host, family=socket.AF_INET)
        server.add_sockets(sockets)
        self.port = sockets[0].getsockname()[1]
        self._http_server = server
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            try:
                server.stop()
            except Exception:
                pass
            try:
                loop.close()
            except Exception:
                pass

    def register_ws(self, ws: EventsWebSocketHandler) -> None:
        with self._ws_lock:
            self._ws_clients.add(ws)

    def unregister_ws(self, ws: EventsWebSocketHandler) -> None:
        with self._ws_lock:
            self._ws_clients.discard(ws)

    def _on_controller_event(self, event_type: str, payload: dict[str, Any]) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        message = json.dumps({"type": event_type, "payload": payload}, ensure_ascii=False)
        try:
            loop.call_soon_threadsafe(self._broadcast_ws, message)
        except RuntimeError:
            return

    def _broadcast_ws(self, message: str) -> None:
        with self._ws_lock:
            clients = list(self._ws_clients)
        for ws in clients:
            try:
                ws.write_message(message)
            except Exception:
                self.unregister_ws(ws)

    def stop(self) -> None:
        self.controller.unsubscribe(self._controller_listener)
        loop = self._loop
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(loop.stop)
            except Exception:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
