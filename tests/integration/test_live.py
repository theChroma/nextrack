"""The nextrack command against the real YouTube. Runs only with `pytest -m live`."""

from pathlib import Path

import pytest
from ffprobe import probe
from ytmusicapi import YTMusic

from nextrack.audio import Audio, AudioSettings, VideoUnplayable, save_audio
from nextrack.cli import main
from nextrack.playlist import Track, playlist_id_from_url, read_playlist, with_year
from nextrack.versions import preferred_version
from nextrack.youtube import YouTube

pytestmark = pytest.mark.live

# Our own unlisted Playlist: a song, an official music video and a user upload.
PLAYLIST = "https://music.youtube.com/playlist?list=PLEW2iCNjCBHM"


class EmptyFiles(YouTube):
    """Stands in for the download, so that the test does not fetch hours of audio."""

    def fetch(self, track: Track, settings: AudioSettings, directory: Path) -> Audio:
        file = directory / f"{track.video_id}"
        file.touch()
        return Audio(file)


def test_real_playlist_is_read_without_a_login(tmp_path: Path) -> None:
    main([PLAYLIST, "-o", str(tmp_path), "--yes"], youtube=EmptyFiles())

    assert {file.name for file in tmp_path.iterdir()} == {
        "David Novacek, George Cooper - Sientela (Radio Edit).m4a",
        "Rick Astley - Never Gonna Give You Up.m4a",
        "Mewto - Elektrochemie LK - Schall.m4a",
    }


def test_uploads_that_only_youtube_plays_are_found(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Our own Playlist. YouTube Music greys out both of its videos.
    greyed_out = "https://www.youtube.com/playlist?list=PLVkiJsiRHgtc"

    assert main([greyed_out, "-o", str(tmp_path), "--yes"], youtube=EmptyFiles()) == 0
    assert "2 downloaded" in capsys.readouterr().out


def test_extended_mix_is_found_in_the_album() -> None:
    artists = ("Ben Böhmer", "Nils Hoffmann", "Malou")
    track = Track("fqjNAQdJz_E", "Breathing", artists, album_id="MPREb_PL1r4rpSn1I", duration=223)

    preferred = preferred_version(YTMusic(), track)

    assert preferred.title == "Breathing (Extended Mix)"
    # Only albums tell the year.
    assert (preferred.album, preferred.year) == ("Breathing", 2019)


def test_extended_mix_is_found_by_the_search() -> None:
    track = Track(None, "No Scrubs", ("Kevin McKay", "Giovi"), greyed_out=True, duration=128)

    preferred = preferred_version(YTMusic(), track)

    assert preferred.title == "No Scrubs (Extended Mix)"
    assert (preferred.album, preferred.greyed_out) == ("No Scrubs", False)


@pytest.mark.parametrize(
    ("position", "expected_tags", "square_cover"),
    [
        pytest.param(
            0,
            {
                "title": "Sientela (Radio Edit)",
                "artist": "David Novacek, George Cooper",
                "album": "Sientela",
                "date": "2024",
            },
            True,
            id="song",
        ),
        pytest.param(
            1,
            {"title": "Never Gonna Give You Up", "artist": "Rick Astley"},
            False,
            id="official music video",
        ),
        pytest.param(
            2, {"title": "Elektrochemie LK - Schall", "artist": "Mewto"}, False, id="user upload"
        ),
    ],
)
def test_audio_is_downloaded_with_tags_and_cover(
    position: int, expected_tags: dict[str, str], square_cover: bool, tmp_path: Path
) -> None:
    youtube, youtube_music = YouTube(), YTMusic()
    playlist = read_playlist(youtube_music, youtube, playlist_id_from_url(PLAYLIST))
    track = with_year(youtube_music, playlist.tracks[position])

    audio = save_audio(youtube, track, AudioSettings(), tmp_path / "audio.m4a")

    found = probe(audio.file)
    sound, cover = found["streams"]
    tags = found["format"]["tags"]
    assert sound["codec_name"] == "aac"
    assert audio.copied
    assert {key: tags.get(key) for key in ("title", "artist", "album", "date")} == {
        "album": None,
        "date": None,
        **expected_tags,
    }
    assert (cover["width"] == cover["height"]) is square_cover


def test_year_of_a_premiere_is_not_taken_for_that_of_the_music(tmp_path: Path) -> None:
    premiered = Track("gdZLi9oWNZg", "Dynamite", ("BTS",))

    file = save_audio(YouTube(), premiered, AudioSettings(), tmp_path / "audio.m4a").file

    assert "date" not in probe(file)["format"]["tags"]


SHORT_VIDEO = Track("jNQXAC9IVRw", "Me at the zoo", ("jawed",))


@pytest.mark.parametrize(
    ("format", "codec", "copied"), [("mp3", "mp3", False), ("opus", "opus", True)]
)
def test_other_formats_are_made_from_what_youtube_has(
    format: str, codec: str, copied: bool, tmp_path: Path
) -> None:
    audio = save_audio(YouTube(), SHORT_VIDEO, AudioSettings(format), tmp_path / "audio")

    assert probe(audio.file)["streams"][0]["codec_name"] == codec
    assert audio.copied is copied


def test_best_format_is_one_that_can_be_copied(tmp_path: Path) -> None:
    youtube = YouTube()
    assert SHORT_VIDEO.video_id
    settings = AudioSettings(youtube.best_format(SHORT_VIDEO.video_id))

    assert save_audio(youtube, SHORT_VIDEO, settings, tmp_path / "audio").copied


def test_video_that_does_not_exist_is_unplayable(tmp_path: Path) -> None:
    with pytest.raises(VideoUnplayable, match="unavailable"):
        YouTube().fetch(Track("AAAAAAAAAAA", "Foo", ("A",)), AudioSettings(), tmp_path)


def test_unknown_playlist_gives_a_clear_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    unknown = "https://music.youtube.com/playlist?list=PLdoesnotexist0000000000000000000"

    assert main([unknown, "-o", str(tmp_path), "--yes"]) == 1
    assert "public or unlisted" in capsys.readouterr().err
