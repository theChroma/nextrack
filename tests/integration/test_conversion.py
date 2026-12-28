"""Finishing downloaded audio with the real ffmpeg, on short generated sounds. No network access."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from nextrack.audio import AudioSettings, ConversionFailed
from nextrack.conversion import finish_audio
from nextrack.playlist import Track

TRACK = Track("id", "Somebody", ("FISHER", "Gotye"), album="Somebody EP", year=2024)


def ffmpeg(*args: str | Path) -> None:
    subprocess.run(["ffmpeg", "-v", "error", *args], check=True)


@pytest.fixture(scope="session")
def sounds(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """What YouTube delivers: Opus, AAC, and AAC along with a picture where there is nothing else."""
    directory = tmp_path_factory.mktemp("sounds")
    noise = ("-f", "lavfi", "-i", "anoisesrc=duration=1:amplitude=0.3")
    ffmpeg(*noise, "-c:a", "libopus", directory / "opus.webm")
    ffmpeg(*noise, "-c:a", "aac", directory / "aac.m4a")
    picture = ("-f", "lavfi", "-i", "color=red:size=64x36:duration=1")
    ffmpeg(*picture, "-i", directory / "aac.m4a", "-c:a", "copy", directory / "video.mp4")
    return directory


@pytest.fixture
def opus(sounds: Path, tmp_path: Path) -> Path:
    return Path(shutil.copy(sounds / "opus.webm", tmp_path))


@pytest.fixture
def aac(sounds: Path, tmp_path: Path) -> Path:
    return Path(shutil.copy(sounds / "aac.m4a", tmp_path))


@pytest.fixture
def video(sounds: Path, tmp_path: Path) -> Path:
    return Path(shutil.copy(sounds / "video.mp4", tmp_path))


def probe(file: Path) -> dict[str, Any]:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(file)],
        capture_output=True,
        check=True,
    )
    return dict(json.loads(result.stdout))


def codecs(file: Path) -> list[str]:
    return [stream["codec_name"] for stream in probe(file)["streams"]]


FORMATS = [
    ("aac", ".m4a", "mov", "aac"),
    ("alac", ".m4a", "mov", "alac"),
    ("flac", ".flac", "flac", "flac"),
    ("m4a", ".m4a", "mov", "aac"),
    ("mp3", ".mp3", "mp3", "mp3"),
    ("opus", ".opus", "ogg", "opus"),
    ("vorbis", ".ogg", "ogg", "vorbis"),
    ("wav", ".wav", "wav", "pcm_s16le"),
]


@pytest.mark.parametrize("source", ["opus", "aac", "video"])
@pytest.mark.parametrize(("format", "extension", "container", "codec"), FORMATS)
def test_every_format_gives_matching_content_and_extension(
    source: str, format: str, extension: str, container: str, codec: str, request: pytest.FixtureRequest
) -> None:
    raw: Path = request.getfixturevalue(source)

    file = finish_audio(raw, TRACK, AudioSettings(format)).file

    assert file.suffix == extension
    assert container in probe(file)["format"]["format_name"]
    assert codecs(file) == [codec]


@pytest.mark.parametrize(
    ("source", "format"),
    [("opus.webm", "m4a"), ("opus.webm", "mp3"), ("aac.m4a", "opus"), ("opus.webm", "vorbis")],
)
def test_better_quality_gives_a_bigger_file(
    source: str, format: str, sounds: Path, tmp_path: Path
) -> None:
    def size(quality: str) -> int:
        directory = tmp_path / quality
        directory.mkdir()
        raw = Path(shutil.copy(sounds / source, directory))
        settings = AudioSettings(format, quality)
        return finish_audio(raw, TRACK, settings).file.stat().st_size

    assert size("0") > size("10")
    assert size("192K") > size("64K")


@pytest.mark.parametrize(
    ("source", "format", "copied"),
    [
        ("aac", "m4a", True),
        ("aac", "aac", True),
        ("opus", "opus", True),
        ("video", "m4a", True),
        ("aac", "opus", False),
        ("opus", "m4a", False),
        ("aac", "mp3", False),
        ("aac", "alac", False),
    ],
)
def test_it_is_known_whether_the_audio_was_copied_unchanged(
    source: str, format: str, copied: bool, request: pytest.FixtureRequest
) -> None:
    raw: Path = request.getfixturevalue(source)

    assert finish_audio(raw, TRACK, AudioSettings(format)).copied is copied


def tags(file: Path) -> dict[str, str]:
    """Ogg files keep the tags with the audio, all others with the container."""
    found = probe(file)
    everywhere = [found["format"], found["streams"][0]]
    return {key.lower(): value for part in everywhere for key, value in part.get("tags", {}).items()}


EVERY_FORMAT = [format for format, *_ in FORMATS]


@pytest.mark.parametrize("format", EVERY_FORMAT)
def test_file_carries_title_artists_album_and_year(format: str, aac: Path) -> None:
    found = tags(finish_audio(aac, TRACK, AudioSettings(format)).file)

    assert found["title"] == "Somebody"
    assert found["artist"] == "FISHER, Gotye"
    assert found["album"] == "Somebody EP"
    assert found["date"] == "2024"


def test_what_is_unknown_about_a_track_is_left_out(aac: Path) -> None:
    found = tags(finish_audio(aac, Track("id", "Somebody", ()), AudioSettings()).file)

    assert found["title"] == "Somebody"
    assert not {"artist", "album", "date"} & set(found)


@pytest.mark.parametrize("format", EVERY_FORMAT)
def test_tags_can_be_left_out(format: str, aac: Path) -> None:
    found = tags(finish_audio(aac, TRACK, AudioSettings(format, embed_metadata=False)).file)

    assert not {"title", "artist", "album", "date"} & set(found)


@pytest.fixture
def cover(sounds: Path, tmp_path: Path) -> Path:
    file = tmp_path / "cover.jpg"
    ffmpeg("-f", "lavfi", "-i", "color=red:size=64x64", "-frames:v", "1", file)
    return file


@pytest.mark.parametrize("format", [format for format in EVERY_FORMAT if format != "wav"])
def test_file_carries_the_cover_along_with_the_tags(format: str, aac: Path, cover: Path) -> None:
    file = finish_audio(aac, TRACK, AudioSettings(format), cover).file

    assert codecs(file)[1:] == ["mjpeg"]
    assert tags(file)["title"] == "Somebody"


def test_file_carries_the_cover_without_tags(aac: Path, cover: Path) -> None:
    file = finish_audio(aac, TRACK, AudioSettings(embed_metadata=False), cover).file

    assert codecs(file) == ["aac", "mjpeg"]
    assert "title" not in tags(file)


def test_cover_in_a_format_players_do_not_know_is_converted(aac: Path, tmp_path: Path) -> None:
    webp = tmp_path / "cover.webp"
    ffmpeg("-f", "lavfi", "-i", "color=red:size=64x64", "-frames:v", "1", webp)

    assert codecs(finish_audio(aac, TRACK, AudioSettings(), webp).file) == ["aac", "png"]


def test_wav_cannot_carry_a_cover_but_is_saved_all_the_same(aac: Path, cover: Path) -> None:
    file = finish_audio(aac, TRACK, AudioSettings("wav"), cover).file

    assert codecs(file) == ["pcm_s16le"]
    assert tags(file)["title"] == "Somebody"


def test_unreadable_audio_is_a_failed_conversion(tmp_path: Path) -> None:
    raw = tmp_path / "raw.webm"
    raw.write_text("not audio")

    with pytest.raises(ConversionFailed):
        finish_audio(raw, TRACK, AudioSettings("mp3"))
