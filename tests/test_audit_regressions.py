from __future__ import annotations

import json
import struct
import time
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from mmp.api_server import LocalApiServer
from mmp.config import AppConfig
from mmp.controller import MMPController
from mmp.library import MusicLibrary
from mmp.local_files import LocalFilesService, read_audio_tags
from mmp.models import Track
from mmp.net import build_opener, is_loopback_url
from mmp.playlists import (
    detect_platform_url,
    export_playlist_m3u8,
    parse_apple_music_html,
    parse_m3u_content,
    parse_spotify_embed_html,
)
from mmp.queue_manager import PlaybackQueue, RepeatMode
from mmp.search import AudioStream, StreamExtractor


def _make_controller(tmp_path: Path, monkeypatch) -> tuple[MMPController, MagicMock]:
    monkeypatch.setenv("MMP_CONFIG_DIR", str(tmp_path / "cfg"))
    cfg = AppConfig(download_dir=tmp_path / "dl")
    lib = MusicLibrary(tmp_path / "cfg" / "library.db")
    mock_player = MagicMock()
    mock_player.state.return_value = MagicMock(position=0.0, duration=180.0, paused=False, volume=70)
    mock_player.list_audio_devices.return_value = [{"name": "auto", "description": "Default"}]
    ctrl = MMPController(config=cfg, library=lib, player=mock_player)
    return ctrl, mock_player


def test_shuffle_play_from_list_and_session_restore_preserve_exact_track(tmp_path: Path, monkeypatch) -> None:
    tracks = [
        Track(f"t{i}", f"Song {i}", f"Artist {i}", 180, "YouTube Music", f"https://music.youtube.com/watch?v=t{i}")
        for i in range(10)
    ]
    q = PlaybackQueue()
    q.set_shuffle(True)
    loaded = q.load_tracks(tracks, current_index=5, apply_shuffle=True)
    assert loaded is not None
    assert loaded.id == "t5"
    assert q.current is not None and q.current.id == "t5"
    snap = q.snapshot()
    assert snap.current_index == 0
    assert snap.tracks[0].id == "t5"
    assert {t.id for t in snap.tracks} == {t.id for t in tracks}

    # Session restore with shuffle enabled must NOT scramble order or target track
    q2 = PlaybackQueue()
    q2.set_shuffle(True)
    restored = q2.load_tracks(tracks, current_index=7, apply_shuffle=False)
    assert restored is not None and restored.id == "t7"
    assert [t.id for t in q2.snapshot().tracks] == [t.id for t in tracks]
    assert q2.snapshot().current_index == 7


def test_apple_music_ids_are_deterministic_and_m3u_roundtrips_external_uris() -> None:
    apple_ld = {
        "@type": "MusicPlaylist",
        "name": "Apple Chill",
        "track": [{"name": "Sun", "byArtist": {"name": "Sol"}, "duration": "PT3M15S"}],
    }
    html = f'<script type="application/ld+json">{json.dumps(apple_ld)}</script>'
    url = "https://music.apple.com/us/playlist/chill/pl.1"
    ap1 = parse_apple_music_html(html, url)
    ap2 = parse_apple_music_html(html, url)
    assert ap1.tracks[0].id == ap2.tracks[0].id
    assert ap1.tracks[0].id.startswith("apple:track:")
    # Verify sha1 hex length (20 hex chars) rather than Python hash() integer
    suffix = ap1.tracks[0].id.split("apple:track:", 1)[1]
    assert len(suffix) == 20
    int(suffix, 16)

    # M3U8 export/import round-trip preserves Spotify, Deezer, Apple, and Local URIs
    exported = export_playlist_m3u8(
        "Mixed",
        [
            Track("spotify:track:abc", "Sp Song", "Sp Artist", 200, "Spotify", "spotify:track:abc", external_id="spotify:track:abc"),
            Track("deezer:track:42", "Dz Song", "Dz Artist", 190, "Deezer", "deezer:track:42", external_id="deezer:track:42"),
            ap1.tracks[0],
            Track("local:C:\\music\\a.mp3", "Local Song", "Local Artist", 150, "Local", "local:C:\\music\\a.mp3"),
        ],
    )
    reimported = parse_m3u_content(exported, "Mixed")
    assert len(reimported.tracks) == 4
    assert reimported.tracks[0].webpage_url == "spotify:track:abc"
    assert reimported.tracks[0].is_unresolved_external is True
    assert reimported.tracks[0].source == "Spotify"
    assert reimported.tracks[1].webpage_url == "deezer:track:42"
    assert reimported.tracks[1].source == "Deezer"
    assert reimported.tracks[2].webpage_url == ap1.tracks[0].webpage_url
    assert reimported.tracks[2].source == "Apple Music"
    assert reimported.tracks[3].webpage_url == "local:C:\\music\\a.mp3"
    assert reimported.tracks[3].source == "Local"


def test_detect_platform_url_ignores_youtube_radio_mix_on_single_video() -> None:
    assert detect_platform_url("https://www.youtube.com/watch?v=abc123&list=RDabc123") is None
    assert detect_platform_url("https://music.youtube.com/watch?v=abc123&list=RDAMVMabc123") is None
    assert detect_platform_url("https://www.youtube.com/playlist?list=PL12345")[0] == "youtube"
    assert detect_platform_url("https://www.youtube.com/watch?v=abc123&list=PL12345")[0] == "youtube"


def test_spotify_embed_flags_truncation_at_100_tracks() -> None:
    track_list = [
        {"title": f"Song {i}", "subtitle": "Artist", "duration": 180000, "uri": f"spotify:track:t{i}"}
        for i in range(100)
    ]
    next_data = {
        "props": {"pageProps": {"state": {"data": {"entity": {"name": "Big PL", "trackList": track_list}}}}}
    }
    html = f'<script id="__NEXT_DATA__">{json.dumps(next_data)}</script>'
    pl = parse_spotify_embed_html(html, "playlist", "big", "https://open.spotify.com/playlist/big")
    assert len(pl.tracks) == 100
    assert pl.truncated is True


def test_stream_extractor_cache_respects_quality_and_lru_bound() -> None:
    ext = StreamExtractor(max_cache_size=16)
    ext.stream_quality = "saver"
    s_low = AudioStream(url="https://cdn/low", expires_at=time.time() + 3600)
    ext.cache_stream("https://yt/1", s_low)
    assert ext.get_cached_stream("https://yt/1") == s_low

    # Switching quality must NOT return stale low-bitrate stream
    ext.stream_quality = "best"
    assert ext.get_cached_stream("https://yt/1") is None
    s_hi = AudioStream(url="https://cdn/hi", expires_at=time.time() + 3600)
    ext.cache_stream("https://yt/1", s_hi)
    assert ext.get_cached_stream("https://yt/1") == s_hi

    # LRU bound enforced
    for i in range(25):
        ext.cache_stream(f"https://yt/item{i}", AudioStream(url=f"https://cdn/{i}", expires_at=time.time() + 3600))
    assert len(ext._stream_cache) <= 16


def test_arabic_playlist_export_and_clear_thumbs_and_downloads_clear(tmp_path: Path, monkeypatch) -> None:
    ctrl, _ = _make_controller(tmp_path, monkeypatch)
    dist_dir = tmp_path / "web_dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html></html>", encoding="utf-8")
    server = LocalApiServer(ctrl, port=0, auth_token="tok123", dist_dir=dist_dir)
    server.start()
    try:
        # 1. Arabic playlist export must succeed with RFC 5987 Content-Disposition
        pl = ctrl.create_playlist("موسيقى هادئة للعمل", "Arabic mix")
        tr = Track("ar1", "أغنية جميلة", "فنان عربي", 210, "YouTube Music", "https://music.youtube.com/watch?v=ar1")
        ctrl.add_to_playlist(pl["id"], [tr])
        req = urllib.request.Request(
            f"{server.base_url}/api/playlists/{pl['id']}/export?format=m3u8",
            headers={"X-MMP-Token": "tok123"},
        )
        opener = build_opener(req.full_url)
        with opener.open(req, timeout=5.0) as resp:
            assert resp.status == 200
            cd = resp.headers.get("Content-Disposition") or ""
            assert "filename*=UTF-8''" in cd
            body = resp.read().decode("utf-8")
            assert "فنان عربي - أغنية جميلة" in body

        # 2. Clear thumbs deletes raw_*.img files
        img_file = ctrl.thumbnails.cache_dir / "raw_deadbeef.img"
        img_file.write_bytes(b"\xff\xd8\xff" + b"\x00" * 512)
        assert img_file.exists()
        ctrl.clear_cache("thumbs")
        assert not img_file.exists()

        # 3. Settings import & reset emit settings_updated + eq_updated + call desktop hooks
        events: list[str] = []
        hook_calls: list[str] = []
        ctrl.subscribe(lambda ev, _p: events.append(ev))
        ctrl.register_desktop_hook("reconfigure_hotkeys", lambda **_kw: hook_calls.append("hotkeys"))
        ctrl.register_desktop_hook("set_always_on_top", lambda v: hook_calls.append(f"ontop:{v}"))

        imported_json = json.dumps({"always_on_top": True, "boss_key_shortcut": "Ctrl+Alt+H", "theme": "graphite"})
        res_cfg = ctrl.import_settings_json(imported_json)
        assert res_cfg["theme"] == "graphite"
        assert "settings_updated" in events
        assert "eq_updated" in events
        assert "hotkeys" in hook_calls
        assert "ontop:True" in hook_calls

        events.clear()
        hook_calls.clear()
        ctrl.reset_settings()
        assert "settings_updated" in events
        assert "eq_updated" in events
        assert "hotkeys" in hook_calls
        assert "ontop:False" in hook_calls
    finally:
        server.stop()
        ctrl.shutdown()


def test_auto_skip_unavailable_track_and_queue_remove_current(tmp_path: Path, monkeypatch) -> None:
    ctrl, _ = _make_controller(tmp_path, monkeypatch)
    try:
        t1 = Track("bad1", "Broken Song", "Artist", 180, "YouTube", "https://youtube.com/watch?v=bad1")
        t2 = Track("ok2", "Good Song", "Artist", 180, "YouTube", "https://youtube.com/watch?v=ok2")
        ctrl.queue.load_tracks([t1, t2], current_index=0, apply_shuffle=False)
        ctrl.current_track = t1
        ctrl.playback_status = "playing"

        begun: list[str] = []
        ctrl._begin_playback = lambda tr, **kw: begun.append(tr.id)  # type: ignore[method-assign]

        # Terminal error on t1 should auto-skip to t2
        ctrl._track_retry_count = ctrl.config_model.stream_retries
        ctrl._track_last_retry_pos = 10.0
        ctrl.player._last_position = 10.0
        ctrl._on_player_track_error("Video unavailable")
        assert begun == ["ok2"]
        assert ctrl._consecutive_error_count == 1

        # Removing the currently playing track stops/clears if queue becomes empty
        ctrl.queue.clear()
        ctrl.queue.add(t2)
        ctrl.queue.jump_to(0)
        ctrl.current_track = t2
        ctrl.queue_remove(0)
        assert ctrl.current_track is None
        assert len(ctrl.queue) == 0
    finally:
        ctrl.shutdown()


def test_local_files_reads_id3v2_tags_and_persists_in_sqlite(tmp_path: Path) -> None:
    # Construct a minimal valid MP3 with ID3v2.3 TIT2, TPE1, TALB frames
    def _frame(fid: bytes, text: str) -> bytes:
        payload = b"\x03" + text.encode("utf-8")
        return fid + struct.pack(">I", len(payload)) + b"\x00\x00" + payload

    frames = _frame(b"TIT2", "Bohemian Rhapsody") + _frame(b"TPE1", "Queen") + _frame(b"TALB", "A Night at the Opera")
    sz = len(frames)
    synchsafe = bytes([(sz >> 21) & 0x7F, (sz >> 14) & 0x7F, (sz >> 7) & 0x7F, sz & 0x7F])
    mp3 = tmp_path / "01_track.mp3"
    mp3.write_bytes(b"ID3\x03\x00\x00" + synchsafe + frames + b"\xff\xfb\x90\x00" + b"\x00" * 512)

    title, artist, album = read_audio_tags(mp3)
    assert title == "Bohemian Rhapsody"
    assert artist == "Queen"
    assert album == "A Night at the Opera"

    svc = LocalFilesService()
    tracks, records = svc.scan_folders_with_cache([str(tmp_path)], probe_duration=False)
    assert len(tracks) == 1
    assert tracks[0].title == "Bohemian Rhapsody"
    assert tracks[0].artist == "Queen"
    assert tracks[0].album == "A Night at the Opera"

    lib = MusicLibrary(tmp_path / "lib.db")
    lib.save_local_tracks_cache(records)
    persisted = lib.get_persisted_local_tracks()
    assert len(persisted) == 1
    assert persisted[0].title == "Bohemian Rhapsody"
    assert persisted[0].album == "A Night at the Opera"
    lib.close()


def test_net_loopback_bypasses_proxy() -> None:
    assert is_loopback_url("http://127.0.0.1:8080/stream/abc") is True
    assert is_loopback_url("http://localhost:5000/api/state") is True
    assert is_loopback_url("https://music.youtube.com/youtubei/v1/search") is False
    loopback_opener = build_opener("http://127.0.0.1:9999/test", proxy_url="http://10.0.0.1:8888")
    # ProxyHandler({}) registers no proxy openers on loopback
    assert not any(isinstance(h, urllib.request.ProxyHandler) for h in loopback_opener.handlers)
    remote_opener = build_opener("https://music.youtube.com/test", proxy_url="http://10.0.0.1:8888")
    remote_proxies = [h for h in remote_opener.handlers if isinstance(h, urllib.request.ProxyHandler)]
    assert remote_proxies and remote_proxies[0].proxies.get("https") == "http://10.0.0.1:8888"


def test_resolve_webview_storage_dir_prefers_localappdata(tmp_path: Path, monkeypatch) -> None:
    from mmp.desktop import _resolve_webview_storage_dir

    fake_local = tmp_path / "LocalAppData"
    monkeypatch.setenv("LOCALAPPDATA", str(fake_local))
    chosen = _resolve_webview_storage_dir()
    assert chosen == fake_local / "Voltra" / "webview2"
    assert chosen.is_dir()
