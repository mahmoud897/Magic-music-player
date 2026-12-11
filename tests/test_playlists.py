from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from mmp.library import MusicLibrary
from mmp.models import Track
from mmp.playlists import (
    TrackMatchResolver,
    detect_platform_url,
    export_playlist_json,
    export_playlist_m3u8,
    parse_apple_music_html,
    parse_deezer_payload,
    parse_m3u_content,
    parse_spotify_embed_html,
)


def test_detect_platform_urls() -> None:
    assert detect_platform_url("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M") == (
        "spotify",
        "playlist",
        "37i9dQZF1DXcBWIGoYBM5M",
    )
    assert detect_platform_url("https://spotify.link/AbCdEf123")[0] == "spotify_short"
    assert detect_platform_url("https://www.deezer.com/us/playlist/908622995") == (
        "deezer",
        "playlist",
        "908622995",
    )
    assert detect_platform_url("https://music.apple.com/us/playlist/todays-hits/pl.f4d106fed2bd41148aaacabb133eb5e0")[0] == "apple_music"
    assert detect_platform_url("https://music.youtube.com/playlist?list=PL123")[0] == "ytmusic"
    assert detect_platform_url("https://www.youtube.com/playlist?list=PL123")[0] == "youtube"
    assert detect_platform_url("https://soundcloud.com/user/sets/chill")[0] == "soundcloud"
    assert detect_platform_url("just a search query") is None


def test_parse_spotify_deezer_apple_and_m3u() -> None:
    next_data = {
        "props": {
            "pageProps": {
                "state": {
                    "data": {
                        "entity": {
                            "name": "Office Focus",
                            "subtitle": "Calm beats",
                            "visualIdentity": {"image": [{"url": "https://img/cover.jpg"}]},
                            "trackList": [
                                {"title": "Track One", "subtitle": "Artist A", "duration": 185000, "uri": "spotify:track:t1"},
                                {"title": "Track Two", "subtitle": "Artist B", "duration": 210000, "uri": "spotify:track:t2"},
                            ],
                        }
                    }
                }
            }
        }
    }
    html = f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(next_data)}</script></html>'
    sp = parse_spotify_embed_html(html, "playlist", "pl1", "https://open.spotify.com/playlist/pl1")
    assert sp.name == "Office Focus"
    assert len(sp.tracks) == 2
    assert sp.tracks[0].is_unresolved_external is True
    assert sp.tracks[0].duration == 185

    dz = parse_deezer_payload(
        {
            "title": "Deezer Mix",
            "tracks": {
                "data": [
                    {
                        "id": 99,
                        "title": "Dz Song",
                        "duration": 190,
                        "artist": {"name": "Dz Artist"},
                        "album": {"title": "Dz Album", "cover_big": "https://img/dz.jpg"},
                    }
                ]
            },
        },
        "playlist",
        "https://www.deezer.com/playlist/99",
    )
    assert dz.name == "Deezer Mix"
    assert dz.tracks[0].source == "Deezer"

    apple_ld = {
        "@type": "MusicPlaylist",
        "name": "Apple Chill",
        "track": [{"name": "Sun", "byArtist": {"name": "Sol"}, "duration": "PT3M15S"}],
    }
    ap = parse_apple_music_html(
        f'<script type="application/ld+json">{json.dumps(apple_ld)}</script>',
        "https://music.apple.com/us/playlist/chill/pl.1",
    )
    assert ap.name == "Apple Chill"
    assert ap.tracks[0].duration == 195

    m3u = export_playlist_m3u8("My Mix", [Track("1", "Song", "Artist", 180, "YouTube", "https://yt/1")])
    parsed_m3u = parse_m3u_content(m3u, "My Mix")
    assert len(parsed_m3u.tracks) == 1
    assert parsed_m3u.tracks[0].title == "Song"
    assert parsed_m3u.tracks[0].artist == "Artist"

    exported_json = json.loads(export_playlist_json("My Mix", "Desc", parsed_m3u.tracks))
    assert exported_json["name"] == "My Mix"
    assert len(exported_json["tracks"]) == 1


def test_library_playlists_reorder_and_resolver(tmp_path: Path) -> None:
    lib = MusicLibrary(tmp_path / "lib.db")
    pl = lib.create_playlist("Work Mix", "Focus", source_platform="spotify", source_url="https://open.spotify.com/playlist/1")
    t1 = Track("sp1", "One", "Artist", 180, "Spotify", "spotify:track:1", external_id="spotify:track:1")
    t2 = Track("sp2", "Two", "Artist", 200, "Spotify", "spotify:track:2", external_id="spotify:track:2")
    lib.add_tracks_to_playlist(pl.id, [t1, t2])
    assert [t.id for t in lib.get_playlist_tracks(pl.id)] == ["sp1", "sp2"]

    assert lib.reorder_playlist_track(pl.id, 0, 1) is True
    assert [t.id for t in lib.get_playlist_tracks(pl.id)] == ["sp2", "sp1"]

    lib.record_play(t1)
    lib.record_play(t1)
    assert lib.most_played(5)[0].id == "sp1"

    lib.save_custom_eq_preset("Work Warm", [2.0, 1.0, 0, 0, 0, 0, 0, 0, -1.0, -2.0])
    assert "Work Warm" in lib.list_custom_eq_presets()
    assert lib.delete_custom_eq_preset("Work Warm") is True

    # TrackMatchResolver prefers studio YT Music over live version and caches it in SQLite
    mock_search = MagicMock()
    mock_search.proxy_url = ""
    mock_search.timeout_sec = 10.0
    cand_live = Track("v1", "One (Live Acoustic)", "Artist", 180, "YouTube", "https://yt/live")
    cand_studio = Track("v2", "One", "Artist", 181, "YouTube Music", "https://ytm/studio")
    mock_search.search = AsyncMock(return_value=[cand_live, cand_studio])

    resolver = TrackMatchResolver(mock_search, lib)
    loop = asyncio.new_event_loop()
    resolved = loop.run_until_complete(resolver.resolve_playable(t1))
    assert resolved.webpage_url == "https://ytm/studio"
    # Second call hits SQLite cache without calling search again
    resolved2 = loop.run_until_complete(resolver.resolve_playable(t1))
    loop.close()
    assert resolved2.webpage_url == "https://ytm/studio"
    assert mock_search.search.call_count == 1
    lib.close()


def test_offline_download_discovery_and_playback(tmp_path: Path, monkeypatch) -> None:
    from mmp.config import AppConfig
    from mmp.controller import MMPController

    monkeypatch.setenv("MMP_CONFIG_DIR", str(tmp_path / "cfg"))
    dl_dir = tmp_path / "dl"
    dl_dir.mkdir(parents=True)

    cfg = AppConfig(download_dir=dl_dir)
    lib = MusicLibrary(tmp_path / "cfg" / "library.db")
    mock_player = MagicMock()
    mock_player.state.return_value = MagicMock(position=0.0, duration=180.0, paused=False, volume=70)
    mock_search = MagicMock()
    mock_extractor = MagicMock()

    ctrl = MMPController(
        config=cfg,
        library=lib,
        player=mock_player,
        search_service=mock_search,
        stream_extractor=mock_extractor,
    )
    try:
        # Simulate Spotify track previously matched to YouTube ID `yt_offline_99` and downloaded
        sp_track = Track(
            id="spotify:track:sp99",
            title="Offline Song",
            artist="Artist",
            duration=180,
            source="Spotify",
            webpage_url="spotify:track:sp99",
            external_id="spotify:track:sp99",
        )
        yt_resolved = Track(
            id="yt_offline_99",
            title="Offline Song",
            artist="Artist",
            duration=180,
            source="YouTube Music",
            webpage_url="https://music.youtube.com/watch?v=yt_offline_99",
        )
        lib.save_resolved_source("spotify:track:sp99", yt_resolved)

        # Drop an existing downloaded MP3 matching [yt_offline_99] in download_dir
        offline_mp3 = dl_dir / "Artist - Offline Song [yt_offline_99].mp3"
        offline_mp3.write_bytes(b"ID3" + b"\x00" * 8192)

        # Bracket-ID discovery must find it and include both yt_offline_99 and spotify:track:sp99
        found = ctrl.find_downloaded_file(sp_track)
        assert found == offline_mp3
        dl_ids = ctrl.get_downloaded_ids()
        assert "yt_offline_99" in dl_ids
        assert "spotify:track:sp99" in dl_ids

        # Playing the Spotify track must play the local MP3 offline without network extraction!
        ctrl.play_track(sp_track)
        mock_player.play.assert_called_once()
        call_args, call_kwargs = mock_player.play.call_args
        assert call_args[0] == str(offline_mp3)
        assert call_kwargs["is_local_file"] is True
        assert ctrl.playing_offline is True
        mock_extractor.get_audio_stream.assert_not_called()
    finally:
        ctrl.shutdown()
