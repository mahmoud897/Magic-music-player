from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from unittest.mock import MagicMock, patch

import customtkinter as ctk

from mmp.arabic import contains_arabic, display_text
from mmp.cache_manager import AudioCacheManager
from mmp.models import Track
from mmp.player import EQ_PRESETS, AudioPlayer
from mmp.search import YDL_BASE_OPTIONS, _create_ydl


def test_startup_does_not_eagerly_import_ytdlp_or_bidi() -> None:
    src_dir = Path(__file__).resolve().parents[1] / "src"
    code = (
        "import sys\n"
        f"sys.path.insert(0, r'{src_dir}')\n"
        "import mmp.app\n"
        "assert 'yt_dlp' not in sys.modules, 'yt_dlp imported eagerly'\n"
        "assert 'arabic_reshaper' not in sys.modules, 'arabic_reshaper imported eagerly'\n"
        "assert 'bidi' not in sys.modules, 'bidi imported eagerly'\n"
        "print('LAZY_OK')\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=20)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "LAZY_OK" in proc.stdout


def test_arabic_fast_ascii_path_and_lazy_shaping() -> None:
    src_dir = Path(__file__).resolve().parents[1] / "src"
    code = (
        "import sys\n"
        f"sys.path.insert(0, r'{src_dir}')\n"
        "from mmp.arabic import contains_arabic, display_text\n"
        "assert contains_arabic('Radiohead - Creep (2026)') is False\n"
        "assert display_text('Plain English Title') == 'Plain English Title'\n"
        "assert 'arabic_reshaper' not in sys.modules\n"
        "assert 'bidi' not in sys.modules\n"
        "shaped = display_text('فيروز')\n"
        "assert shaped != 'فيروز'\n"
        "assert 'arabic_reshaper' in sys.modules\n"
        "assert 'bidi' in sys.modules\n"
        "print('ARABIC_OK')\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=20)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "ARABIC_OK" in proc.stdout


def test_flat_eq_bypasses_lavfi_filter_and_nonzero_applies() -> None:
    with patch("mpv.MPV"):
        player = AudioPlayer()
        player._mpv.af = ""

        # Flat EQ should leave af empty (no 10-band biquad lavfi overhead)
        player.set_equalizer(EQ_PRESETS["Flat"])
        assert player._mpv.af == ""

        # Non-zero EQ should attach the lavfi filter graph
        player.set_equalizer(EQ_PRESETS["Rock"])
        assert "lavfi=[" in str(player._mpv.af)

        # Returning to Flat should clear af back to empty
        player.set_equalizer(EQ_PRESETS["Flat"])
        assert player._mpv.af == ""


def test_audio_cache_duration_probe_memoized(tmp_path: Path) -> None:
    cache = AudioCacheManager(cache_dir=tmp_path / "cache")
    src = tmp_path / "sample.mp3"
    src.write_bytes(b"A" * 8192)
    cache.put_file("track_memo", src)

    with patch("mmp.downloader.probe_audio_duration", return_value=240.0) as mock_probe:
        for _ in range(5):
            found = cache.get_cached_audio("track_memo", expected_duration=200.0)
            assert found is not None
        assert mock_probe.call_count == 1


def test_create_ydl_uses_targeted_extractors_for_yt_and_sc() -> None:
    yt_ydl = _create_ydl(YDL_BASE_OPTIONS, "ytsearch6:fairuz")
    sc_ydl = _create_ydl(YDL_BASE_OPTIONS, "scsearch6:fairuz")
    assert len(yt_ydl._ies) <= 4
    assert len(sc_ydl._ies) <= 4


def test_track_row_lightweight_widgets_and_theme_repaint(tmp_path: Path) -> None:
    src_dir = Path(__file__).resolve().parents[1] / "src"
    code = (
        "import os, sys, tkinter as tk\n"
        f"sys.path.insert(0, r'{src_dir}')\n"
        "from pathlib import Path\n"
        "from unittest.mock import MagicMock\n"
        "import customtkinter as ctk\n"
        "import mmp.app, mmp.config\n"
        "from mmp.models import Track\n"
        f"os.environ['MMP_CONFIG_DIR'] = r'{tmp_path}'\n"
        f"mmp.config.APP_DIR = Path(r'{tmp_path}')\n"
        f"mmp.app.APP_DIR = Path(r'{tmp_path}')\n"
        "mmp.app.AudioPlayer = MagicMock\n"
        "app = mmp.app.MagicMusicPlayerApp()\n"
        "app.withdraw()\n"
        "t = Track(id='r1', title='Song', artist='Artist', duration=180, source='YouTube', webpage_url='https://example.test/1')\n"
        "app.last_results = [t]\n"
        "app._render_search_results()\n"
        "app.update_idletasks()\n"
        "row = app.search_view.results_frame.winfo_children()[0]\n"
        "assert row.cget('bg_color') == app.palette.bg\n"
        "assert row.cget('fg_color') == app.palette.surface_alt\n"
        "st = row._mmp_state\n"
        "assert isinstance(st['title_label'], tk.Label) and not isinstance(st['title_label'], ctk.CTkBaseClass)\n"
        "assert isinstance(st['artist_label'], tk.Label) and not isinstance(st['artist_label'], ctk.CTkBaseClass)\n"
        "assert isinstance(st['duration_label'], tk.Label) and not isinstance(st['duration_label'], ctk.CTkBaseClass)\n"
        "app._cycle_theme()\n"
        "app.update_idletasks()\n"
        "assert row.cget('bg_color') == app.palette.bg\n"
        "assert row.cget('fg_color') == app.palette.surface_alt\n"
        "assert st['title_label'].cget('fg') == app.palette.text\n"
        "app._on_close()\n"
        "print('ROW_OK')\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=20)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "ROW_OK" in proc.stdout
