from __future__ import annotations

import io
import json
from unittest.mock import MagicMock

import pytest

from mmp.api_server import LocalApiServer
from mmp.config import AppConfig
from mmp.net import open_url
from mmp.updater import (
    UpdateCheckerService,
    UpdateInfo,
    is_newer_version,
    parse_github_release_payload,
    parse_version,
)


def test_parse_version_and_comparison():
    assert parse_version("v2.0.0") == (2, 0, 0)
    assert parse_version("V1.01") == (1, 1)
    assert parse_version("2.1.3-beta.1") == (2, 1, 3)
    assert parse_version("") == (0,)

    assert is_newer_version("V1.01", "V1.0") is True
    assert is_newer_version("v2.0.0", "V1.01") is True
    assert is_newer_version("2.0.1", "2.0.0") is True
    assert is_newer_version("2.0.0", "2.0.0") is False
    assert is_newer_version("1.9.9", "2.0.0") is False


def test_parse_github_release_payload_selects_zip_asset():
    payload = {
        "tag_name": "v2.1.0",
        "name": "Voltra v2.1.0",
        "body": "## Highlights\n- Faster search\n- Better EQ",
        "html_url": "https://github.com/mahmoud897/Magic-music-player/releases/tag/v2.1.0",
        "published_at": "2026-12-20T12:00:00Z",
        "assets": [
            {"name": "checksums.txt", "browser_download_url": "https://example.com/checksums.txt"},
            {
                "name": "Voltra-v2.1.0-Windows-x64.zip",
                "browser_download_url": "https://example.com/Voltra-v2.1.0-Windows-x64.zip",
            },
        ],
    }
    info = parse_github_release_payload(payload, current_version="2.0.0")
    assert info.update_available is True
    assert info.latest_version == "2.1.0"
    assert info.download_url == "https://example.com/Voltra-v2.1.0-Windows-x64.zip"
    assert info.release_url == payload["html_url"]


def test_parse_github_release_payload_fallback_to_release_url():
    payload = {
        "tag_name": "v2.0.0",
        "name": "Voltra v2.0.0",
        "body": "Initial Voltra release",
        "html_url": "https://github.com/mahmoud897/Magic-music-player/releases/tag/v2.0.0",
        "assets": [],
    }
    info = parse_github_release_payload(payload, current_version="2.0.0")
    assert info.update_available is False
    assert info.download_url == payload["html_url"]


def test_update_checker_service_caching_and_error_handling(monkeypatch):
    calls = {"count": 0}

    def fake_open_url(req, timeout=8.0, proxy_url=""):
        calls["count"] += 1
        body = json.dumps(
            {
                "tag_name": f"v2.{calls['count']}.0",
                "name": f"Voltra v2.{calls['count']}.0",
                "body": "Notes",
                "html_url": "https://github.com/mahmoud897/Magic-music-player/releases/latest",
                "assets": [],
            }
        ).encode("utf-8")
        return io.BytesIO(body)

    monkeypatch.setattr("mmp.updater.open_url", fake_open_url)
    svc = UpdateCheckerService(current_version="2.0.0", cache_ttl_sec=600.0)

    first = svc.check_sync(force=False)
    second = svc.check_sync(force=False)
    assert calls["count"] == 1
    assert first.latest_version == "2.1.0"
    assert second.latest_version == "2.1.0"

    third = svc.check_sync(force=True)
    assert calls["count"] == 2
    assert third.latest_version == "2.2.0"

    def failing_open_url(req, timeout=8.0, proxy_url=""):
        raise OSError("network unreachable")

    monkeypatch.setattr("mmp.updater.open_url", failing_open_url)
    err_info = svc.check_sync(force=True)
    assert err_info.update_available is False
    assert err_info.error and "network unreachable" in err_info.error


def test_updates_api_endpoints_and_open_url_validation(monkeypatch):
    mock_ctrl = MagicMock()
    mock_ctrl.config_model = AppConfig()
    sample_update = UpdateInfo(
        current_version="2.0.0",
        latest_version="2.1.0",
        update_available=True,
        release_name="Voltra v2.1.0",
        release_notes="Fixes",
        release_url="https://github.com/mahmoud897/Magic-music-player/releases/tag/v2.1.0",
        download_url="https://github.com/mahmoud897/Magic-music-player/releases/download/v2.1.0/Voltra.zip",
        published_at="2026-12-20T00:00:00Z",
        checked_at=123456.0,
    )

    def fake_check(force=False):
        return sample_update.to_dict()

    mock_ctrl.check_for_updates = fake_check
    mock_ctrl.dismiss_update = MagicMock()
    mock_ctrl.add_event_listener = MagicMock()
    mock_ctrl.remove_event_listener = MagicMock()

    server = LocalApiServer(mock_ctrl, port=0, auth_token="test-token")
    server.start()
    try:
        headers = {"X-MMP-Token": "test-token"}
        import urllib.error
        import urllib.request

        # GET /api/updates/check
        req = urllib.request.Request(f"{server.base_url}/api/updates/check?force=1", headers=headers)
        with open_url(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data["update_available"] is True
        assert data["latest_version"] == "2.1.0"

        # POST /api/updates/dismiss
        req2 = urllib.request.Request(
            f"{server.base_url}/api/updates/dismiss",
            data=json.dumps({"version": "2.1.0"}).encode("utf-8"),
            headers={**headers, "Content-Type": "application/json"},
            method="POST",
        )
        with open_url(req2, timeout=5) as resp:
            data2 = json.loads(resp.read().decode("utf-8"))
        assert data2["ok"] is True
        mock_ctrl.dismiss_update.assert_called_once_with("2.1.0")

        # POST /api/desktop/open-url rejects non-http schemes
        opened: list[str] = []
        monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
        bad_req = urllib.request.Request(
            f"{server.base_url}/api/desktop/open-url",
            data=json.dumps({"url": "file:///C:/Windows/win.ini"}).encode("utf-8"),
            headers={**headers, "Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            open_url(bad_req, timeout=5)
        assert exc_info.value.code == 400
        assert opened == []

        good_req = urllib.request.Request(
            f"{server.base_url}/api/desktop/open-url",
            data=json.dumps({"url": "https://github.com/mahmoud897/Magic-music-player"}).encode("utf-8"),
            headers={**headers, "Content-Type": "application/json"},
            method="POST",
        )
        with open_url(good_req, timeout=5) as resp:
            ok_data = json.loads(resp.read().decode("utf-8"))
        assert ok_data["ok"] is True
        assert opened == ["https://github.com/mahmoud897/Magic-music-player"]

        # POST /api/desktop/quit returns ok and schedules quit_app hook
        quit_req = urllib.request.Request(
            f"{server.base_url}/api/desktop/quit",
            data=b"{}",
            headers={**headers, "Content-Type": "application/json"},
            method="POST",
        )
        with open_url(quit_req, timeout=5) as resp:
            quit_data = json.loads(resp.read().decode("utf-8"))
        assert quit_data["ok"] is True
    finally:
        server.stop()
