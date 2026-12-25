import pytest

from nextrack.playlist import InvalidPlaylistUrl, Track, playlist_id_from_url, track_from_entry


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


def test_entry_without_video_is_an_unavailable_track() -> None:
    entry = {"videoId": None, "title": "No Scrubs", "artists": [{"name": "Giovi", "id": None}]}

    assert track_from_entry(entry).video_id is None
