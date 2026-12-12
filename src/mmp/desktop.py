from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from . import __version__
from .api_server import LocalApiServer
from .config import ensure_dir, get_app_dir
from .controller import MMPController
from .logging_config import get_logger, setup_logging
from .platform_win32 import (
    GlobalHotkeyListener,
    SystemTrayController,
    acquire_single_instance,
    apply_window_icon,
    focus_existing_instance,
    resolve_icon_path,
    set_windows_app_id,
    trim_process_memory,
)

logger = get_logger("desktop")


def _resolve_webview_storage_dir() -> Path | None:
    """Pick a guaranteed-writable WebView2 user-data directory.

    Microsoft Edge WebView2 recommends %LOCALAPPDATA% (outside the portable exe
    folder) to avoid antivirus/sandbox locks and pywebview's WinError 183 bug
    when os.makedirs runs without exist_ok=True.
    """
    candidates: list[Path] = []
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "Voltra" / "webview2")
    candidates.append(get_app_dir() / "webview2")
    candidates.append(Path(tempfile.gettempdir()) / "Voltra" / "webview2")

    for candidate in candidates:
        try:
            ensure_dir(candidate)
            c_str = str(candidate)
            if os.path.exists(c_str) and os.path.isdir(c_str) and os.access(c_str, os.W_OK):
                probe = candidate / ".wv2_probe"
                probe.write_text("", encoding="utf-8")
                probe.unlink(missing_ok=True)
                return candidate
        except OSError as exc:
            logger.debug("WebView2 storage candidate unusable (%s): %s", candidate, exc)
    return None


def run_desktop_app(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Voltra Music Player")
    parser.add_argument("--web", action="store_true", help="Run local web server only without opening WebView window.")
    parser.add_argument("--port", type=int, default=0, help="Port for local server (default: auto).")
    parser.add_argument("--minimized", action="store_true", help="Start minimized.")
    args, _ = parser.parse_known_args(argv)

    set_windows_app_id()

    if not args.web and not acquire_single_instance():
        focus_existing_instance()
        return 0

    setup_logging()

    controller = MMPController()
    server = LocalApiServer(controller, port=args.port)
    server.start()
    logger.info("Voltra API server listening on %s", server.base_url)

    if args.web:
        print(f"Voltra Web UI: {server.app_url}", flush=True)
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            pass
        finally:
            server.stop()
            controller.shutdown()
        return 0

    import webview

    state = {
        "window": None,
        "hidden": bool(args.minimized or controller.config_model.start_minimized),
        "mini": False,
        "normal_size": (1260, 790),
        "quitting": False,
    }

    def show_window() -> None:
        win = state["window"]
        if win is None:
            return
        try:
            win.show()
            win.restore()
            state["hidden"] = False
        except Exception as exc:
            logger.debug("show_window error: %s", exc)

    def hide_window() -> None:
        win = state["window"]
        if win is None:
            return
        try:
            win.hide()
            state["hidden"] = True
            trim_process_memory()
        except Exception as exc:
            logger.debug("hide_window error: %s", exc)

    def toggle_window() -> None:
        if state["hidden"]:
            show_window()
        else:
            hide_window()

    def boss_hide() -> None:
        if state["hidden"]:
            show_window()
        else:
            if controller.playback_status == "playing":
                controller.pause()
            hide_window()

    def quit_app() -> None:
        if state["quitting"]:
            return
        state["quitting"] = True
        win = state["window"]
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass

    def pick_folder(initial: str | None = None) -> str | None:
        win = state["window"]
        if win is None:
            return None
        try:
            result = win.create_file_dialog(webview.FOLDER_DIALOG, directory=initial or "")
            if result and len(result) > 0:
                return str(result[0])
        except Exception as exc:
            logger.debug("pick_folder error: %s", exc)
        return None

    def pick_file() -> dict[str, Any] | None:
        win = state["window"]
        if win is None:
            return None
        try:
            result = win.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=("Playlist files (*.m3u;*.m3u8;*.json)", "All files (*.*)"),
            )
            if result and len(result) > 0:
                p = Path(result[0])
                return {"path": str(p), "filename": p.name, "content": p.read_text(encoding="utf-8", errors="replace")}
        except Exception as exc:
            logger.debug("pick_file error: %s", exc)
        return None

    def set_mini_player(enabled: bool | None = None) -> bool:
        win = state["window"]
        target = (not state["mini"]) if enabled is None else bool(enabled)
        state["mini"] = target
        if win is not None:
            try:
                if target:
                    state["normal_size"] = (win.width, win.height)
                    win.on_top = True
                    win.resize(400, 128)
                else:
                    win.on_top = controller.always_on_top
                    w, h = state["normal_size"]
                    win.resize(max(960, w), max(620, h))
            except Exception as exc:
                logger.debug("set_mini_player resize error: %s", exc)
        return target

    def set_always_on_top(enabled: bool) -> None:
        win = state["window"]
        if win is not None:
            try:
                win.on_top = bool(enabled)
            except Exception:
                pass

    tray = SystemTrayController(
        on_show=toggle_window,
        on_toggle=controller.toggle_pause,
        on_next=controller.next_track,
        on_prev=controller.prev_track,
        on_mute=controller.toggle_mute,
        on_quit=quit_app,
    )

    hotkeys = GlobalHotkeyListener(
        on_play_pause=controller.toggle_pause,
        on_next=controller.next_track,
        on_prev=controller.prev_track,
        on_stop=controller.stop,
        on_boss_key=boss_hide,
        media_keys_enabled=controller.config_model.global_media_keys,
        boss_key_enabled=controller.config_model.boss_key_enabled,
        boss_key_shortcut=controller.config_model.boss_key_shortcut,
    )

    controller.register_desktop_hook("pick_folder", pick_folder)
    controller.register_desktop_hook("pick_file", pick_file)
    controller.register_desktop_hook("set_mini_player", set_mini_player)
    controller.register_desktop_hook("set_always_on_top", set_always_on_top)
    controller.register_desktop_hook("toggle_boss_hide", boss_hide)
    controller.register_desktop_hook("quit_app", quit_app)
    controller.register_desktop_hook("tray_tooltip", tray.update_tooltip)
    controller.register_desktop_hook("reconfigure_hotkeys", hotkeys.reconfigure)

    window = webview.create_window(
        title=f"Voltra v{__version__}",
        url=server.app_url,
        width=1260,
        height=790,
        min_size=(380, 118),
        background_color="#1e1f22",
        on_top=controller.config_model.always_on_top,
        hidden=state["hidden"],
        text_select=True,
    )
    state["window"] = window

    def on_closing() -> bool:
        if not state["quitting"] and controller.config_model.close_to_tray:
            hide_window()
            return False  # Prevent window destruction, stay in tray
        return True

    def on_minimized() -> None:
        if controller.config_model.minimize_to_tray:
            hide_window()

    icon_path = resolve_icon_path()

    def on_shown() -> None:
        if icon_path is None:
            return
        try:
            native = getattr(window, "native", None)
            if native is not None and hasattr(native, "Handle"):
                apply_window_icon(int(native.Handle.ToInt64()), icon_path)
        except Exception as exc:
            logger.debug("on_shown icon apply skipped: %s", exc)

    window.events.closing += on_closing
    window.events.minimized += on_minimized
    window.events.shown += on_shown

    tray.start()
    hotkeys.start()

    try:
        storage_dir = _resolve_webview_storage_dir()
        start_kwargs: dict[str, Any] = {
            "gui": "edgechromium",
            "private_mode": storage_dir is None,
        }
        if storage_dir is not None:
            start_kwargs["storage_path"] = str(storage_dir)
        if icon_path is not None:
            start_kwargs["icon"] = str(icon_path)
        try:
            webview.start(**start_kwargs)
        except Exception as exc:
            if "storage path" in str(exc).lower() and not start_kwargs.get("private_mode"):
                logger.warning("WebView2 storage_path failed (%s); falling back to private_mode=True", exc)
                fallback_kwargs = dict(start_kwargs)
                fallback_kwargs.pop("storage_path", None)
                fallback_kwargs["private_mode"] = True
                webview.start(**fallback_kwargs)
            else:
                raise
    finally:
        hotkeys.stop()
        tray.stop()
        server.stop()
        controller.shutdown()

    return 0
