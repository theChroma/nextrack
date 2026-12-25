"""The nextrack command against the real YouTube. Runs only with `pytest -m live`."""

import json
import subprocess
from pathlib import Path

import pytest

from nextrack.audio import save_audio
from nextrack.cli import main
from nextrack.youtube import YouTube

pytestmark = pytest.mark.live

# A public Playlist by an ordinary user, with songs, official music videos and user uploads.
PLAYLIST = "https://music.youtube.com/playlist?list=PLUlAoYWJwaaA0Z1sbhNTz7rI1d7CHSbLM"


def codec(file: Path) -> str:
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(file)],
        capture_output=True,
        check=True,
    )
    return " ".join(stream["codec_name"] for stream in json.loads(probe.stdout)["streams"])


class EmptyFiles(YouTube):
    """Stands in for the download, so that the test does not fetch hours of audio."""

    def fetch(self, video_id: str, directory: Path) -> Path:
        file = directory / video_id
        file.touch()
        return file


def test_real_playlist_is_read_without_a_login(tmp_path: Path) -> None:
    main([PLAYLIST, "-o", str(tmp_path)], youtube=EmptyFiles())

    names = [file.name for file in tmp_path.iterdir()]
    assert "Sunbeam - Outside World (Seismic Remix).m4a" in names
    assert "Tiefundton - HARD TIMES (HARDTECHNO BOOTLEG').m4a" in names


def test_uploads_that_only_youtube_plays_are_found(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # YouTube Music greys out both videos of this Playlist.
    greyed_out = "https://www.youtube.com/playlist?list=PLrAXtmErZgOeiKm4sgNOknGvNjby9efdf"

    assert main([greyed_out, "-o", str(tmp_path)], youtube=EmptyFiles()) == 0
    assert "2 downloaded" in capsys.readouterr().out


@pytest.mark.parametrize(
    "video_id",
    [
        pytest.param("0RlxUPQgAIM", id="song"),
        pytest.param("dQw4w9WgXcQ", id="official music video"),
        pytest.param("jNQXAC9IVRw", id="user upload"),
    ],
)
def test_audio_is_downloaded_without_a_login(video_id: str, tmp_path: Path) -> None:
    save_audio(YouTube(), video_id, tmp_path / "audio.m4a")

    assert codec(tmp_path / "audio.m4a") == "aac"


def test_unknown_playlist_gives_a_clear_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    unknown = "https://music.youtube.com/playlist?list=PLdoesnotexist0000000000000000000"

    assert main([unknown, "-o", str(tmp_path)]) == 1
    assert "public or unlisted" in capsys.readouterr().err
