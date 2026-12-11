from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from mmp.api_server import LocalApiServer
from mmp.config import AppConfig
from mmp.controller import MMPController
from mmp.library import MusicLibrary
from mmp.models import Track


def _req(url: str, *, method: str = "GET", token: str = "", body: dict | None = None) -> tuple[int, str]:
    headers = {}
    if token:
        headers["X-MMP-Token"] = token
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5.0) as resp:
        return resp.status, resp.read().decode("utf-8")


def test_api_server_auth_and_endpoints(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MMP_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")

    dist_dir = tmp_path / "web_dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html><body>MMP UI</body></html>", encoding="utf-8")

    mock_player = MagicMock()
    mock_player.state.return_value = MagicMock(position=12.0, duration=180.0, paused=True, volume=70)
    mock_player.list_audio_devices.return_value = [{"name": "auto", "description": "Default"}]

    cfg = AppConfig(download_dir=tmp_path / "dl")
    lib = MusicLibrary(tmp_path / "cfg" / "library.db")
    ctrl = MMPController(config=cfg, library=lib, player=mock_player)
    server = LocalApiServer(ctrl, port=0, auth_token="secret-test-token", dist_dir=dist_dir)
    server.start()

    try:
        # 1. Unauthorized API call rejected
        with pytest.raises(urllib.error.HTTPError) as exc:
            _req(f"{server.base_url}/api/state")
        assert exc.value.code == 401

        # 2. Static SPA served
        status, html = _req(f"{server.base_url}/")
        assert status == 200
        assert "MMP UI" in html

        # 3. Full state hydration + diagnostics
        status, raw = _req(f"{server.base_url}/api/state", token="secret-test-token")
        assert status == 200
        state = json.loads(raw)
        assert state["settings"]["theme"] == "discord_dark"

        status, diag_raw = _req(f"{server.base_url}/api/diagnostics", token="secret-test-token")
        assert status == 200
        assert "audio_cache_mb" in json.loads(diag_raw)

        # 4. Settings PATCH
        status, patch_raw = _req(
            f"{server.base_url}/api/settings",
            method="PATCH",
            token="secret-test-token",
            body={"theme": "midnight_oled", "max_volume": 120},
        )
        assert status == 200
        patched = json.loads(patch_raw)["settings"]
        assert patched["theme"] == "midnight_oled"
        assert patched["max_volume"] == 120

        # 5. Playlists CRUD + Export
        status, pl_raw = _req(
            f"{server.base_url}/api/playlists",
            method="POST",
            token="secret-test-token",
            body={"name": "Work Jamz", "description": "No ads"},
        )
        assert status == 201
        pid = json.loads(pl_raw)["playlist"]["id"]

        tr = Track("t1", "Song 1", "Artist 1", 200, "YouTube Music", "https://music.youtube.com/watch?v=1").to_dict()
        status, _ = _req(
            f"{server.base_url}/api/playlists/{pid}/tracks",
            method="POST",
            token="secret-test-token",
            body={"tracks": [tr]},
        )
        assert status == 200

        status, m3u_text = _req(f"{server.base_url}/api/playlists/{pid}/export?format=m3u8", token="secret-test-token")
        assert status == 200
        assert "#EXTINF:200,Artist 1 - Song 1" in m3u_text

        # 6. EQ + custom preset
        status, eq_raw = _req(
            f"{server.base_url}/api/eq/presets",
            method="POST",
            token="secret-test-token",
            body={"name": "CustomBass", "gains": [5, 4, 2, 0, 0, 0, 0, 0, 0, 0]},
        )
        assert status == 200
        assert "CustomBass" in json.loads(eq_raw)["custom_presets"]

        # 7. Downloads state includes downloaded_ids
        dl_file = cfg.download_dir / "Artist 1 - Song 1 [t1].mp3"
        dl_file.parent.mkdir(parents=True, exist_ok=True)
        dl_file.write_bytes(b"ID3" + b"\x00" * 8192)
        status, st_raw = _req(f"{server.base_url}/api/state", token="secret-test-token")
        assert status == 200
        assert "t1" in json.loads(st_raw)["downloads"]["downloaded_ids"]

        status, dl_raw = _req(f"{server.base_url}/api/downloads", token="secret-test-token")
        assert status == 200
        assert "t1" in json.loads(dl_raw)["downloaded_ids"]
    finally:
        server.stop()
        ctrl.shutdown()
