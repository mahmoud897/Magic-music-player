from __future__ import annotations

import wave
from pathlib import Path

from mmp.local_files import LocalFilesService


def _write_wav(path: Path, seconds: float = 1.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(b"\x00\x00" * int(8000 * seconds))


def test_local_files_scanner(tmp_path: Path) -> None:
    music_dir = tmp_path / "Music"
    sub = music_dir / "Artist Folder"
    _write_wav(music_dir / "Daft Punk - Harder Better.wav", seconds=2.0)
    _write_wav(sub / "Solo Track.wav", seconds=1.0)
    (music_dir / "notes.txt").write_text("ignore me", encoding="utf-8")

    svc = LocalFilesService()
    tracks = svc.scan_folders([str(music_dir), str(music_dir)], probe_duration=True)
    assert len(tracks) == 2

    by_title = {t.title: t for t in tracks}
    assert "Harder Better" in by_title
    assert by_title["Harder Better"].artist == "Daft Punk"
    assert by_title["Harder Better"].duration == 2
    assert by_title["Harder Better"].source == "Local"
    assert by_title["Harder Better"].webpage_url.startswith("local:")

    assert "Solo Track" in by_title
    assert by_title["Solo Track"].artist == "Artist Folder"
