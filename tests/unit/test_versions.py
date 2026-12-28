"""Which version of a Track nextrack prefers, and which versions it takes for the same."""

import json
from dataclasses import replace
from typing import Any

import pytest
from ytmusicapi.exceptions import YTMusicServerError

from nextrack.playlist import Track
from nextrack.versions import EarlierVersions, SearchFailed, preferred_version

ALBUM = "MPREb_KBkpsYpuOTc"


def song(title: str, *artists: str, seconds: int = 300, id: str = "extended") -> dict[str, Any]:
    """A song as ytmusicapi returns it from the search."""
    return {
        "resultType": "song",
        "videoId": id,
        "videoType": "MUSIC_VIDEO_TYPE_ATV",
        "title": title,
        "artists": [{"name": artist, "id": None} for artist in artists or ("A",)],
        "album": {"name": "Foo", "id": "MPREb_search"},
        "duration_seconds": seconds,
        "thumbnails": [],
    }


class FakeYouTubeMusic:
    """Finds the same songs whatever the search is for, and has a single album."""

    def __init__(self, *found: dict[str, Any], album: list[dict[str, Any]] | None = None) -> None:
        self.found = list(found)
        # Within an album ytmusicapi only gives the title of the album, and no pictures.
        self.album_tracks = [
            {**entry, "album": "Foo EP", "thumbnails": None} for entry in album or ()
        ]

    def search(self, query: str, filter: str) -> list[dict[str, Any]]:
        return self.found

    def get_album(self, browseId: str) -> dict[str, Any]:
        if browseId != ALBUM:
            raise KeyError("Unable to find 'contents' using path [...]")
        return {
            "title": "Foo EP",
            "year": "2024",
            "thumbnails": [{"url": "https://cover=w544-h544-l90-rj", "width": 544, "height": 544}],
            "tracks": self.album_tracks,
        }


def track(title: str = "Foo", *artists: str) -> Track:
    return Track("track", title, artists or ("A",), duration=200)


def album_track(title: str = "Foo") -> Track:
    return replace(track(title), album="Foo EP", album_id=ALBUM)


def test_extended_mix_found_by_the_search_is_preferred() -> None:
    preferred = preferred_version(FakeYouTubeMusic(song("Foo (Extended Mix)")), track("Foo"))

    assert (preferred.video_id, preferred.title) == ("extended", "Foo (Extended Mix)")
    assert (preferred.album, preferred.album_id) == ("Foo", "MPREb_search")


def test_track_without_an_extended_mix_is_preferred_itself() -> None:
    assert preferred_version(FakeYouTubeMusic(song("Bar")), track("Foo")) == track("Foo")


@pytest.mark.parametrize(
    ("title", "candidate"),
    [
        ("Foo", "Foo (Extended Mix)"),
        ("Foo", "Foo (Extended Version)"),
        ("Foo", "Foo (Extended Remix)"),
        ("Foo", "Foo (Extended)"),
        ("Foo", "Foo [Extended Mix]"),
        ("Foo", "Foo - Extended Mix"),
        ("Foo (Radio Edit)", "Foo (Extended Mix)"),
        ("Foo - Radio Edit", "Foo (Extended Mix)"),
        ("Foo (Original Mix)", "Foo (Extended Mix)"),
        ("Foo (feat. Y)", "Foo (Extended Mix)"),
        ("Foo", "Foo feat. Y (Extended Mix)"),
        ("Don’t Stop", "Don't Stop (Extended Mix)"),
        ("Foo (X Remix)", "Foo (X Extended Remix)"),
        ("Foo (X Remix)", "Foo (X Extended Mix)"),
        ("Foo (X Remix)", "Foo (X Remix) [Extended Mix]"),
        ("Foo (Club Mix)", "Foo (Extended Club Mix)"),
        ("Foo (Remix)", "Foo (Extended Remix)"),
        ("Extended Love", "Extended Love (Extended Mix)"),
        ("Radio", "Radio (Extended Mix)"),
        ("Foo (Official Video)", "Foo (Extended Mix)"),
        ("Foo [Official 4K Video]", "Foo (Extended Mix)"),
        ("Foo (X Remix) [Official Audio]", "Foo (X Extended Remix)"),
    ],
)
def test_title_is_that_of_the_extended_mix(title: str, candidate: str) -> None:
    preferred = preferred_version(FakeYouTubeMusic(song(candidate)), track(title))

    assert preferred.title == candidate


@pytest.mark.parametrize(
    ("title", "candidate"),
    [
        ("Foo", "Foo (X Extended Remix)"),
        ("Foo (X Remix)", "Foo (Extended Mix)"),
        ("Foo (X Remix)", "Foo (Z Extended Remix)"),
        ("Foo (Remix)", "Foo (Extended Mix)"),
        ("Foo (Club Mix)", "Foo (Extended Mix)"),
        ("Foo (Live Version)", "Foo (Extended Version)"),
        ("Foo (Acoustic)", "Foo (Extended Mix)"),
        ("Foo", "Foo (Extended Mix) [Mixed]"),
        ("Foo", "Foo Again (Extended Mix)"),
        ("Foo", "Foo (Radio Edit)"),
        ("Foo (Extended Mix)", "Foo (Extended Version)"),
        ("Foo", "Foo Extended Mix"),
        ("Foo (2015 Remaster)", "Foo (Extended Mix)"),
        ("Radio", "Original (Extended Mix)"),
        ("Foo (Official Live Video)", "Foo (Extended Mix)"),
        ("Foo (Official Video - Radio Edit)", "Foo (Extended Mix)"),
        ("Foo - Official Video", "Foo (Extended Mix)"),
    ],
)
def test_title_is_not_that_of_the_extended_mix(title: str, candidate: str) -> None:
    preferred = preferred_version(FakeYouTubeMusic(song(candidate)), track(title))

    assert preferred.title == title


@pytest.mark.parametrize(
    ("title", "candidate"),
    [
        ("Marianela (Qué Pasa)", "Marianela (Que Pasa) (Extended Mix)"),
        ("Rhythm (Of The Night)", "Rhythm (Of the Night) [Extended Mix]"),
        ('Aaluma Doluma (From "Vedalam")', 'Aaluma Doluma (Extended Mix) [From "Vedalam"]'),
        (
            "State Of Mind [Guz Remix] (feat. Guz & Sarah de Warren)",
            "State Of Mind [Guz Extended Remix] (feat. Sarah de Warren & Guz)",
        ),
        ("Hurt You (AN21 Mix)", "Hurt You (AN21 Extended Mix)"),
        ("(Intro)", "(Intro) [Extended Mix]"),
        ("Rock-n-Roll", "Rock 'n' Roll (Extended-Mix)"),
        ("Don´t Stop", "Don't Stop (Extended Mix)"),
        ("S.O.S.", "SOS (Extended Mix)"),
        ("Ft. Worth", "Ft. Worth (Extended Mix)"),
        ("Foo", "Foo (feat. Y - Extended Mix)"),
        ("I ❤️ U", "I ❤ U (Extended Mix)"),
        ("ハハ", "ハハ (Extended Mix)"),
        ("दिल", "दिल (Extended Mix)"),
        ("Sweet Dreams (Are Made of This) [Remix]", "Sweet Dreams (Are Made of This) [Extended Remix]"),
    ],
)
def test_spelling_and_guests_do_not_matter(title: str, candidate: str) -> None:
    preferred = preferred_version(FakeYouTubeMusic(song(candidate)), track(title))

    assert preferred.title == candidate


@pytest.mark.parametrize(
    ("title", "candidate"),
    [
        ("???", "!!! (Extended Mix)"),
        ("Ft. Worth", "Ft. Lauderdale (Extended Mix)"),
        ("Ft. Worth (X Remix)", "Ft. Lauderdale (X Extended Remix)"),
        ("Nowhere", "Now Here (Extended Mix)"),
        ("I ❤ U", "I 💔 U (Extended Mix)"),
        # Not accents, but different letters.
        ("ハハ", "パパ (Extended Mix)"),
        ("दिल", "दाल (Extended Mix)"),
        ("Foo (feat. Y - X Remix)", "Foo (Extended Mix)"),
        ("Foo (feat. Y - Extended Mix)", "Foo (Extended Mix)"),
        # The remix has no name, whatever else the title says.
        ("Sweet Dreams (Are Made of This) [Remix]", "Sweet Dreams (Are Made of This) [Extended Mix]"),
        ("Foo (Remix) [2015 Remaster]", "Foo (Extended Mix) [2015 Remaster]"),
        ("Foo (Original Title) - Remix", "Foo (Original Title) - Extended Mix"),
    ],
)
def test_similar_title_is_not_that_of_the_extended_mix(title: str, candidate: str) -> None:
    preferred = preferred_version(FakeYouTubeMusic(song(candidate)), track(title))

    assert preferred.title == title


def test_label_is_left_out_of_the_search() -> None:
    # With the label, YouTube Music often finds the video but not the Extended Mix.
    class Literal(FakeYouTubeMusic):
        def search(self, query: str, filter: str) -> list[dict[str, Any]]:
            return [] if "Official" in query else super().search(query, filter)

    youtube_music = Literal(song("Foo (Extended Mix)"))

    assert preferred_version(youtube_music, track("Foo (Official Video)")).video_id == "extended"


def test_video_without_an_extended_mix_keeps_its_label() -> None:
    video = track("Foo (Official Video)")

    assert preferred_version(FakeYouTubeMusic(song("Bar")), video) == video


@pytest.mark.parametrize(
    ("artists", "found"),
    [
        (["A"], ["A"]),
        (["A"], ["A", "B"]),
        (["A", "B"], ["B"]),
        (["A", "B"], ["B", "A"]),
        (["DJ Barber", "Anamé"], ["Dj Barber", "ANAME"]),
    ],
)
def test_artists_of_one_side_all_appear_on_the_other(artists: list[str], found: list[str]) -> None:
    extended_mix = song("Foo (Extended Mix)", *found)

    preferred = preferred_version(FakeYouTubeMusic(extended_mix), track("Foo", *artists))

    assert preferred.video_id == "extended"


@pytest.mark.parametrize(
    ("artists", "found"),
    [
        (["A"], ["B"]),
        (["A", "C"], ["A", "B"]),
        (["Ann"], ["Anna"]),
        (["???"], ["!!!"]),
    ],
)
def test_song_by_other_artists_is_not_the_extended_mix(artists: list[str], found: list[str]) -> None:
    extended_mix = song("Foo (Extended Mix)", *found)

    preferred = preferred_version(FakeYouTubeMusic(extended_mix), track("Foo", *artists))

    assert preferred.video_id == "track"


def test_extended_remix_with_an_additional_artist_is_not_the_extended_mix() -> None:
    remix = song("Foo (Extended Remix)", "A", "B")

    assert preferred_version(FakeYouTubeMusic(remix), track("Foo", "A")).video_id == "track"


@pytest.mark.parametrize(
    ("title", "artists", "candidate", "found"),
    [
        ("Foo", ["A", "B"], "Foo (Extended Remix)", ["A"]),
        ("Foo", ["A"], "Foo (Extended Mix)", ["A", "B"]),
        ("Foo (Remix)", ["A"], "Foo (Extended Remix)", ["A", "B"]),
        ("Foo (X Remix)", ["A"], "Foo (X Extended Remix)", ["A", "X"]),
    ],
)
def test_additional_artist_only_matters_if_just_the_candidate_is_a_remix(
    title: str, artists: list[str], candidate: str, found: list[str]
) -> None:
    youtube_music = FakeYouTubeMusic(song(candidate, *found))

    assert preferred_version(youtube_music, track(title, *artists)).video_id == "extended"


def test_song_without_known_artists_is_not_the_extended_mix() -> None:
    # The search returns such songs now and then.
    extended_mix = song("Foo (Extended Mix)")
    del extended_mix["artists"]

    assert preferred_version(FakeYouTubeMusic(extended_mix), track("Foo")).video_id == "track"


def test_track_without_known_artists_has_no_extended_mix() -> None:
    nameless = Track("track", "Foo", (), duration=200)

    preferred = preferred_version(FakeYouTubeMusic(song("Foo (Extended Mix)")), nameless)

    assert preferred == nameless


@pytest.mark.parametrize("seconds", [150, 200])
def test_extended_mix_is_longer_than_the_track(seconds: int) -> None:
    not_longer = song("Foo (Extended Mix)", seconds=seconds)

    assert preferred_version(FakeYouTubeMusic(not_longer), track("Foo")).video_id == "track"


def test_song_of_unknown_length_is_not_the_extended_mix() -> None:
    unknown = song("Foo (Extended Mix)")
    del unknown["duration_seconds"]

    assert preferred_version(FakeYouTubeMusic(unknown), track("Foo")).video_id == "track"


def test_longest_match_of_the_search_wins() -> None:
    youtube_music = FakeYouTubeMusic(
        song("Foo (Extended Mix)", seconds=300, id="long"),
        song("Foo (Extended Version)", seconds=400, id="longest"),
        song("Foo (Extended)", seconds=350, id="longer"),
    )

    assert preferred_version(youtube_music, track("Foo")).video_id == "longest"


def test_match_in_the_album_wins_over_a_longer_one_from_the_search() -> None:
    youtube_music = FakeYouTubeMusic(
        song("Foo (Extended Mix)", seconds=400, id="search"),
        album=[
            song("Foo", seconds=200, id="track"),
            song("Foo (Extended Mix)", seconds=300, id="album"),
            song("Foo (Extended Version)", seconds=350, id="longest of the album"),
        ],
    )

    assert preferred_version(youtube_music, album_track()).video_id == "longest of the album"


def test_search_is_used_if_the_album_has_no_extended_mix() -> None:
    youtube_music = FakeYouTubeMusic(
        song("Foo (Extended Mix)", id="search"), album=[song("Foo", seconds=200, id="track")]
    )

    assert preferred_version(youtube_music, album_track()).video_id == "search"


def test_extended_mix_from_the_album_has_the_details_of_the_album() -> None:
    youtube_music = FakeYouTubeMusic(album=[song("Foo (Extended Mix)")])

    preferred = preferred_version(youtube_music, album_track())

    assert (preferred.album, preferred.album_id, preferred.year) == ("Foo EP", ALBUM, 2024)
    assert preferred.cover_url == "https://cover=w544-h544-l90-rj"


def test_song_that_cannot_be_played_is_not_preferred() -> None:
    youtube_music = FakeYouTubeMusic(
        song("Foo (Extended Mix)", id="search"),
        album=[song("Foo (Extended Mix)", seconds=400) | {"videoId": None}],
    )

    assert preferred_version(youtube_music, album_track()).video_id == "search"


class Unreachable:
    """What ytmusicapi does while YouTube Music is down."""

    def search(self, query: str, filter: str) -> list[dict[str, Any]]:
        raise YTMusicServerError("Server returned HTTP 503: Service Unavailable.")

    def get_album(self, browseId: str) -> dict[str, Any]:
        raise YTMusicServerError("Server returned HTTP 503: Service Unavailable.")


def test_nothing_is_looked_up_for_a_track_that_is_already_extended() -> None:
    extended = album_track("Foo (Extended Mix)")

    assert preferred_version(Unreachable(), extended) == extended


def test_nothing_is_looked_up_for_a_video_uploaded_by_a_user() -> None:
    upload = replace(track("Foo"), user_upload=True)

    assert preferred_version(Unreachable(), upload) == upload


@pytest.mark.parametrize("wanted", [track("Foo"), album_track("Foo")])
def test_failed_search_is_reported(wanted: Track) -> None:
    with pytest.raises(SearchFailed, match="Extended Mix of A - Foo: .*503"):
        preferred_version(Unreachable(), wanted)


@pytest.mark.parametrize(
    "error",
    [
        KeyError("Unable to find 'contents' using path [...]"),
        IndexError("Unable to find 0 using path [...]"),
        # ytmusicapi reads the answer before it looks at the status, even if that is an error page.
        json.JSONDecodeError("Expecting value", "<html>502 Bad Gateway</html>", 0),
    ],
)
def test_answer_without_the_expected_contents_is_reported_as_a_failed_search(
    error: Exception,
) -> None:
    class Changed(FakeYouTubeMusic):
        def search(self, query: str, filter: str) -> list[dict[str, Any]]:
            raise error

    with pytest.raises(SearchFailed, match="YouTube Music did not return any results"):
        preferred_version(Changed(), track("Foo"))


def test_incomplete_result_is_reported_as_a_failed_search() -> None:
    result = song("Foo (Extended Mix)")
    del result["videoId"]

    with pytest.raises(SearchFailed):
        preferred_version(FakeYouTubeMusic(result), track("Foo"))


def test_incomplete_album_is_reported_as_a_failed_search() -> None:
    entry = song("Foo (Extended Mix)")
    del entry["videoId"]

    with pytest.raises(SearchFailed):
        preferred_version(FakeYouTubeMusic(album=[entry]), album_track("Foo"))


def same(one: Track, other: Track) -> bool:
    earlier = EarlierVersions()
    earlier.add(one, 1)
    return earlier.duplicate_of(other) == 1


@pytest.mark.parametrize(
    ("one", "other"),
    [
        pytest.param(Track("x", "Foo", ("A",)), Track("x", "Bar", ("B",)), id="entry"),
        pytest.param(Track("x", "Foo", ("A",)), Track("y", "Foo", ("A",)), id="artists and title"),
        pytest.param(Track("x", "Foo", ("A", "B")), Track("y", "Foo", ("B", "A")), id="order"),
        pytest.param(
            Track("x", "Foo (X Remix)", ("DJ Barber", "Anamé")),
            Track("y", "FOO  (X remix)", ("Dj Barber", "ANAME")),
            id="case and spaces",
        ),
        pytest.param(Track(None, "Foo", ("A",)), Track("y", "Foo", ("A",)), id="without a video"),
    ],
)
def test_versions_are_the_same(one: Track, other: Track) -> None:
    assert same(one, other)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        pytest.param(Track("x", "Foo", ("A",)), Track("y", "Bar", ("A",)), id="title"),
        pytest.param(Track("x", "Foo", ("A",)), Track("y", "Foo", ("B",)), id="artists"),
        pytest.param(Track("x", "Foo", ("A",)), Track("y", "Foo", ("A", "B")), id="more artists"),
        pytest.param(Track("x", "Foo", ("A",)), Track("y", "Foo (Extended Mix)", ("A",)), id="extended"),
        pytest.param(
            Track("x", "Foo (Extended Mix)", ("A",)),
            Track("y", "Foo (Extended Version)", ("A",)),
            id="extended label",
        ),
        pytest.param(Track("x", "Foo", ("A",)), Track("y", "Foo (feat. B)", ("A",)), id="guest"),
        pytest.param(Track("x", "Foo", ("A",)), Track("y", "Foo (Official Video)", ("A",)), id="label"),
        pytest.param(Track("x", "Foo 1.1", ("A",)), Track("y", "Foo 11", ("A",)), id="dot"),
        pytest.param(Track("x", "Foo in C#", ("A",)), Track("y", "Foo in C", ("A",)), id="sharp"),
        pytest.param(Track("x", "Foo", ()), Track("y", "Foo", ()), id="unknown artists"),
        # What YouTube Music now and then reports instead of the artist.
        pytest.param(Track("x", "Foo", ("null",)), Track("y", "Foo", ("null",)), id="null"),
        pytest.param(Track(None, "Foo", ("A",)), Track(None, "Bar", ("A",)), id="without a video"),
    ],
)
def test_versions_are_different(one: Track, other: Track) -> None:
    assert not same(one, other)
