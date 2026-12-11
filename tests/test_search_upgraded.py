from __future__ import annotations

from mmp.models import Track
from mmp.search import (
    SearchOptions,
    SearchService,
    normalize_music_text,
    parse_duration_text,
    parse_soundcloud_v2_response,
    parse_view_count_text,
    parse_youtube_innertube_response,
    parse_ytmusic_innertube_response,
)


def test_normalize_arabic_and_english_noise() -> None:
    assert normalize_music_text("أحمد إسلام آية (Official Video)") == "احمد اسلام ايه"
    assert normalize_music_text("فيروز - كيفك إنتَ [Official Audio]") == "فيروز كيفك انت"
    assert normalize_music_text("Bohemian Rhapsody (Remastered) [4K]") == "bohemian rhapsody"


def test_parse_duration_and_views() -> None:
    assert parse_duration_text("3:45") == 225
    assert parse_duration_text("1:02:03") == 3723
    assert parse_duration_text("LIVE") is None
    assert parse_view_count_text("1.2M views") == 1_200_000
    assert parse_view_count_text("850K views") == 850_000


def test_parse_ytmusic_and_youtube_innertube_responses() -> None:
    ytm_payload = {
        "contents": {
            "musicResponsiveListItemRenderer": {
                "playlistItemData": {"videoId": "abc123"},
                "flexColumns": [
                    {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Midnight City"}]}}},
                    {
                        "musicResponsiveListItemFlexColumnRenderer": {
                            "text": {
                                "runs": [
                                    {"text": "M83"},
                                    {"text": " • "},
                                    {"text": "Hurry Up, We're Dreaming"},
                                    {"text": " • "},
                                    {"text": "4:03"},
                                ]
                            }
                        }
                    },
                ],
                "thumbnail": {"musicThumbnailRenderer": {"thumbnail": {"thumbnails": [{"url": "https://img/ytm.jpg"}]}}},
            }
        }
    }
    ytm_tracks = parse_ytmusic_innertube_response(ytm_payload, limit=5)
    assert len(ytm_tracks) == 1
    assert ytm_tracks[0].title == "Midnight City"
    assert ytm_tracks[0].artist == "M83"
    assert ytm_tracks[0].album == "Hurry Up, We're Dreaming"
    assert ytm_tracks[0].duration == 243
    assert ytm_tracks[0].source == "YouTube Music"

    yt_payload = {
        "contents": {
            "videoRenderer": {
                "videoId": "xyz789",
                "title": {"runs": [{"text": "Live Session"}]},
                "ownerText": {"runs": [{"text": "Channel"}]},
                "lengthText": {"simpleText": "5:10"},
                "viewCountText": {"simpleText": "2.5M views"},
                "thumbnail": {"thumbnails": [{"url": "https://img/yt.jpg"}]},
            }
        }
    }
    yt_tracks = parse_youtube_innertube_response(yt_payload, limit=5)
    assert len(yt_tracks) == 1
    assert yt_tracks[0].duration == 310
    assert yt_tracks[0].views == 2_500_000


def test_parse_soundcloud_v2_filters_go_plus_previews() -> None:
    sc_payload = {
        "collection": [
            {
                "id": 111,
                "title": "Full Free Track",
                "permalink_url": "https://soundcloud.com/a/full",
                "duration": 210_000,
                "full_duration": 210_000,
                "policy": "ALLOW",
                "playback_count": 4200,
                "artwork_url": "https://i1.sndcdn.com/artworks-1-large.jpg",
                "user": {"username": "Artist A"},
            },
            {
                "id": 222,
                "title": "Go+ Preview Track",
                "permalink_url": "https://soundcloud.com/b/snip",
                "duration": 30_000,
                "full_duration": 240_000,
                "policy": "SNIP",
                "user": {"username": "Artist B"},
            },
        ]
    }
    tracks = parse_soundcloud_v2_response(sc_payload, limit=10)
    assert len(tracks) == 2
    assert tracks[0].is_preview is False
    assert tracks[0].thumbnail_url == "https://i1.sndcdn.com/artworks-1-t500x500.jpg"
    assert tracks[1].is_preview is True

    svc = SearchService()
    merged = svc._filter_and_score_tracks(tracks, "track", SearchOptions())
    assert len(merged) == 1
    assert merged[0].id == "111"


def test_deduplication_and_duration_filters() -> None:
    svc = SearchService()
    yt = Track("1", "Song Name (Official Video)", "Artist", 200, "YouTube", "https://yt/1", views=100)
    ytm = Track("2", "Song Name", "Artist", 201, "YouTube Music", "https://ytm/2", views=500)
    short_yt = Track("3", "Clip", "Artist", 35, "YouTube", "https://yt/3", views=50)
    long_sc = Track("4", "Long DJ Mix", "DJ", 900, "SoundCloud", "https://sc/4", views=9000)

    res = svc._filter_and_score_tracks(
        [yt, ytm, short_yt, long_sc],
        "song",
        SearchOptions(deduplicate=True, exclude_shorts=True, sort_by="views"),
    )
    # short_yt excluded (<62s), yt deduplicated in favor of ytm, sorted by views desc
    assert [t.id for t in res] == ["4", "2"]
