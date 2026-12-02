from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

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

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MagicMusicPlayer.MMP.Desktop")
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
    """Bring an already running Magic Music Player window to the foreground."""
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
            if buffer.value.startswith("Magic Music Player"):
                found.append(hwnd)
        return True

    user32.EnumWindows(proc(callback), 0)
    if found:
        user32.ShowWindow(found[0], 9)
        user32.SetForegroundWindow(found[0])
