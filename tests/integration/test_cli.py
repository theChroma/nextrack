"""The nextrack command in a real directory, with YouTube Music and YouTube replaced by fakes."""

import io
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from nextrack.audio import DownloadFailed
from nextrack.cli import main
from nextrack.playlist import Video

URL = "https://music.youtube.com/playlist?list=PLUhmFMjOHcoOWjB2Mc46Y48nd26g2KgUb"

SONG = "David Novacek, George Cooper - Sientela (Radio Edit).m4a"
MUSIC_VIDEO = "FISHER, Gotye, Chris Lake - Somebody.m4a"
USER_UPLOAD = "Cr2 Records - Matt Sassari - Give It to Me - Full Vocal Mix.m4a"
GREYED_OUT = "Kevin McKay, Giovi - No Scrubs.m4a"


class FakeYouTubeMusic:
    """Answers like ytmusicapi, with entries recorded from a real public Playlist."""

    def __init__(self) -> None:
        self.playlist = json.loads((Path(__file__).parent / "data/playlist.json").read_text("utf-8"))

    def get_playlist(self, playlistId: str, limit: int | None = 100) -> dict[str, Any]:
        if playlistId != self.playlist["id"]:
            # What ytmusicapi raises for a Playlist that is private or does not exist.
            raise KeyError("Unable to find 'contents' using path [...]")
        return {**self.playlist, "tracks": self.playlist["tracks"][:limit]}


class FakeYouTube:
    """Knows the video of the entry that YouTube Music shows greyed out."""

    def __init__(self, broken: str | None = None) -> None:
        self.broken = broken

    def list_videos(self, playlist_id: str) -> list[Video]:
        return [Video("greyed-out", "No Scrubs", "Kevin McKay")]

    def fetch(self, video_id: str, directory: Path) -> Path:
        if video_id == self.broken:
            raise DownloadFailed("HTTP Error 403: Forbidden")
        file = directory / f"{video_id}.m4a"
        file.write_text(f"audio of {video_id}")
        return file


@pytest.fixture(autouse=True)
def ffmpeg_installed(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    programs = tmp_path_factory.mktemp("programs")
    for name in ("ffmpeg", "ffprobe"):
        program = programs / (f"{name}.exe" if os.name == "nt" else name)
        program.touch(mode=0o755)
    monkeypatch.setenv("PATH", str(programs))
    return programs


def nextrack(*args: str, youtube: FakeYouTube | None = None) -> int:
    return main(args, youtube_music=FakeYouTubeMusic(), youtube=youtube or FakeYouTube())


def files_in(directory: Path) -> dict[str, str]:
    return {file.name: file.read_text() for file in directory.iterdir()}


def test_every_track_is_downloaded_as_it_is(tmp_path: Path) -> None:
    exit_code = nextrack(URL, "-o", str(tmp_path))

    assert exit_code == 0
    assert files_in(tmp_path) == {
        SONG: "audio of 0RlxUPQgAIM",
        MUSIC_VIDEO: "audio of cS-kmwDhBAQ",
        USER_UPLOAD: "audio of rapOi7-_CHE",
        GREYED_OUT: "audio of greyed-out",
    }


def test_unavailable_track_is_reported_and_the_run_goes_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(URL, "-o", str(tmp_path), youtube=FakeYouTube(broken="greyed-out"))

    output = capsys.readouterr().out
    assert "[4/4] Not available: Kevin McKay, Giovi - No Scrubs" in output
    assert "3 downloaded, 0 already there, 1 not available" in output
    assert exit_code == 1


def test_files_go_to_the_current_directory_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    nextrack(URL)

    assert SONG in files_in(tmp_path)


def test_missing_target_directory_is_created(tmp_path: Path) -> None:
    nextrack(URL, "--output", str(tmp_path / "new" / "library"))

    assert SONG in files_in(tmp_path / "new" / "library")


def test_existing_file_is_kept_and_the_track_skipped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / MUSIC_VIDEO).write_text("mine")

    nextrack(URL, "-o", str(tmp_path))

    assert files_in(tmp_path)[MUSIC_VIDEO] == "mine"
    assert f"[2/4] Already exists, skipped: {MUSIC_VIDEO}" in capsys.readouterr().out


def test_failed_download_ends_the_run_with_the_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(URL, "-o", str(tmp_path), youtube=FakeYouTube(broken="cS-kmwDhBAQ"))

    assert exit_code == 1
    assert "HTTP Error 403: Forbidden" in capsys.readouterr().err
    assert list(files_in(tmp_path)) == [SONG]


@pytest.mark.parametrize("missing", ["ffmpeg", "ffprobe"])
def test_nothing_starts_without_ffmpeg(
    missing: str, ffmpeg_installed: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    next(ffmpeg_installed.glob(f"{missing}*")).unlink()

    exit_code = nextrack(URL, "-o", str(tmp_path))

    assert exit_code == 1
    assert f"{missing} was not found" in capsys.readouterr().err
    assert files_in(tmp_path) == {}


def test_private_or_unknown_playlist_gives_a_clear_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack("https://music.youtube.com/playlist?list=PLother", "-o", str(tmp_path))

    assert exit_code == 1
    assert "public or unlisted" in capsys.readouterr().err


def test_link_without_a_playlist_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        nextrack("https://music.youtube.com/watch?v=cS-kmwDhBAQ")

    assert exit_info.value.code == 2
    assert "not a link to a YouTube Music Playlist" in capsys.readouterr().err


def test_target_that_is_a_file_gives_a_clear_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "file").write_text("mine")

    exit_code = nextrack(URL, "-o", str(tmp_path / "file"))

    assert exit_code == 1
    assert "Cannot use" in capsys.readouterr().err
    assert files_in(tmp_path) == {"file": "mine"}


def test_titles_the_terminal_cannot_show_do_not_stop_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Windows uses such an encoding when the output goes to a file.
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="ascii"))
    youtube_music = FakeYouTubeMusic()
    youtube_music.playlist["title"] = "日本"

    main([URL, "-o", str(tmp_path)], youtube_music=youtube_music, youtube=FakeYouTube())

    assert SONG in files_in(tmp_path)
