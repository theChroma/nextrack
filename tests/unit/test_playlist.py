from typing import Any

import pytest

from nextrack.playlist import (
    InvalidPlaylistUrl,
    Track,
    Video,
    playlist_id_from_url,
    read_playlist,
    track_from_entry,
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


def entry(video_id: str | None, title: str, artist: str = "Artist") -> dict[str, Any]:
    return {"videoId": video_id, "title": title, "artists": [{"name": artist, "id": None}]}


def tracks(entries: list[dict[str, Any]], videos: list[Video]) -> tuple[Track, ...]:
    """The Tracks nextrack sees, given what YouTube Music and YouTube list for a Playlist."""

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
