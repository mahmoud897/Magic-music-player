from __future__ import annotations

import gc
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable

from .config import PROJECT_ROOT
from .logging_config import get_logger

logger = get_logger("platform")
_SINGLE_INSTANCE_MUTEX: int | None = None


def os_start_file(path: Path) -> None:
    """Open a file or folder with the OS default handler."""
    try:
        os.startfile(path)  # type: ignore[attr-defined]
    except AttributeError:
        subprocess.Popen(["xdg-open", str(path)])


def show_in_explorer(file_path: Path | str) -> bool:
    """Highlight a file in Windows Explorer (or open parent folder on POSIX)."""
    path = Path(file_path).resolve()
    if not path.exists():
        return False
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path.parent)])
    return True


def set_windows_app_id() -> None:
    """Set Windows taskbar AppUserModelID for proper icon grouping."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Voltra.MusicPlayer.Desktop")
    except Exception as exc:
        logger.debug("Could not set AppUserModelID: %s", exc)


def acquire_single_instance() -> bool:
    """Acquire a per-session Windows mutex so only one GUI instance launches."""
    global _SINGLE_INSTANCE_MUTEX
    if sys.platform != "win32":
        return True
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _SINGLE_INSTANCE_MUTEX = kernel32.CreateMutexW(None, False, "Local\\MagicMusicPlayerSingleInstance")
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def focus_existing_instance() -> None:
    """Bring an already running Voltra window to the foreground."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[int] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        length = user32.GetWindowTextLengthW(hwnd)
        if length:
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)
            if buffer.value.startswith(("Voltra", "Magic Music Player")):
                found.append(hwnd)
        return True

    user32.EnumWindows(proc(callback), 0)
    if found:
        user32.ShowWindow(found[0], 9)
        user32.SetForegroundWindow(found[0])


def trim_process_memory() -> None:
    """Trigger GC and ask Windows to trim unused working set pages."""
    try:
        gc.collect()
        if sys.platform == "win32":
            import ctypes

            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.kernel32.SetProcessWorkingSetSize(handle, ctypes.c_size_t(-1), ctypes.c_size_t(-1))
    except Exception:
        pass


def resolve_icon_path() -> Path | None:
    candidates = [PROJECT_ROOT / "assets" / "icon.ico"]
    if hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "assets" / "icon.ico")
    for p in candidates:
        if p.exists():
            return p
    return None


def apply_window_icon(hwnd: int, icon_path: Path | None = None) -> bool:
    """Explicitly apply small & big Win32 icons to a window handle (titlebar + taskbar)."""
    if sys.platform != "win32" or not hwnd:
        return False
    path = icon_path or resolve_icon_path()
    if path is None or not path.exists():
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        LR_DEFAULTSIZE = 0x0040
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1

        small_h = user32.LoadImageW(None, str(path), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        big_h = user32.LoadImageW(None, str(path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if small_h:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, small_h)
        if big_h:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, big_h)
        return bool(small_h or big_h)
    except Exception as exc:
        logger.debug("apply_window_icon failed: %s", exc)
        return False


class SystemTrayController:
    """Lightweight Windows system tray icon with playback & visibility controls."""

    def __init__(
        self,
        *,
        on_show: Callable[[], None],
        on_toggle: Callable[[], None],
        on_next: Callable[[], None],
        on_prev: Callable[[], None],
        on_mute: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._on_show = on_show
        self._on_toggle = on_toggle
        self._on_next = on_next
        self._on_prev = on_prev
        self._on_mute = on_mute
        self._on_quit = on_quit
        self._icon = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        try:
            import pystray
            from PIL import Image
        except Exception as exc:
            logger.debug("System tray unavailable: %s", exc)
            return

        icon_path = resolve_icon_path()
        if icon_path is not None:
            image = Image.open(icon_path)
        else:
            image = Image.new("RGBA", (32, 32), (88, 101, 242, 255))

        menu = pystray.Menu(
            pystray.MenuItem("Show / Hide", lambda _icon, _item: self._on_show(), default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Play / Pause", lambda _icon, _item: self._on_toggle()),
            pystray.MenuItem("Next Track", lambda _icon, _item: self._on_next()),
            pystray.MenuItem("Previous Track", lambda _icon, _item: self._on_prev()),
            pystray.MenuItem("Mute / Unmute", lambda _icon, _item: self._on_mute()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda _icon, _item: self._on_quit()),
        )
        self._icon = pystray.Icon("Voltra", image, "Voltra", menu)
        self._thread = threading.Thread(target=self._icon.run, name="mmp-tray", daemon=True)
        self._thread.start()

    def update_tooltip(self, text: str) -> None:
        if self._icon is not None:
            try:
                self._icon.title = (text or "Voltra")[:120]
            except Exception:
                pass

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None


def _parse_hotkey_spec(spec: str) -> tuple[int, int] | None:
    """Parse shortcut strings like 'Ctrl+Shift+M' into (modifiers, vk_code)."""
    parts = [p.strip().lower() for p in (spec or "").split("+") if p.strip()]
    if not parts:
        return None
    mods = 0
    key_part = parts[-1]
    for mod in parts[:-1]:
        if mod in ("ctrl", "control"):
            mods |= 0x0002
        elif mod == "alt":
            mods |= 0x0001
        elif mod == "shift":
            mods |= 0x0004
        elif mod in ("win", "meta"):
            mods |= 0x0008
    if len(key_part) == 1 and key_part.isalnum():
        return mods, ord(key_part.upper())
    f_keys = {f"f{i}": 0x6F + i for i in range(1, 13)}
    if key_part in f_keys:
        return mods, f_keys[key_part]
    return None


class GlobalHotkeyListener:
    """Win32 RegisterHotKey listener for hardware media keys and Boss Key."""

    _ID_PLAY_PAUSE = 101
    _ID_NEXT = 102
    _ID_PREV = 103
    _ID_STOP = 104
    _ID_BOSS = 105

    def __init__(
        self,
        *,
        on_play_pause: Callable[[], None],
        on_next: Callable[[], None],
        on_prev: Callable[[], None],
        on_stop: Callable[[], None],
        on_boss_key: Callable[[], None],
        media_keys_enabled: bool = True,
        boss_key_enabled: bool = True,
        boss_key_shortcut: str = "Ctrl+Shift+M",
    ) -> None:
        self._on_play_pause = on_play_pause
        self._on_next = on_next
        self._on_prev = on_prev
        self._on_stop = on_stop
        self._on_boss_key = on_boss_key
        self._media_keys_enabled = media_keys_enabled
        self._boss_key_enabled = boss_key_enabled
        self._boss_key_shortcut = boss_key_shortcut
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._running = False

    def start(self) -> None:
        if sys.platform != "win32" or self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="mmp-hotkeys", daemon=True)
        self._thread.start()

    def reconfigure(
        self,
        *,
        media_keys_enabled: bool,
        boss_key_enabled: bool,
        boss_key_shortcut: str,
    ) -> None:
        self.stop()
        self._media_keys_enabled = media_keys_enabled
        self._boss_key_enabled = boss_key_enabled
        self._boss_key_shortcut = boss_key_shortcut
        self.start()

    def stop(self) -> None:
        self._running = False
        if sys.platform == "win32" and self._thread_id is not None:
            try:
                import ctypes

                ctypes.windll.user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)  # WM_QUIT
            except Exception:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None
        self._thread_id = None

    def _loop(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()

        registered: list[int] = []
        if self._media_keys_enabled:
            # VK_MEDIA_NEXT_TRACK=0xB0, PREV=0xB1, STOP=0xB2, PLAY_PAUSE=0xB3
            for hid, vk in (
                (self._ID_PLAY_PAUSE, 0xB3),
                (self._ID_NEXT, 0xB0),
                (self._ID_PREV, 0xB1),
                (self._ID_STOP, 0xB2),
            ):
                if user32.RegisterHotKey(None, hid, 0x4000, vk):
                    registered.append(hid)
        if self._boss_key_enabled:
            parsed = _parse_hotkey_spec(self._boss_key_shortcut)
            if parsed:
                mods, vk = parsed
                if user32.RegisterHotKey(None, self._ID_BOSS, mods | 0x4000, vk):
                    registered.append(self._ID_BOSS)

        msg = wintypes.MSG()
        try:
            while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                if msg.message == 0x0312:  # WM_HOTKEY
                    hid = int(msg.wParam)
                    if hid == self._ID_PLAY_PAUSE:
                        self._on_play_pause()
                    elif hid == self._ID_NEXT:
                        self._on_next()
                    elif hid == self._ID_PREV:
                        self._on_prev()
                    elif hid == self._ID_STOP:
                        self._on_stop()
                    elif hid == self._ID_BOSS:
                        self._on_boss_key()
        finally:
            for hid in registered:
                try:
                    user32.UnregisterHotKey(None, hid)
                except Exception:
                    pass
