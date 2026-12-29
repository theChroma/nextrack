import json
from dataclasses import replace
from typing import Any

import pytest

from nextrack.playlist import (
    AlbumUnreadable,
    InvalidPlaylistUrl,
    Track,
    Video,
    playlist_id_from_url,
    read_playlist,
    track_from_entry,
    with_year,
)


@pytest.mark.parametrize(
    "url",
    [
        "https://music.youtube.com/playlist?list=PLabc-_123",
        "https://music.youtube.com/playlist?list=PLabc-_123&si=xyz",
        "https://www.youtube.com/playlist?list=PLabc-_123",
        "https://youtube.com/playlist?list=PLabc-_123",
        "https://music.youtube.com/watch?v=D6lRgHhCLIo&list=PLabc-_123",
        "https://youtu.be/D6lRgHhCLIo?list=PLabc-_123",
    ],
)
def test_playlist_is_recognised_in_every_kind_of_link(url: str) -> None:
    assert playlist_id_from_url(url) == "PLabc-_123"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "PLabc-_123",
        "https://music.youtube.com/watch?v=D6lRgHhCLIo",
        "https://music.youtube.com/playlist?list=",
        "https://example.com/playlist?list=PLabc-_123",
        "https://notyoutube.com/playlist?list=PLabc-_123",
        "https://[broken/playlist?list=PLabc-_123",
    ],
)
def test_anything_but_a_playlist_link_is_rejected(url: str) -> None:
    with pytest.raises(InvalidPlaylistUrl):
        playlist_id_from_url(url)


def test_track_keeps_title_and_all_artists_in_order() -> None:
    entry = {
        "videoId": "cS-kmwDhBAQ",
        "title": "Somebody",
        "artists": [{"name": "FISHER", "id": "a"}, {"name": "Gotye", "id": None}],
    }

    assert track_from_entry(entry) == Track("cS-kmwDhBAQ", "Somebody", ("FISHER", "Gotye"))


def test_track_is_labelled_with_artists_and_title() -> None:
    assert Track("id", "Somebody", ("FISHER", "Gotye")).label == "FISHER, Gotye - Somebody"


def test_track_without_artists_is_labelled_with_its_title() -> None:
    track = track_from_entry({"videoId": "id", "title": "Somebody", "artists": None})

    assert track.label == "Somebody"


COVER = "https://yt3.googleusercontent.com/pg_yQg_ytsxaooql68x"


def test_album_track_keeps_its_album_and_gets_the_cover_in_a_useful_size() -> None:
    # Recorded from YouTube Music, where no entry has anything bigger than this.
    song = entry("0RlxUPQgAIM", "Sientela (Radio Edit)", "David Novacek") | {
        "album": {"name": "Sientela", "id": "MPREb_KBkpsYpuOTc"},
        "thumbnails": [
            {"url": f"{COVER}=w60-h60-l90-rj", "width": 60, "height": 60},
            {"url": f"{COVER}=w120-h120-l90-rj", "width": 120, "height": 120},
        ],
    }

    track = track_from_entry(song)

    assert (track.album, track.album_id) == ("Sientela", "MPREb_KBkpsYpuOTc")
    assert track.cover_url == f"{COVER}=w544-h544-l90-rj"


def test_track_without_an_album_has_no_album_cover_either() -> None:
    video = entry("dQw4w9WgXcQ", "Never Gonna Give You Up", "Rick Astley") | {
        "album": None,
        "thumbnails": [
            {"url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg", "width": 400, "height": 225}
        ],
    }

    track = track_from_entry(video)

    assert (track.album, track.album_id, track.cover_url) == (None, None, None)


class Albums:
    """Answers like ytmusicapi for a single album."""

    def __init__(self, **album: Any) -> None:
        self.album = album

    def get_album(self, browseId: str) -> dict[str, Any]:
        if browseId != "MPREb_KBkpsYpuOTc":
            raise KeyError("Unable to find 'contents' using path [...]")
        return self.album


TRACK = Track("id", "Sientela", ("David Novacek",), album="Sientela", album_id="MPREb_KBkpsYpuOTc")


def test_year_of_an_album_track_is_that_of_its_album() -> None:
    assert with_year(Albums(title="Sientela", year="2024"), TRACK).year == 2024


def test_year_stays_unknown_if_the_album_does_not_say() -> None:
    assert with_year(Albums(title="Sientela"), TRACK).year is None


def test_track_without_an_album_has_no_year() -> None:
    track = Track("id", "Never Gonna Give You Up", ("Rick Astley",))

    assert with_year(Albums(year="2024"), track) == track


def test_unreadable_album_is_reported() -> None:
    with pytest.raises(AlbumUnreadable):
        with_year(Albums(year="2024"), replace(TRACK, album_id="MPREb_other"))


@pytest.mark.parametrize(
    "error",
    [
        IndexError("Unable to find 0 using path [...]"),
        json.JSONDecodeError("Expecting value", "<html>502 Bad Gateway</html>", 0),
    ],
)
def test_album_in_an_unexpected_form_is_unreadable(error: Exception) -> None:
    class Changed(Albums):
        def get_album(self, browseId: str) -> dict[str, Any]:
            raise error

    with pytest.raises(AlbumUnreadable):
        with_year(Changed(), TRACK)


def test_album_with_an_unreadable_year_is_unreadable() -> None:
    with pytest.raises(AlbumUnreadable):
        with_year(Albums(title="Sientela", year="Album"), TRACK)


def entry(video_id: str | None, title: str, artist: str = "Artist") -> dict[str, Any]:
    return {"videoId": video_id, "title": title, "artists": [{"name": artist, "id": None}]}


def tracks(entries: list[dict[str, Any]], videos: list[Video]) -> tuple[Track, ...]:
    """The tracks nextrack sees, given what YouTube Music and YouTube list for a playlist."""

    class YouTubeMusic:
        def get_playlist(self, playlistId: str, limit: int | None = 100) -> dict[str, Any]:
            return {"title": "Playlist", "tracks": entries}

    class YouTube:
        def list_videos(self, playlist_id: str) -> list[Video]:
            return videos

    return read_playlist(YouTubeMusic(), YouTube(), "PL").tracks


def test_greyed_out_track_gets_its_video_from_youtube() -> None:
    found = tracks(
        [entry("a", "Foo"), entry(None, "Bar", "Uploader")],
        [Video("a", "Foo", "Artist"), Video("b", "Bar", "Uploader")],
    )

    assert found == (Track("a", "Foo", ("Artist",)), Track("b", "Bar", ("Uploader",), greyed_out=True))


def test_greyed_out_track_is_not_mistaken_for_a_playable_one_with_the_same_title() -> None:
    found = tracks(
        [entry("a", "Foo"), entry(None, "Foo"), entry(None, "Foo")],
        [Video("a", "Foo", "Artist"), Video("b", "Foo", "Artist"), Video("c", "Foo", "Artist")],
    )

    assert [track.video_id for track in found] == ["a", "b", "c"]


def test_greyed_out_track_unknown_to_youtube_has_no_video() -> None:
    found = tracks([entry(None, "Bar")], [Video("x", None, None)])

    assert found == (Track(None, "Bar", ("Artist",), greyed_out=True),)


def test_greyed_out_track_does_not_get_the_video_of_another_channel() -> None:
    # YouTube Music replaced Artist's video by the song "a", so "b" has no counterpart there.
    found = tracks(
        [entry("a", "Intro", "Artist"), entry(None, "Intro", "Uploader")],
        [Video("b", "Intro", "Artist"), Video("x", None, None)],
    )

    assert [track.video_id for track in found] == ["a", None]


def test_greyed_out_track_gets_the_video_of_its_own_channel() -> None:
    found = tracks(
        [entry(None, "Intro", "Uploader")],
        [Video("a", "Intro", "Artist"), Video("b", "Intro", "Uploader")],
    )

    assert [track.video_id for track in found] == ["b"]


@pytest.mark.parametrize(
    ("artist", "channel"),
    [
        ("Bicepz", "Bicepz - Topic"),
        ("Special D", "Special D. - Topic"),
        ("Colmen", "colmen"),
        ("WTS", "WTS Productions"),
        ("●—●", "●—●"),
    ],
)
def test_channel_may_be_spelled_differently_from_the_artist(artist: str, channel: str) -> None:
    found = tracks([entry(None, "Foo", artist)], [Video("a", "Foo", channel)])

    assert [track.video_id for track in found] == ["a"]


@pytest.mark.parametrize(
    ("artist", "channel"), [("Ann", "Anna"), ("●—●", "Artist"), ("Artist", "●—●"), ("Artist", None)]
)
def test_channel_with_another_name_is_not_the_artist(artist: str, channel: str | None) -> None:
    found = tracks([entry(None, "Foo", artist)], [Video("a", "Foo", channel)])

    assert [track.video_id for track in found] == [None]


def test_channel_of_any_artist_of_a_greyed_out_track_counts() -> None:
    greyed_out = entry(None, "Foo") | {"artists": [{"name": "A"}, {"name": "B"}]}

    assert tracks([greyed_out], [Video("b", "Foo", "B - Topic")])[0].video_id == "b"


def test_greyed_out_track_without_a_known_artist_is_matched_by_title() -> None:
    found = tracks([entry(None, "Foo", "null")], [Video("a", "Foo", "Uploader")])

    assert found == (Track("a", "Foo", ("Uploader",), greyed_out=True),)


def test_channel_name_is_used_where_youtube_music_reports_null() -> None:
    found = tracks([entry("a", "Foo", "null")], [Video("a", "Foo", "DJ Chris da Bull")])

    assert found == (Track("a", "Foo", ("DJ Chris da Bull",)),)


@pytest.mark.parametrize(
    ("video_type", "is_upload"),
    [
        ("MUSIC_VIDEO_TYPE_UGC", True),
        ("MUSIC_VIDEO_TYPE_ATV", False),
        ("MUSIC_VIDEO_TYPE_OMV", False),
        ("MUSIC_VIDEO_TYPE_OFFICIAL_SOURCE_MUSIC", False),
        # Greyed-out tracks have no type, whatever they are.
        (None, False),
    ],
)
def test_only_videos_of_ordinary_users_count_as_uploads(
    video_type: str | None, is_upload: bool
) -> None:
    track = track_from_entry(entry("a", "Foo") | {"videoType": video_type})

    assert track.user_upload is is_upload
