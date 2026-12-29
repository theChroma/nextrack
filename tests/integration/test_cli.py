"""The nextrack command in a real directory, with YouTube Music and YouTube replaced by fakes."""

import io
import json
import os
import re
import sys
import time
import tomllib
from pathlib import Path
from typing import Any

import pytest
from yt_dlp.globals import WINDOWS_VT_MODE
from ytmusicapi.exceptions import YTMusicServerError

from nextrack.audio import (
    EXTENSIONS,
    Audio,
    AudioSettings,
    ConversionFailed,
    DownloadFailed,
    VideoUnplayable,
)
from nextrack.cli import main
from nextrack.playlist import Track, Video

URL = "https://music.youtube.com/playlist?list=PLUhmFMjOHcoOWjB2Mc46Y48nd26g2KgUb"

SONG = "David Novacek, George Cooper - Sientela (Radio Edit).m4a"
MUSIC_VIDEO = "FISHER, Gotye, Chris Lake - Somebody.m4a"
USER_UPLOAD = "Cr2 Records - Matt Sassari - Give It to Me - Full Vocal Mix.m4a"
GREYED_OUT = "Kevin McKay, Giovi - No Scrubs.m4a"
EXTENDED_MIX = "Kevin McKay, Giovi - No Scrubs (Extended Mix).m4a"


class FakeYouTubeMusic:
    """Answers like ytmusicapi, with recordings of a real public playlist and the album of its song.

    The search finds nothing, or if asked to, what the real one finds for the greyed-out track:
    its extended mix and other songs.
    """

    def __init__(self, *, finds_extended_mix: bool = False) -> None:
        data = Path(__file__).parent / "data"
        self.playlist = json.loads((data / "playlist.json").read_text("utf-8"))
        self.album = json.loads((data / "album.json").read_text("utf-8"))
        self.found = json.loads((data / "search.json").read_text("utf-8")) if finds_extended_mix else []

    def get_playlist(self, playlistId: str, limit: int | None = 100) -> dict[str, Any]:
        if playlistId != self.playlist["id"]:
            # What ytmusicapi raises for a playlist that is private or does not exist.
            raise KeyError("Unable to find 'contents' using path [...]")
        return {**self.playlist, "tracks": self.playlist["tracks"][:limit]}

    def get_album(self, browseId: str) -> dict[str, Any]:
        if browseId != self.album["id"]:
            raise KeyError("Unable to find 'contents' using path [...]")
        return dict(self.album)

    def search(self, query: str, filter: str) -> list[dict[str, Any]]:
        return list(self.found)


class BrokenSearch(FakeYouTubeMusic):
    """Fails to search for one title, or for any."""

    def __init__(self, title: str = "") -> None:
        super().__init__()
        self.title = title

    def search(self, query: str, filter: str) -> list[dict[str, Any]]:
        if self.title in query:
            raise YTMusicServerError("Server returned HTTP 503: Service Unavailable.")
        return super().search(query, filter)


class FakeYouTube:
    """Knows the video of the entry that YouTube Music shows greyed out.

    Has the audio of the music video as AAC only, and that of the others as Opus as well.
    One video may be broken: its download fails, or YouTube does not play it at all.
    """

    def __init__(self, broken: str | None = None, *, unplayable: str | None = None) -> None:
        self.errors: dict[str | None, Exception] = {}
        if broken:
            self.errors[broken] = DownloadFailed("HTTP Error 403: Forbidden")
        if unplayable:
            self.errors[unplayable] = VideoUnplayable("Video unavailable")
        self.fetched: list[tuple[Track, AudioSettings]] = []

    def list_videos(self, playlist_id: str) -> list[Video]:
        return [Video("greyed-out", "No Scrubs", "Kevin McKay")]

    def best_format(self, video_id: str) -> str:
        if video_id in self.errors:
            raise self.errors[video_id]
        return "m4a" if video_id == "cS-kmwDhBAQ" else "opus"

    def fetch(self, track: Track, settings: AudioSettings, directory: Path) -> Audio:
        if track.video_id in self.errors:
            raise self.errors[track.video_id]
        self.fetched.append((track, settings))
        file = directory / f"{track.video_id}.{EXTENSIONS[settings.format]}"
        file.write_text(f"audio of {track.video_id}")
        return Audio(file, copied=settings.format in ("m4a", "opus"))


@pytest.fixture(autouse=True)
def ffmpeg_installed(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    programs = tmp_path_factory.mktemp("programs")
    for name in ("ffmpeg", "ffprobe"):
        program = programs / (f"{name}.exe" if os.name == "nt" else name)
        program.touch(mode=0o755)
    monkeypatch.setenv("PATH", str(programs))
    return programs


class Terminal:
    """Makes nextrack believe that someone sits at a terminal, and gives their answers."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._monkeypatch = monkeypatch
        self.input = io.StringIO()

    def will_answer(self, *answers: str) -> None:
        """After these answers the input ends, as with Ctrl+D."""
        # Not earlier, because pytest replaces the output between the fixtures and the test.
        self._monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
        self.input = io.StringIO("".join(f"{answer}\n" for answer in answers))
        self._monkeypatch.setattr(self.input, "isatty", lambda: True)
        self._monkeypatch.setattr(sys, "stdin", self.input)

    @property
    def unused_answers(self) -> list[str]:
        return self.input.read().splitlines()


def nextrack(
    *args: str,
    youtube: FakeYouTube | None = None,
    youtube_music: FakeYouTubeMusic | None = None,
    confirmed: bool = True,
) -> int:
    """Runs with --yes unless it is a dry run or confirmed is False."""
    return main(
        [*args, "--yes"] if confirmed and "--dry-run" not in args else args,
        youtube_music=youtube_music or FakeYouTubeMusic(),
        youtube=youtube or FakeYouTube(),
    )


def files_in(directory: Path) -> dict[str, str]:
    return {
        file.relative_to(directory).as_posix(): file.read_text()
        for file in directory.rglob("*")
        if file.is_file()
    }


def failure_summary(errors: str) -> str:
    """What nextrack says at the end of a run in which a single track failed."""
    return errors.split("1 track failed:\n")[1]


def test_extended_mix_is_downloaded_under_its_own_name(tmp_path: Path) -> None:
    youtube_music = FakeYouTubeMusic(finds_extended_mix=True)

    exit_code = nextrack(URL, "-o", str(tmp_path), youtube_music=youtube_music)

    assert exit_code == 0
    assert files_in(tmp_path) == {
        SONG: "audio of 0RlxUPQgAIM",
        MUSIC_VIDEO: "audio of cS-kmwDhBAQ",
        USER_UPLOAD: "audio of rapOi7-_CHE",
        EXTENDED_MIX: "audio of oA4WPyknEwA",
    }


@pytest.mark.parametrize(
    "youtube_music", [FakeYouTubeMusic(finds_extended_mix=True), BrokenSearch()]
)
def test_every_track_is_downloaded_as_it_is_without_a_search(
    youtube_music: FakeYouTubeMusic, tmp_path: Path
) -> None:
    exit_code = nextrack(
        URL, "-o", str(tmp_path), "--no-extended-search", youtube_music=youtube_music
    )

    assert exit_code == 0
    assert files_in(tmp_path) == {
        SONG: "audio of 0RlxUPQgAIM",
        MUSIC_VIDEO: "audio of cS-kmwDhBAQ",
        USER_UPLOAD: "audio of rapOi7-_CHE",
        GREYED_OUT: "audio of greyed-out",
    }


def test_track_whose_search_failed_is_not_downloaded_as_it_is(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(URL, "-o", str(tmp_path), youtube_music=BrokenSearch("Somebody"))

    output, errors = capsys.readouterr()
    assert exit_code == 1
    assert set(files_in(tmp_path)) == {SONG, USER_UPLOAD, GREYED_OUT}
    assert "3 downloaded, 0 already there, 0 not available, 0 duplicates, 1 failed" in output
    summary = failure_summary(errors)
    assert (
        "[2/4] Could not search for an extended mix of FISHER, Gotye, Chris Lake - Somebody: "
        "Server returned HTTP 503: Service Unavailable." in summary
    )


def test_track_whose_extended_mix_cannot_be_downloaded_is_not_downloaded_as_it_is(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(
        URL,
        "-o",
        str(tmp_path),
        youtube_music=FakeYouTubeMusic(finds_extended_mix=True),
        youtube=FakeYouTube(broken="oA4WPyknEwA"),
    )

    assert exit_code == 1
    assert set(files_in(tmp_path)) == {SONG, MUSIC_VIDEO, USER_UPLOAD}
    summary = failure_summary(capsys.readouterr().err)
    assert "[4/4] Download failed: Kevin McKay, Giovi - No Scrubs (Extended Mix) (HTTP" in summary


def test_dry_run_shows_the_preferred_versions_and_downloads_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = FakeYouTubeMusic(finds_extended_mix=True)

    exit_code = nextrack(
        URL, "-o", str(tmp_path / "new"), "--dry-run", youtube_music=youtube_music
    )

    assert exit_code == 0
    assert capsys.readouterr().out.splitlines()[1:] == [
        "[1/4] David Novacek, George Cooper - Sientela (Radio Edit)",
        "[2/4] FISHER, Gotye, Chris Lake - Somebody",
        "[3/4] Cr2 Records - Matt Sassari - Give It to Me - Full Vocal Mix",
        "[4/4] Kevin McKay, Giovi - No Scrubs -> Kevin McKay, Giovi - No Scrubs (Extended Mix)",
        "Dry run: 1 extended mix, 0 duplicates and 0 existing files found, nothing downloaded",
    ]
    assert list(tmp_path.iterdir()) == []


def test_dry_run_goes_on_after_a_failed_search(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(
        URL, "-o", str(tmp_path), "--dry-run", youtube_music=BrokenSearch("Somebody")
    )

    output, errors = capsys.readouterr()
    assert exit_code == 1
    assert "[1/4] David Novacek" in output
    assert "[2/4]" not in output
    assert "[4/4] Kevin McKay" in output
    summary = failure_summary(errors)
    assert "[2/4] Could not search for an extended mix of FISHER" in summary
    assert "--dry-run" in summary.split("To try again, run:")[1]


def test_dry_run_without_a_search_shows_every_track_as_it_is(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(
        URL, "-o", str(tmp_path), "--dry-run", "--no-extended-search", youtube_music=BrokenSearch()
    )

    assert exit_code == 0
    assert "[4/4] Kevin McKay, Giovi - No Scrubs\n" in capsys.readouterr().out
    assert files_in(tmp_path) == {}


def playlist_entry(video_id: str | None, title: str, *artists: str) -> dict[str, Any]:
    """An entry of a playlist as ytmusicapi returns it, greyed out if it has no video ID."""
    return {
        "videoId": video_id,
        "title": title,
        "artists": [{"name": artist, "id": None} for artist in artists],
        "album": None,
        "isAvailable": video_id is not None,
        "videoType": "MUSIC_VIDEO_TYPE_ATV" if video_id else None,
        "duration_seconds": 128,
    }


def music_with(*entries: dict[str, Any], finds_extended_mix: bool = False) -> FakeYouTubeMusic:
    youtube_music = FakeYouTubeMusic(finds_extended_mix=finds_extended_mix)
    youtube_music.playlist["tracks"] = list(entries)
    return youtube_music


BY_ID = ("--filename-template", "%(id)s")
"""Keeps duplicates from being skipped just because their file is there already."""


def test_only_the_first_of_several_duplicates_is_downloaded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = music_with(
        playlist_entry("first", "Foo", "A"),
        playlist_entry("other", "Bar", "A"),
        playlist_entry("second", "Foo", "A"),
        playlist_entry("third", "Foo", "A"),
    )

    exit_code = nextrack(URL, "-o", str(tmp_path), *BY_ID, youtube_music=youtube_music)

    assert exit_code == 0
    assert files_in(tmp_path) == {"first.m4a": "audio of first", "other.m4a": "audio of other"}
    output = capsys.readouterr().out
    assert "[3/4] Duplicate of [1/4]: A - Foo\n" in output
    assert "[4/4] Duplicate of [1/4]: A - Foo\n" in output
    assert "Done: 2 downloaded, 0 already there, 0 not available, 2 duplicates" in output


def test_track_and_its_extended_mix_are_duplicates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = music_with(
        playlist_entry("track", "No Scrubs", "Kevin McKay", "Giovi"),
        # The same entry as the search finds, although the playlist credits it differently.
        playlist_entry("oA4WPyknEwA", "No Scrubs - Extended", "Kevin McKay"),
        finds_extended_mix=True,
    )

    nextrack(URL, "-o", str(tmp_path), *BY_ID, youtube_music=youtube_music)

    assert files_in(tmp_path) == {"oA4WPyknEwA.m4a": "audio of oA4WPyknEwA"}
    assert "[2/2] Duplicate of [1/2]: Kevin McKay - No Scrubs - Extended\n" in capsys.readouterr().out


def test_duplicate_of_a_duplicate_is_one_as_well(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = music_with(
        playlist_entry("first", "Foo", "A"),
        # YouTube Music does not always credit the same artists for an entry.
        playlist_entry("first", "Foo", "A", "B"),
        playlist_entry("second", "Foo", "A", "B"),
    )

    nextrack(URL, "-o", str(tmp_path), *BY_ID, youtube_music=youtube_music)

    assert files_in(tmp_path) == {"first.m4a": "audio of first"}
    assert "[3/3] Duplicate of [1/3]: A, B - Foo\n" in capsys.readouterr().out


def test_later_track_steps_in_for_an_unavailable_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = music_with(
        playlist_entry(None, "Foo", "A"),
        playlist_entry(None, "No Scrubs", "Kevin McKay"),
        playlist_entry("foo", "Foo", "A"),
        playlist_entry("scrubs", "No Scrubs", "Kevin McKay"),
        playlist_entry("again", "Foo", "A"),
    )

    exit_code = nextrack(
        URL,
        "-o",
        str(tmp_path),
        *BY_ID,
        youtube_music=youtube_music,
        # YouTube lists a video for the second track, but does not play it.
        youtube=FakeYouTube(unplayable="greyed-out"),
    )

    assert files_in(tmp_path) == {"foo.m4a": "audio of foo", "scrubs.m4a": "audio of scrubs"}
    output = capsys.readouterr().out
    assert "[1/5] Not available: A - Foo" in output
    assert "[2/5] Not available: Kevin McKay - No Scrubs" in output
    assert "[5/5] Duplicate of [3/5]: A - Foo\n" in output
    assert exit_code == 1


def test_duplicate_of_a_failed_track_is_not_tried_as_well(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = music_with(
        playlist_entry("first", "Foo", "A"), playlist_entry("second", "Foo", "A")
    )

    exit_code = nextrack(
        URL,
        "-o",
        str(tmp_path),
        *BY_ID,
        youtube_music=youtube_music,
        youtube=FakeYouTube(broken="first"),
    )

    output, errors = capsys.readouterr()
    assert exit_code == 1
    assert files_in(tmp_path) == {}
    assert "[2/2] Duplicate of [1/2]: A - Foo\n" in output
    assert "1 track failed:" in errors


def test_track_whose_file_already_exists_may_have_duplicates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "first.m4a").write_text("mine")
    youtube_music = music_with(
        playlist_entry("first", "Foo", "A"), playlist_entry("second", "Foo", "A")
    )

    nextrack(URL, "-o", str(tmp_path), *BY_ID, youtube_music=youtube_music)

    assert files_in(tmp_path) == {"first.m4a": "mine"}
    assert "[2/2] Duplicate of [1/2]: A - Foo\n" in capsys.readouterr().out


def test_dry_run_shows_the_duplicates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = music_with(
        playlist_entry("track", "No Scrubs", "Kevin McKay", "Giovi"),
        playlist_entry("oA4WPyknEwA", "No Scrubs (Extended Mix)", "Kevin McKay", "Giovi"),
        playlist_entry("other", "Foo", "A"),
        playlist_entry("video", "No Scrubs (Official Video)", "Kevin McKay", "Giovi"),
        finds_extended_mix=True,
    )

    exit_code = nextrack(URL, "-o", str(tmp_path), "--dry-run", youtube_music=youtube_music)

    assert exit_code == 0
    assert capsys.readouterr().out.splitlines()[1:] == [
        "[1/4] Kevin McKay, Giovi - No Scrubs -> Kevin McKay, Giovi - No Scrubs (Extended Mix)",
        "[2/4] Duplicate of [1/4]: Kevin McKay, Giovi - No Scrubs (Extended Mix)",
        "[3/4] A - Foo",
        "[4/4] Duplicate of [1/4]: Kevin McKay, Giovi - No Scrubs (Official Video)"
        " -> Kevin McKay, Giovi - No Scrubs (Extended Mix)",
        "Dry run: 2 extended mixes, 2 duplicates and 0 existing files found, nothing downloaded",
    ]
    assert files_in(tmp_path) == {}


def test_dry_run_does_not_call_a_track_the_duplicate_of_one_without_a_video(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = music_with(playlist_entry(None, "Foo", "A"), playlist_entry("foo", "Foo", "A"))

    nextrack(URL, "-o", str(tmp_path), "--dry-run", youtube_music=youtube_music)

    assert "[2/2] A - Foo\n" in capsys.readouterr().out


def test_unavailable_track_is_reported_and_the_run_goes_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(URL, "-o", str(tmp_path), youtube=FakeYouTube(unplayable="greyed-out"))

    output = capsys.readouterr().out
    assert "[4/4] Not available: Kevin McKay, Giovi - No Scrubs" in output
    assert "3 downloaded, 0 already there, 1 not available" in output
    assert exit_code == 1


def test_unavailable_track_is_not_among_the_failures(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(URL, "-o", str(tmp_path), youtube=FakeYouTube(unplayable="greyed-out"))

    assert exit_code == 1
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("options", [[], ["--format", "best"]])
def test_greyed_out_track_that_youtube_plays_may_fail_like_any_other(
    options: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nextrack(URL, "-o", str(tmp_path), *options, youtube=FakeYouTube(broken="greyed-out"))

    output, errors = capsys.readouterr()
    assert "Not available" not in output
    assert "[4/4] Download failed: Kevin McKay" in failure_summary(errors)


def test_track_that_is_not_greyed_out_fails_if_youtube_does_not_play_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nextrack(URL, "-o", str(tmp_path), youtube=FakeYouTube(unplayable="cS-kmwDhBAQ"))

    assert "[2/4] Download failed: FISHER" in failure_summary(capsys.readouterr().err)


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
    assert f"Somebody (already exists: {MUSIC_VIDEO})\n" in capsys.readouterr().out


def test_failed_download_is_reported_at_the_end_and_the_others_go_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(URL, "-o", str(tmp_path), youtube=FakeYouTube(broken="cS-kmwDhBAQ"))

    output, errors = capsys.readouterr()
    assert exit_code == 1
    assert set(files_in(tmp_path)) == {SONG, USER_UPLOAD, GREYED_OUT}
    assert "3 downloaded, 0 already there, 0 not available, 0 duplicates, 1 failed" in output
    summary = failure_summary(errors)
    assert (
        "[2/4] Download failed: FISHER, Gotye, Chris Lake - Somebody (HTTP Error 403: Forbidden)"
        in summary
    )


def test_run_goes_on_if_a_file_cannot_be_saved(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A file is in the place of the directory for this track.
    (tmp_path / "FISHER").write_text("mine")

    exit_code = nextrack(
        URL, "-o", str(tmp_path), "--filename-template", "%(artists.0)s/%(id)s.%(ext)s"
    )

    output, errors = capsys.readouterr()
    assert exit_code == 1
    assert files_in(tmp_path)["FISHER"] == "mine"
    assert "Kevin McKay/greyed-out.m4a" in files_in(tmp_path)
    assert "3 downloaded, 0 already there, 0 not available, 0 duplicates, 1 failed" in output
    summary = failure_summary(errors)
    assert "[2/4] Could not save the file: FISHER, Gotye, Chris Lake - Somebody (" in summary


QUOTE = '"' if os.name == "nt" else "'"
EXECUTABLE = "nextrack.exe" if os.name == "nt" else "nextrack"


def test_command_to_run_again_can_be_pasted_into_a_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    url = f"{URL}&si=abc"

    nextrack(
        url,
        "-o",
        "my music",
        "--filename-template",
        "%(title)s",
        "--format=mp3",
        youtube=FakeYouTube(broken="cS-kmwDhBAQ"),
    )

    lines = capsys.readouterr().err.splitlines()
    command = lines[lines.index("To try again, run:") + 1].strip()
    assert command == (
        f"nextrack {QUOTE}{url}{QUOTE} -o {QUOTE}my music{QUOTE} "
        f"--filename-template {QUOTE}%(title)s{QUOTE} --format=mp3 --yes"
    )


def test_command_to_run_again_is_the_one_the_user_ran(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["/somewhere/nextrack", URL, "--format", "opus", "-y"])

    main(youtube_music=BrokenSearch(), youtube=FakeYouTube())

    assert f"nextrack {QUOTE}{URL}{QUOTE} --format opus -y\n" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("current_directory", "on_path", "program"),
    [
        pytest.param("my programs", False, f".{os.sep}{EXECUTABLE}", id="next to it"),
        pytest.param("music", True, "nextrack", id="on the PATH"),
        pytest.param(
            "music", False, f"{QUOTE}{{directory}}{os.sep}{EXECUTABLE}{QUOTE}", id="elsewhere"
        ),
    ],
)
def test_command_to_run_again_finds_the_executable(
    current_directory: str,
    on_path: bool,
    program: str,
    ffmpeg_installed: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    directory = tmp_path / "my programs"
    directory.mkdir()
    (tmp_path / "music").mkdir()
    (directory / EXECUTABLE).touch(mode=0o755)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(directory / EXECUTABLE))
    if on_path:
        monkeypatch.setenv("PATH", os.pathsep.join([str(ffmpeg_installed), str(directory)]))
    monkeypatch.chdir(tmp_path / current_directory)

    nextrack(URL, youtube_music=BrokenSearch())

    command = f"{program.format(directory=directory)} {QUOTE}{URL}{QUOTE} --yes"
    assert f"  {command}\n" in capsys.readouterr().err


def test_second_run_only_downloads_what_failed(tmp_path: Path) -> None:
    nextrack(URL, "-o", str(tmp_path), youtube=FakeYouTube(broken="cS-kmwDhBAQ"))
    youtube = FakeYouTube()

    exit_code = nextrack(URL, "-o", str(tmp_path), youtube=youtube)

    assert exit_code == 0
    assert [track.video_id for track, _ in youtube.fetched] == ["cS-kmwDhBAQ"]


def test_failures_are_listed_even_if_the_user_stops_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    class Stopped(FakeYouTube):
        def fetch(self, track: Track, settings: AudioSettings, directory: Path) -> Audio:
            if track.greyed_out:
                raise KeyboardInterrupt
            return super().fetch(track, settings, directory)

    exit_code = nextrack(URL, "-o", str(tmp_path), youtube=Stopped(broken="cS-kmwDhBAQ"))

    errors = capsys.readouterr().err
    assert exit_code == 1
    assert "Stopped. Files downloaded so far are kept." in errors
    assert "Somebody" in failure_summary(errors)


UPDATE = "uv tool upgrade nextrack"


def test_update_is_suggested_after_a_failed_download(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nextrack(URL, "-o", str(tmp_path), youtube=FakeYouTube(broken="cS-kmwDhBAQ"))

    assert UPDATE in capsys.readouterr().err


def test_latest_release_is_suggested_as_the_update_of_the_executable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    nextrack(URL, "-o", str(tmp_path), youtube=FakeYouTube(broken="cS-kmwDhBAQ"))

    errors = capsys.readouterr().err
    assert "https://github.com/theChroma/nextrack/releases/latest" in errors
    assert UPDATE not in errors


def test_update_is_not_suggested_if_no_download_failed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nextrack(URL, "-o", str(tmp_path), youtube_music=BrokenSearch("Somebody"))

    assert UPDATE not in capsys.readouterr().err


def test_nothing_is_said_about_failures_if_there_are_none(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(URL, "-o", str(tmp_path))

    assert exit_code == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("missing", ["ffmpeg", "ffprobe"])
def test_nothing_starts_without_ffmpeg(
    missing: str, ffmpeg_installed: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    next(ffmpeg_installed.glob(f"{missing}*")).unlink()

    exit_code = nextrack(URL, "-o", str(tmp_path))

    assert exit_code == 1
    assert capsys.readouterr().err.startswith(f"Error: {missing} was not found")
    assert files_in(tmp_path) == {}


def test_private_or_unknown_playlist_gives_a_clear_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack("https://music.youtube.com/playlist?list=PLother", "-o", str(tmp_path))

    assert exit_code == 1
    assert "public or unlisted" in capsys.readouterr().err


def test_answer_that_is_not_json_gives_a_clear_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    class ErrorPage(FakeYouTubeMusic):
        def get_playlist(self, playlistId: str, limit: int | None = 100) -> dict[str, Any]:
            return dict(json.loads("<html>"))

    exit_code = nextrack(URL, "-o", str(tmp_path), youtube_music=ErrorPage())

    assert exit_code == 1
    assert "YouTube Music did not return this playlist" in capsys.readouterr().err


def test_link_without_a_playlist_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        nextrack("https://music.youtube.com/watch?v=cS-kmwDhBAQ")

    assert exit_info.value.code == 2
    errors = capsys.readouterr().err
    assert errors.startswith("Usage: nextrack ")
    assert "\nError: Not a link to a YouTube Music playlist" in errors


@pytest.mark.parametrize("target", ["file", "file/new/library"])
def test_target_that_is_or_lies_in_a_file_gives_a_clear_message_before_the_search(
    target: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "file").write_text("mine")

    exit_code = nextrack(URL, "-o", str(tmp_path / target))

    output, errors = capsys.readouterr()
    assert exit_code == 1
    assert "Cannot use" in errors
    assert "[1/4]" not in output
    assert files_in(tmp_path) == {"file": "mine"}


def test_titles_the_terminal_cannot_show_do_not_stop_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Windows uses such an encoding when the output goes to a file.
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="ascii"))
    youtube_music = FakeYouTubeMusic()
    youtube_music.playlist["title"] = "日本"

    main([URL, "-o", str(tmp_path), "--yes"], youtube_music=youtube_music, youtube=FakeYouTube())

    assert SONG in files_in(tmp_path)


def test_format_decides_on_the_extension(tmp_path: Path) -> None:
    youtube = FakeYouTube()

    nextrack(URL, "-o", str(tmp_path), "--format", "vorbis", youtube=youtube)

    assert SONG.replace(".m4a", ".ogg") in files_in(tmp_path)
    assert {settings.format for _, settings in youtube.fetched} == {"vorbis"}


def test_best_format_is_whatever_youtube_has_of_each_track(tmp_path: Path) -> None:
    nextrack(URL, "-o", str(tmp_path), "--format", "best")

    assert set(files_in(tmp_path)) == {
        SONG.replace(".m4a", ".opus"),
        MUSIC_VIDEO,
        USER_UPLOAD.replace(".m4a", ".opus"),
        GREYED_OUT.replace(".m4a", ".opus"),
    }


def test_existing_file_is_kept_with_the_best_format_too(tmp_path: Path) -> None:
    (tmp_path / MUSIC_VIDEO).write_text("mine")
    (tmp_path / SONG).write_text("another format")

    nextrack(URL, "-o", str(tmp_path), "--format", "best")

    files = files_in(tmp_path)
    assert files[MUSIC_VIDEO] == "mine"
    assert files[SONG.replace(".m4a", ".opus")] == "audio of 0RlxUPQgAIM"


def test_unavailable_track_does_not_stop_a_run_with_the_best_format(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube = FakeYouTube(unplayable="greyed-out")

    nextrack(URL, "-o", str(tmp_path), "--format", "best", youtube=youtube)

    output = capsys.readouterr().out
    assert "[4/4] Not available: Kevin McKay, Giovi - No Scrubs" in output
    assert "3 downloaded, 0 already there, 1 not available" in output


def test_track_whose_audio_cannot_be_converted_is_not_called_unavailable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    class Unconvertible(FakeYouTube):
        def fetch(self, track: Track, settings: AudioSettings, directory: Path) -> Audio:
            if track.greyed_out:
                raise ConversionFailed("Cannot turn the audio into m4a: Invalid data")
            return super().fetch(track, settings, directory)

    exit_code = nextrack(URL, "-o", str(tmp_path), youtube=Unconvertible())

    output, errors = capsys.readouterr()
    assert exit_code == 1
    assert "Not available" not in output
    assert (
        "[4/4] Conversion failed: Kevin McKay, Giovi - No Scrubs "
        "(Cannot turn the audio into m4a: Invalid data)" in failure_summary(errors)
    )


def test_run_goes_on_if_the_audio_of_a_track_cannot_be_converted(tmp_path: Path) -> None:
    class Unconvertible(FakeYouTube):
        def fetch(self, track: Track, settings: AudioSettings, directory: Path) -> Audio:
            if track.title == "Somebody":
                raise ConversionFailed("Cannot turn the audio into m4a: Invalid data")
            return super().fetch(track, settings, directory)

    nextrack(URL, "-o", str(tmp_path), youtube=Unconvertible())

    assert set(files_in(tmp_path)) == {SONG, USER_UPLOAD, GREYED_OUT}


@pytest.mark.parametrize("quality", ["0", "5", "10", "320K", "192k", "128"])
def test_quality_may_be_a_level_or_a_bitrate(quality: str, tmp_path: Path) -> None:
    youtube = FakeYouTube()

    nextrack(URL, "-o", str(tmp_path), "--format", "mp3", "--audio-quality", quality, youtube=youtube)

    assert {settings.quality for _, settings in youtube.fetched} == {quality}


def test_best_quality_is_the_default(tmp_path: Path) -> None:
    youtube = FakeYouTube()

    nextrack(URL, "-o", str(tmp_path), youtube=youtube)

    assert {settings.quality for _, settings in youtube.fetched} == {"0"}


QUALITY_IGNORED = "--audio-quality has no effect"


def test_quality_without_effect_is_mentioned_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nextrack(URL, "-o", str(tmp_path), "--audio-quality", "320K")

    assert capsys.readouterr().out.count(QUALITY_IGNORED) == 1


@pytest.mark.parametrize("options", [[], ["--format", "mp3", "--audio-quality", "320K"]])
def test_quality_is_not_mentioned_if_it_was_not_given_or_had_an_effect(
    options: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nextrack(URL, "-o", str(tmp_path), *options)

    assert QUALITY_IGNORED not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("--format", "aiff"),
        ("--audio-quality", "good"),
        ("--audio-quality", "-1"),
        ("--audio-quality", "5K"),
        ("--audio-quality", ""),
        ("--filename-template", "%(title"),
        ("--filename-template", ""),
    ],
)
def test_unusable_value_is_a_usage_error(
    option: str, value: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        nextrack(URL, f"{option}={value}")

    assert exit_info.value.code == 2
    assert option in capsys.readouterr().err


def test_template_may_sort_the_files_into_directories(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    template = "%(artists.0)s/%(title)s.%(ext)s"
    (tmp_path / "FISHER").mkdir()
    (tmp_path / "FISHER" / "Somebody.m4a").write_text("mine")

    exit_code = nextrack(URL, "-o", str(tmp_path), "--filename-template", template)

    assert exit_code == 0
    assert files_in(tmp_path) == {
        "David Novacek/Sientela (Radio Edit).m4a": "audio of 0RlxUPQgAIM",
        "FISHER/Somebody.m4a": "mine",
        "Cr2 Records/Matt Sassari - Give It to Me - Full Vocal Mix.m4a": "audio of rapOi7-_CHE",
        "Kevin McKay/No Scrubs.m4a": "audio of greyed-out",
    }


def test_template_may_contain_the_year_of_the_album(tmp_path: Path) -> None:
    template = "%(release_year|Unknown)s/%(id)s.%(ext)s"

    nextrack(URL, "-o", str(tmp_path), "--filename-template", template)

    assert {"2024/0RlxUPQgAIM.m4a", "Unknown/cS-kmwDhBAQ.m4a"} <= set(files_in(tmp_path))


def test_everything_known_about_a_track_is_there_for_the_tags(tmp_path: Path) -> None:
    youtube = FakeYouTube()

    nextrack(URL, "-o", str(tmp_path), youtube=youtube)

    track = youtube.fetched[0][0]
    assert (track.title, track.artists) == ("Sientela (Radio Edit)", ("David Novacek", "George Cooper"))
    assert (track.album, track.year) == ("Sientela", 2024)


def test_tags_and_cover_are_on_unless_switched_off(tmp_path: Path) -> None:
    def embedded(*options: str) -> tuple[bool, bool]:
        youtube = FakeYouTube()
        nextrack(URL, "-o", str(tmp_path / "-".join(["files", *options])), *options, youtube=youtube)
        settings = youtube.fetched[0][1]
        return settings.embed_metadata, settings.embed_thumbnail

    assert embedded() == (True, True)
    assert embedded("--no-embed-metadata") == (False, True)
    assert embedded("--no-embed-thumbnail") == (True, False)


def test_track_whose_album_cannot_be_read_is_downloaded_without_the_year(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = FakeYouTubeMusic()
    youtube_music.album["id"] = "another"

    exit_code = nextrack(
        URL, "-o", str(tmp_path), "--no-extended-search", youtube_music=youtube_music
    )

    assert exit_code == 0
    assert SONG in files_in(tmp_path)
    assert "No year for David Novacek, George Cooper - Sientela (Radio Edit)" in capsys.readouterr().err


def test_help_explains_every_option(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        nextrack("--help")

    help_text = capsys.readouterr().out
    assert exit_info.value.code == 0
    for option in (
        "--format",
        "--audio-quality",
        "--filename-template",
        "--no-embed-metadata",
        "--no-embed-thumbnail",
        "--no-extended-search",
        "--on-conflict",
        "--refresh",
        "--yes",
        "--dry-run",
        "--version",
    ):
        assert option in help_text


def test_help_starts_everything_with_a_capital_letter(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Wide enough for each explanation to be in the same line as its option.
    monkeypatch.setenv("COLUMNS", "1000")

    with pytest.raises(SystemExit):
        nextrack("--help")

    lines = [line for line in capsys.readouterr().out.splitlines() if line]
    explanations = [line.split("  ")[-1].strip() for line in lines if line.startswith("  ")]
    headings = [line for line in lines if not line.startswith((" ", "https://"))]
    assert "Show this help and exit" in explanations
    assert {"Arguments:", "Options:"} <= set(headings)
    assert [text for text in explanations + headings if text[0].islower()] == []


def test_help_ends_with_the_legal_notice(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        nextrack("--help")

    assert capsys.readouterr().out.endswith(
        "Copyright (C) 2026 theChroma. Licensed under GPL-3.0-or-later, without any warranty.\n"
        "You may redistribute it under the terms of that license:\n"
        "https://github.com/theChroma/nextrack/blob/main/LICENSE\n"
    )


def test_version_is_that_of_the_project(capsys: pytest.CaptureFixture[str]) -> None:
    project = tomllib.loads((Path(__file__).parents[2] / "pyproject.toml").read_text("utf-8"))

    with pytest.raises(SystemExit) as exit_info:
        nextrack("--version")

    assert exit_info.value.code == 0
    assert capsys.readouterr().out == f"nextrack {project['project']['version']}\n"


@pytest.fixture
def terminal(monkeypatch: pytest.MonkeyPatch) -> Terminal:
    return Terminal(monkeypatch)


def test_user_decides_about_each_existing_file_before_the_first_download(
    tmp_path: Path, terminal: Terminal, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in (SONG, USER_UPLOAD):
        (tmp_path / name).write_text("mine")
    terminal.will_answer("r", "s")

    exit_code = nextrack(URL, "-o", str(tmp_path))

    assert exit_code == 0
    assert files_in(tmp_path) == {
        SONG: "audio of 0RlxUPQgAIM",
        MUSIC_VIDEO: "audio of cS-kmwDhBAQ",
        USER_UPLOAD: "mine",
        GREYED_OUT: "audio of greyed-out",
    }
    output = capsys.readouterr().out
    questions, downloads = output.split("Downloading:", maxsplit=1)
    assert f"[1/4] Already exists: {SONG}" in questions
    assert f"[3/4] Already exists: {USER_UPLOAD}" in questions
    assert "Already exists:" not in downloads


THREE_CONFLICTS = (SONG, MUSIC_VIDEO, USER_UPLOAD)


def with_three_conflicts(directory: Path) -> Path:
    for name in THREE_CONFLICTS:
        (directory / name).write_text("mine")
    return directory


def replaced_in(directory: Path) -> list[str]:
    files = files_in(directory)
    return [name for name in THREE_CONFLICTS if files[name] != "mine"]


@pytest.mark.parametrize(
    ("answers", "replaced"),
    [
        (["", "r", ""], [MUSIC_VIDEO]),
        (["replace", "SKIP", " R "], [SONG, USER_UPLOAD]),
        (["ra"], [SONG, MUSIC_VIDEO, USER_UPLOAD]),
        (["s", "ra"], [MUSIC_VIDEO, USER_UPLOAD]),
        (["r", "sa"], [SONG]),
    ],
)
def test_answer_may_apply_to_all_remaining_files_and_skip_is_the_default(
    answers: list[str], replaced: list[str], tmp_path: Path, terminal: Terminal
) -> None:
    terminal.will_answer(*answers, "unused")

    nextrack(URL, "-o", str(with_three_conflicts(tmp_path)))

    assert replaced_in(tmp_path) == replaced
    assert terminal.unused_answers == ["unused"]


def test_question_is_repeated_if_the_answer_is_not_understood(
    tmp_path: Path, terminal: Terminal
) -> None:
    terminal.will_answer("yes", "r", "sa")

    nextrack(URL, "-o", str(with_three_conflicts(tmp_path)))

    assert replaced_in(tmp_path) == [SONG]


def test_files_are_kept_if_the_user_ends_the_input(tmp_path: Path, terminal: Terminal) -> None:
    terminal.will_answer("r")

    exit_code = nextrack(URL, "-o", str(with_three_conflicts(tmp_path)))

    assert exit_code == 0
    assert replaced_in(tmp_path) == [SONG]
    assert GREYED_OUT in files_in(tmp_path)


@pytest.mark.parametrize(
    ("choice", "replaced"), [("skip", []), ("replace", [SONG, MUSIC_VIDEO, USER_UPLOAD])]
)
def test_option_decides_about_all_existing_files_without_asking(
    choice: str, replaced: list[str], tmp_path: Path, terminal: Terminal
) -> None:
    terminal.will_answer("unused")

    exit_code = nextrack(
        URL, "-o", str(with_three_conflicts(tmp_path)), "--on-conflict", choice
    )

    assert exit_code == 0
    assert replaced_in(tmp_path) == replaced
    assert terminal.unused_answers == ["unused"]


@pytest.mark.parametrize("answers", [["y"], ["YES"], [""], ["what", "y"]])
def test_tracks_are_downloaded_once_the_user_confirms(
    answers: list[str], tmp_path: Path, terminal: Terminal, capsys: pytest.CaptureFixture[str]
) -> None:
    terminal.will_answer(*answers, "unused")

    exit_code = nextrack(URL, "-o", str(tmp_path), confirmed=False)

    assert exit_code == 0
    assert set(files_in(tmp_path)) == {SONG, MUSIC_VIDEO, USER_UPLOAD, GREYED_OUT}
    assert terminal.unused_answers == ["unused"]
    before, _ = capsys.readouterr().out.split("Downloading:", maxsplit=1)
    overview, question = before.split("0 existing files found\n")
    assert "[4/4] Kevin McKay, Giovi - No Scrubs\n" in overview
    assert "Download 4 tracks? [Y/n]" in question


@pytest.mark.parametrize("answers", [["n"], ["No"], []])
def test_nothing_is_downloaded_unless_the_user_confirms(
    answers: list[str], tmp_path: Path, terminal: Terminal, capsys: pytest.CaptureFixture[str]
) -> None:
    terminal.will_answer(*answers)
    youtube = FakeYouTube()

    exit_code = nextrack(
        URL, "-o", str(tmp_path / "new" / "library"), youtube=youtube, confirmed=False
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert youtube.fetched == []
    assert list(tmp_path.iterdir()) == []
    assert output.endswith("Nothing downloaded.\n")


def test_user_confirms_after_deciding_about_the_existing_files(
    tmp_path: Path, terminal: Terminal, capsys: pytest.CaptureFixture[str]
) -> None:
    terminal.will_answer("r", "sa", "n")

    nextrack(URL, "-o", str(with_three_conflicts(tmp_path)), confirmed=False)

    assert replaced_in(tmp_path) == []
    assert "Download 2 tracks? [Y/n]" in capsys.readouterr().out
    assert terminal.unused_answers == []


def test_user_is_not_asked_to_confirm_if_there_is_nothing_to_download(
    tmp_path: Path, terminal: Terminal
) -> None:
    nextrack(URL, "-o", str(tmp_path))
    terminal.will_answer("sa", "unused")

    exit_code = nextrack(URL, "-o", str(tmp_path), confirmed=False)

    assert exit_code == 0
    assert terminal.unused_answers == ["unused"]


def test_without_a_terminal_nothing_starts_unless_it_is_confirmed_by_the_option(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(URL, "-o", str(tmp_path / "new"), confirmed=False)

    output, errors = capsys.readouterr()
    assert exit_code == 1
    assert output == ""
    assert "Use --yes" in errors
    assert list(tmp_path.iterdir()) == []


NO_TERMINAL = "Existing files are skipped, because there is no terminal to ask in"


@pytest.mark.parametrize("options", [[], ["--on-conflict", "ask"]])
def test_existing_files_are_skipped_and_this_is_said_without_a_terminal(
    options: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(URL, "-o", str(with_three_conflicts(tmp_path)), *options)

    assert exit_code == 0
    assert replaced_in(tmp_path) == []
    before, _ = capsys.readouterr().out.split("Downloading:")
    assert before.count(NO_TERMINAL) == 1


def test_missing_terminal_is_not_mentioned_if_there_is_nothing_to_ask(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nextrack(URL, "-o", str(tmp_path))
    nextrack(URL, "-o", str(tmp_path), "--on-conflict", "skip")

    assert NO_TERMINAL not in capsys.readouterr().out


def test_only_the_file_with_the_same_extension_is_replaced(tmp_path: Path) -> None:
    (tmp_path / MUSIC_VIDEO).write_text("mine")
    (tmp_path / MUSIC_VIDEO.replace(".m4a", ".mp3")).write_text("mine")

    nextrack(URL, "-o", str(tmp_path), "--on-conflict", "replace")

    files = files_in(tmp_path)
    assert files[MUSIC_VIDEO] == "audio of cS-kmwDhBAQ"
    assert files[MUSIC_VIDEO.replace(".m4a", ".mp3")] == "mine"


def test_existing_file_is_kept_if_the_new_one_cannot_be_downloaded(tmp_path: Path) -> None:
    (tmp_path / MUSIC_VIDEO).write_text("mine")

    exit_code = nextrack(
        URL,
        "-o",
        str(tmp_path),
        "--on-conflict",
        "replace",
        youtube=FakeYouTube(broken="cS-kmwDhBAQ"),
    )

    assert exit_code == 1
    assert files_in(tmp_path)[MUSIC_VIDEO] == "mine"


BY_TITLE = ("--filename-template", "%(title)s")


@pytest.mark.parametrize("options", [[], ["--on-conflict", "replace"]])
def test_of_different_tracks_with_the_same_file_name_only_the_first_is_downloaded(
    options: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = music_with(
        playlist_entry("first", "Foo", "A"),
        playlist_entry("second", "FOO", "B"),
        playlist_entry("third", "Bar", "B"),
    )

    exit_code = nextrack(
        URL, "-o", str(tmp_path), *BY_TITLE, *options, youtube_music=youtube_music
    )

    output, errors = capsys.readouterr()
    assert exit_code == 1
    assert files_in(tmp_path) == {"Foo.m4a": "audio of first", "Bar.m4a": "audio of third"}
    assert "2 downloaded, 0 already there, 0 not available, 0 duplicates, 1 failed" in output
    summary = failure_summary(errors)
    assert "[2/3] Same file name as [1/3]: B - FOO and A - Foo would both be FOO.m4a." in summary
    assert "--filename-template" in summary.split("To try again")[0]


def test_shared_file_names_are_reported_before_the_first_download(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    class Listening(FakeYouTube):
        errors_before: str | None = None

        def fetch(self, track: Track, settings: AudioSettings, directory: Path) -> Audio:
            if self.errors_before is None:
                self.errors_before = capsys.readouterr().err
            return super().fetch(track, settings, directory)

    youtube = Listening()
    youtube_music = music_with(
        playlist_entry("first", "Foo", "A"), playlist_entry("second", "Foo", "B")
    )

    nextrack(URL, "-o", str(tmp_path), *BY_TITLE, youtube=youtube, youtube_music=youtube_music)

    assert youtube.errors_before and "Same file name as [1/2]" in youtube.errors_before


def test_track_never_replaces_the_file_of_a_different_track(tmp_path: Path) -> None:
    (tmp_path / "Foo.m4a").write_text("mine")
    youtube_music = music_with(
        playlist_entry("first", "Foo", "A"), playlist_entry("second", "Foo", "B")
    )

    nextrack(
        URL, "-o", str(tmp_path), *BY_TITLE, "--on-conflict", "replace", youtube_music=youtube_music
    )

    assert files_in(tmp_path) == {"Foo.m4a": "audio of first"}


def test_unavailable_track_does_not_take_a_file_name(tmp_path: Path) -> None:
    youtube_music = music_with(
        playlist_entry(None, "Foo", "A"),
        playlist_entry(None, "No Scrubs", "Kevin McKay"),
        playlist_entry("foo", "Foo", "B"),
        playlist_entry("scrubs", "No Scrubs", "TLC"),
    )

    nextrack(
        URL,
        "-o",
        str(tmp_path),
        *BY_TITLE,
        youtube_music=youtube_music,
        youtube=FakeYouTube(unplayable="greyed-out"),
    )

    assert files_in(tmp_path) == {
        "Foo.m4a": "audio of foo",
        "No Scrubs.m4a": "audio of scrubs",
    }


def test_failed_track_keeps_its_file_name(tmp_path: Path) -> None:
    youtube_music = music_with(
        playlist_entry(None, "No Scrubs", "Kevin McKay"),
        playlist_entry("scrubs", "No Scrubs", "TLC"),
    )

    nextrack(
        URL,
        "-o",
        str(tmp_path),
        *BY_TITLE,
        youtube_music=youtube_music,
        youtube=FakeYouTube(broken="greyed-out"),
    )

    assert files_in(tmp_path) == {}


@pytest.mark.parametrize("choice", ["ask", "skip"])
def test_file_of_a_track_that_became_unavailable_is_still_skipped(
    choice: str, tmp_path: Path, terminal: Terminal, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / GREYED_OUT).write_text("mine")
    terminal.will_answer("unused")

    exit_code = nextrack(
        URL,
        "-o",
        str(tmp_path),
        "--on-conflict",
        choice,
        youtube=FakeYouTube(unplayable="greyed-out"),
    )

    assert exit_code == 0
    assert files_in(tmp_path)[GREYED_OUT] == "mine"
    assert f"(already exists: {GREYED_OUT})\n" in capsys.readouterr().out
    assert terminal.unused_answers == ["unused"]


def test_later_track_replaces_the_file_in_place_of_an_unavailable_one(tmp_path: Path) -> None:
    (tmp_path / "Kevin McKay - No Scrubs.m4a").write_text("mine")
    youtube_music = music_with(
        playlist_entry(None, "No Scrubs", "Kevin McKay"),
        playlist_entry("scrubs", "No Scrubs", "Kevin McKay"),
    )

    nextrack(
        URL,
        "-o",
        str(tmp_path),
        "--on-conflict",
        "replace",
        youtube_music=youtube_music,
        youtube=FakeYouTube(unplayable="greyed-out"),
    )

    assert files_in(tmp_path) == {"Kevin McKay - No Scrubs.m4a": "audio of scrubs"}


def test_user_is_asked_before_the_first_download_about_the_file_of_a_track_that_steps_in(
    tmp_path: Path, terminal: Terminal, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "scrubs.m4a").write_text("mine")
    youtube_music = music_with(
        playlist_entry("foo", "Foo", "A"),
        playlist_entry(None, "No Scrubs", "Kevin McKay"),
        playlist_entry("scrubs", "No Scrubs", "Kevin McKay"),
    )
    terminal.will_answer("r")

    nextrack(
        URL,
        "-o",
        str(tmp_path),
        *BY_ID,
        youtube_music=youtube_music,
        youtube=FakeYouTube(unplayable="greyed-out"),
    )

    assert files_in(tmp_path) == {"foo.m4a": "audio of foo", "scrubs.m4a": "audio of scrubs"}
    assert "[3/3] Already exists: scrubs.m4a" in capsys.readouterr().out.split("Downloading:")[0]


def test_dry_run_shows_existing_files_and_asks_nothing(
    tmp_path: Path, terminal: Terminal, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / EXTENDED_MIX).write_text("mine")
    (tmp_path / MUSIC_VIDEO).write_text("mine")
    terminal.will_answer("unused")

    exit_code = nextrack(
        URL,
        "-o",
        str(tmp_path),
        "--dry-run",
        youtube_music=FakeYouTubeMusic(finds_extended_mix=True),
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert f"[2/4] FISHER, Gotye, Chris Lake - Somebody (already exists: {MUSIC_VIDEO})\n" in output
    assert f"No Scrubs (Extended Mix) (already exists: {EXTENDED_MIX})\n" in output
    assert "1 extended mix, 0 duplicates and 2 existing files found, nothing downloaded" in output
    assert set(files_in(tmp_path).values()) == {"mine"}
    assert terminal.unused_answers == ["unused"]


@pytest.fixture
def colors(monkeypatch: pytest.MonkeyPatch) -> None:
    """Makes nextrack believe that the terminal, if there is one, shows colors and links."""
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setattr(WINDOWS_VT_MODE, "value", True)


def shown_with_an_extended_mix(directory: Path, capsys: pytest.CaptureFixture[str]) -> list[str]:
    """What a dry run says about a track with an extended mix, a duplicate and any other track."""
    nextrack(
        URL,
        "-o",
        str(directory),
        "--dry-run",
        youtube_music=music_with(
            playlist_entry("track", "No Scrubs", "Kevin McKay", "Giovi"),
            playlist_entry("again", "No Scrubs", "Kevin McKay", "Giovi"),
            playlist_entry("bar", "Bar", "A"),
            finds_extended_mix=True,
        ),
    )
    lines = capsys.readouterr().out.replace("\r", "\n").splitlines()
    return [line for line in lines if line.startswith("[")]


CHANGED = "Kevin McKay, Giovi - No Scrubs -> Kevin McKay, Giovi - No Scrubs (Extended Mix)"


def link(text: str, url: str) -> str:
    return f"\033]8;;{url}\033\\{text}\033]8;;\033\\"


def without_links(text: str) -> str:
    return re.sub(r"\033\]8;;.*?\033\\", "", text)


def test_tracks_with_a_different_preferred_version_are_highlighted(
    tmp_path: Path, terminal: Terminal, colors: None, capsys: pytest.CaptureFixture[str]
) -> None:
    terminal.will_answer()

    assert list(map(without_links, shown_with_an_extended_mix(tmp_path, capsys))) == [
        f"[1/3] \033[32m{CHANGED}\033[0m",
        f"[2/3] Duplicate of [1/3]: \033[32m{CHANGED}\033[0m",
        "[3/3] A - Bar",
    ]


@pytest.mark.parametrize("variable", [("NO_COLOR", "1"), ("TERM", "dumb")])
def test_nothing_is_highlighted_if_colors_are_not_wanted(
    variable: tuple[str, str],
    tmp_path: Path,
    terminal: Terminal,
    colors: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(*variable)
    terminal.will_answer()

    shown = shown_with_an_extended_mix(tmp_path, capsys)[0]
    assert without_links(shown) == f"[1/3] {CHANGED}"


def test_nothing_is_highlighted_without_a_terminal(
    tmp_path: Path, colors: None, capsys: pytest.CaptureFixture[str]
) -> None:
    assert shown_with_an_extended_mix(tmp_path, capsys)[0] == f"[1/3] {CHANGED}"


def test_tracks_and_their_extended_mixes_are_links(
    tmp_path: Path,
    terminal: Terminal,
    colors: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    terminal.will_answer()
    youtube_music = FakeYouTubeMusic(finds_extended_mix=True)
    extended_id = youtube_music.found[0]["videoId"]

    track, _, other = shown_with_an_extended_mix(tmp_path, capsys)

    original = link("Kevin McKay, Giovi - No Scrubs", "https://music.youtube.com/watch?v=track")
    extended = link(
        "Kevin McKay, Giovi - No Scrubs (Extended Mix)",
        f"https://music.youtube.com/watch?v={extended_id}",
    )
    assert track == f"[1/3] {original} -> {extended}"
    assert other == f"[3/3] {link('A - Bar', 'https://music.youtube.com/watch?v=bar')}"


def test_greyed_out_track_is_a_link_to_youtube_if_there_is_a_video(
    tmp_path: Path, terminal: Terminal, colors: None, capsys: pytest.CaptureFixture[str]
) -> None:
    terminal.will_answer()

    nextrack(
        URL,
        "-o",
        str(tmp_path),
        "--dry-run",
        youtube_music=music_with(
            playlist_entry(None, "No Scrubs", "Kevin McKay"),
            playlist_entry(None, "Foo", "A"),
        ),
        youtube=FakeYouTube(unplayable="greyed-out"),
    )

    output = capsys.readouterr().out
    greyed_out = link("Kevin McKay - No Scrubs", "https://www.youtube.com/watch?v=greyed-out")
    assert f"[1/2] Not available: {greyed_out} (" in output
    assert "[2/2] Not available: A - Foo (" in output


MUSIC = "https://music.youtube.com/watch?v="


def test_failed_tracks_are_links_right_away_and_at_the_end(
    tmp_path: Path,
    terminal: Terminal,
    colors: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    terminal.will_answer()
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    youtube_music = BrokenSearch("Search")
    youtube_music.playlist["tracks"] = [
        playlist_entry("search", "Search", "A"),
        playlist_entry("download", "Download", "A"),
        playlist_entry("convert", "Convert", "A"),
        playlist_entry("save", "Save", "A"),
        playlist_entry("name", "Save", "B"),
    ]
    youtube = FakeYouTube(broken="download")
    youtube.errors["convert"] = ConversionFailed("broken")
    (tmp_path / "Save.m4a").mkdir()

    nextrack(
        URL,
        "-o",
        str(tmp_path),
        *BY_TITLE,
        "--on-conflict",
        "replace",
        youtube_music=youtube_music,
        youtube=youtube,
    )

    errors = capsys.readouterr().err
    save = link("A - Save", f"{MUSIC}save")
    for message in (
        f"[1/5] Could not search for an extended mix of {link('A - Search', f'{MUSIC}search')}: ",
        f"[2/5] Download failed: {link('A - Download', f'{MUSIC}download')} (",
        f"[3/5] Conversion failed: {link('A - Convert', f'{MUSIC}convert')} (",
        f"[4/5] Could not save the file: {save} (",
        f"[5/5] Same file name as [4/5]: {link('B - Save', f'{MUSIC}name')} and {save} would",
    ):
        assert errors.count(message) == 2, message


def test_track_in_a_warning_is_a_link(
    tmp_path: Path,
    terminal: Terminal,
    colors: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    terminal.will_answer()
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    youtube_music = FakeYouTubeMusic()
    youtube_music.album["id"] = "another"

    nextrack(URL, "-o", str(tmp_path), "--no-extended-search", youtube_music=youtube_music)

    track = link("David Novacek, George Cooper - Sientela (Radio Edit)", f"{MUSIC}0RlxUPQgAIM")
    assert f"Warning: No year for {track}: " in capsys.readouterr().err


def test_errors_contain_no_links_if_only_they_go_to_a_file(
    tmp_path: Path, terminal: Terminal, colors: None, capsys: pytest.CaptureFixture[str]
) -> None:
    terminal.will_answer()

    nextrack(URL, "-o", str(tmp_path), youtube=FakeYouTube(broken="cS-kmwDhBAQ"))

    output, errors = capsys.readouterr()
    assert "\033]8;;" in output
    assert "[2/4] Download failed: FISHER, Gotye, Chris Lake - Somebody (" in errors
    assert "\033" not in errors


def test_file_names_are_links_to_the_tracks_they_stand_for(
    tmp_path: Path, terminal: Terminal, colors: None, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "Foo.m4a").write_text("mine")
    (tmp_path / "Bar.m4a").write_text("mine")
    terminal.will_answer("s", "r")

    nextrack(
        URL,
        "-o",
        str(tmp_path),
        *BY_TITLE,
        youtube_music=music_with(playlist_entry("foo", "Foo", "A"), playlist_entry("bar", "Bar", "A")),
    )

    output = capsys.readouterr().out
    foo, bar = link("Foo.m4a", f"{MUSIC}foo"), link("Bar.m4a", f"{MUSIC}bar")
    assert f"[1/2] Already exists: {foo} [S/r/sa/ra] " in output
    assert f"[2/2] Already exists: {bar} [S/r/sa/ra] " in output
    assert f"[1/2] Already exists, skipped: {foo}\n" in output
    assert f"[2/2] Downloading: {bar}\n" in output


def test_nothing_is_a_link_if_the_terminal_shows_only_text(
    tmp_path: Path,
    terminal: Terminal,
    colors: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("TERM", "dumb")
    terminal.will_answer()

    assert shown_with_an_extended_mix(tmp_path, capsys)[0] == f"[1/3] {CHANGED}"


@pytest.mark.parametrize("choice", ["ask", "skip", "replace"])
def test_download_starts_with_the_output_of_the_dry_run(
    choice: str, tmp_path: Path, terminal: Terminal, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "Bar.m4a").write_text("mine")
    options = (URL, "-o", str(tmp_path), *BY_TITLE, "--on-conflict", choice)
    terminal.will_answer("s")

    def run(*more_options: str) -> tuple[str, str]:
        nextrack(
            *options,
            *more_options,
            youtube_music=music_with(
                playlist_entry("track", "No Scrubs", "Kevin McKay", "Giovi"),
                playlist_entry("bar", "Bar", "A"),
                playlist_entry("again", "Bar", "A"),
                playlist_entry("same-name", "Bar", "B"),
                playlist_entry(None, "Foo", "A"),
                finds_extended_mix=True,
            ),
        )
        output, errors = capsys.readouterr()
        return output, errors.split("\n1 track failed:")[0]

    dry_output, dry_errors = run("--dry-run")
    output, errors = run()

    shown, rest = dry_output.split("Dry run: ")
    assert "[1/5] Kevin McKay, Giovi - No Scrubs -> " in shown
    assert "[2/5] A - Bar (already exists: Bar.m4a)\n" in shown
    assert "[3/5] Duplicate of [2/5]: A - Bar\n" in shown
    assert "[5/5] Not available: A - Foo" in shown
    found = rest.removesuffix(", nothing downloaded\n")
    assert output.startswith(f"{shown}{found}\n")
    assert "Downloading:" in output.removeprefix(f"{shown}{found}\n")
    assert "[4/5] Same file name as [2/5]" in dry_errors
    assert errors.startswith(dry_errors)


def test_dry_run_knows_the_extension_of_the_best_format(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    opus = SONG.replace(".m4a", ".opus")
    for name in (SONG, opus):
        (tmp_path / name).write_text("mine")

    nextrack(URL, "-o", str(tmp_path), "--dry-run", "--format", "best")

    output = capsys.readouterr().out
    assert f"(already exists: {opus})" in output
    assert "1 existing file found" in output


def test_dry_run_shows_tracks_with_the_same_file_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = music_with(
        playlist_entry("first", "Foo", "A"), playlist_entry("second", "Foo", "B")
    )

    exit_code = nextrack(
        URL, "-o", str(tmp_path), "--dry-run", *BY_TITLE, youtube_music=youtube_music
    )

    output, errors = capsys.readouterr()
    assert exit_code == 1
    assert "[1/2] A - Foo\n" in output
    assert "[2/2] Same file name as [1/2]: B - Foo and A - Foo" in failure_summary(errors)
    assert files_in(tmp_path) == {}


@pytest.mark.parametrize("choice", ["ask", "skip"])
def test_second_run_does_not_take_the_file_of_another_track_for_that_of_an_unavailable_one(
    choice: str, tmp_path: Path, terminal: Terminal, capsys: pytest.CaptureFixture[str]
) -> None:
    def run() -> int:
        terminal.will_answer("s")
        return nextrack(
            URL,
            "-o",
            str(tmp_path),
            *BY_TITLE,
            "--on-conflict",
            choice,
            youtube_music=music_with(
                playlist_entry(None, "No Scrubs", "Kevin McKay"),
                playlist_entry("scrubs", "No Scrubs", "TLC"),
            ),
            youtube=FakeYouTube(unplayable="greyed-out"),
        )

    run()
    exit_code = run()

    assert exit_code == 0
    assert files_in(tmp_path) == {"No Scrubs.m4a": "audio of scrubs"}
    assert "Same file name" not in capsys.readouterr().err


def test_user_may_replace_the_file_of_an_unavailable_track_by_a_later_one(
    tmp_path: Path, terminal: Terminal
) -> None:
    (tmp_path / "Kevin McKay - No Scrubs.m4a").write_text("mine")
    youtube_music = music_with(
        playlist_entry(None, "No Scrubs", "Kevin McKay"),
        playlist_entry("scrubs", "No Scrubs", "Kevin McKay"),
    )
    terminal.will_answer("r")

    nextrack(
        URL,
        "-o",
        str(tmp_path),
        youtube_music=youtube_music,
        youtube=FakeYouTube(unplayable="greyed-out"),
    )

    assert files_in(tmp_path) == {"Kevin McKay - No Scrubs.m4a": "audio of scrubs"}


def test_later_track_steps_in_for_an_unavailable_one_with_a_shared_file_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def on_album(album: str, entry: dict[str, Any]) -> dict[str, Any]:
        return {**entry, "album": {"name": album, "id": None}}

    youtube_music = music_with(
        on_album("X", playlist_entry("other", "No Scrubs", "TLC")),
        on_album("X", playlist_entry(None, "No Scrubs", "Kevin McKay")),
        on_album("Y", playlist_entry("scrubs", "No Scrubs", "Kevin McKay")),
    )

    nextrack(
        URL,
        "-o",
        str(tmp_path),
        "--filename-template",
        "%(album)s - %(title)s",
        youtube_music=youtube_music,
        youtube=FakeYouTube(unplayable="greyed-out"),
    )

    output, errors = capsys.readouterr()
    assert files_in(tmp_path) == {
        "X - No Scrubs.m4a": "audio of other",
        "Y - No Scrubs.m4a": "audio of scrubs",
    }
    assert "[2/3] Not available: Kevin McKay - No Scrubs" in output
    assert errors == ""


def test_failed_track_keeps_its_file_name_with_the_best_format_too(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = music_with(
        playlist_entry("first", "Foo", "A"), playlist_entry("second", "Foo", "B")
    )

    nextrack(
        URL,
        "-o",
        str(tmp_path),
        *BY_TITLE,
        "--format",
        "best",
        youtube_music=youtube_music,
        youtube=FakeYouTube(broken="first"),
    )

    assert files_in(tmp_path) == {}
    assert "[2/2] Same file name as [1/2]: B - Foo and A - Foo" in capsys.readouterr().err


def test_existing_file_of_a_greyed_out_track_is_skipped_even_if_youtube_does_not_answer(
    tmp_path: Path,
) -> None:
    (tmp_path / GREYED_OUT).write_text("mine")

    exit_code = nextrack(URL, "-o", str(tmp_path), youtube=FakeYouTube(broken="greyed-out"))

    assert exit_code == 0
    assert files_in(tmp_path)[GREYED_OUT] == "mine"


def test_year_in_the_file_name_is_there_for_the_tags_as_well(tmp_path: Path) -> None:
    youtube = FakeYouTube()

    nextrack(
        URL, "-o", str(tmp_path), "--filename-template", "%(release_year)s %(id)s", youtube=youtube
    )

    assert youtube.fetched[0][0].year == 2024


def test_album_that_cannot_be_read_is_mentioned_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = FakeYouTubeMusic()
    youtube_music.album["id"] = "another"

    nextrack(
        URL,
        "-o",
        str(tmp_path),
        "--no-extended-search",
        "--format",
        "best",
        "--filename-template",
        "%(release_year)s %(id)s",
        youtube_music=youtube_music,
        youtube=FakeYouTube(broken="0RlxUPQgAIM"),
    )

    assert capsys.readouterr().err.count("No year for David Novacek") == 1


def test_download_after_a_dry_run_does_not_search_again(tmp_path: Path) -> None:
    nextrack(URL, "--dry-run", youtube_music=FakeYouTubeMusic(finds_extended_mix=True))

    exit_code = nextrack(URL, "-o", str(tmp_path), youtube_music=BrokenSearch())

    # The others are remembered as well, although they have no extended mix.
    assert exit_code == 0
    assert set(files_in(tmp_path)) == {SONG, MUSIC_VIDEO, USER_UPLOAD, EXTENDED_MIX}


DAY = 24 * 60 * 60


@pytest.mark.parametrize(
    ("days", "expected"),
    [
        (6.9, {SONG, MUSIC_VIDEO, USER_UPLOAD, EXTENDED_MIX}),
        (7.1, {SONG, MUSIC_VIDEO, USER_UPLOAD, GREYED_OUT}),
        # The clock was wrong during the first run.
        (-1, {SONG, MUSIC_VIDEO, USER_UPLOAD, GREYED_OUT}),
    ],
)
def test_search_results_are_remembered_for_7_days(
    days: float, expected: set[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nextrack(URL, "--dry-run", youtube_music=FakeYouTubeMusic(finds_extended_mix=True))

    later = time.time() + days * DAY
    monkeypatch.setattr(time, "time", lambda: later)
    nextrack(URL, "-o", str(tmp_path), youtube_music=FakeYouTubeMusic())

    assert set(files_in(tmp_path)) == expected


def test_search_results_do_not_last_longer_by_being_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = time.time()
    for days in (0, 5, 10):
        monkeypatch.setattr(time, "time", lambda days=days: now + days * DAY)
        finds_extended_mix = days == 0
        exit_code = nextrack(
            URL,
            "-o",
            str(tmp_path / str(days)),
            youtube_music=FakeYouTubeMusic(finds_extended_mix=finds_extended_mix),
        )
        assert exit_code == 0

    assert (tmp_path / "5" / EXTENDED_MIX).exists()
    assert (tmp_path / "10" / GREYED_OUT).exists()


def test_refresh_searches_again_and_remembers_the_new_results(tmp_path: Path) -> None:
    nextrack(URL, "--dry-run", youtube_music=FakeYouTubeMusic())

    nextrack(URL, "--dry-run", "--refresh", youtube_music=FakeYouTubeMusic(finds_extended_mix=True))
    nextrack(URL, "-o", str(tmp_path), youtube_music=BrokenSearch())

    assert set(files_in(tmp_path)) == {SONG, MUSIC_VIDEO, USER_UPLOAD, EXTENDED_MIX}


def test_failed_search_is_not_remembered(tmp_path: Path) -> None:
    nextrack(URL, "--dry-run", youtube_music=BrokenSearch())

    exit_code = nextrack(
        URL, "-o", str(tmp_path), youtube_music=FakeYouTubeMusic(finds_extended_mix=True)
    )

    assert exit_code == 0
    assert set(files_in(tmp_path)) == {SONG, MUSIC_VIDEO, USER_UPLOAD, EXTENDED_MIX}


def test_answer_that_cannot_be_read_is_not_remembered(tmp_path: Path) -> None:
    changed = FakeYouTubeMusic()
    changed.found = [{"title": "YouTube Music changed something"}]
    changed.album = {"id": changed.album["id"]}
    assert nextrack(URL, "--dry-run", youtube_music=changed) == 1

    assert nextrack(URL, "-o", str(tmp_path)) == 0


def test_album_is_not_searched_again_either(tmp_path: Path) -> None:
    nextrack(URL, "--dry-run")
    without_album = BrokenSearch()
    without_album.album["id"] = "gone"

    assert nextrack(URL, "-o", str(tmp_path), youtube_music=without_album) == 0


def test_playlist_is_always_read_fresh(tmp_path: Path) -> None:
    nextrack(URL, "--dry-run", youtube_music=music_with(playlist_entry("first", "Foo", "A")))

    nextrack(
        URL, "-o", str(tmp_path), youtube_music=music_with(playlist_entry("second", "Bar", "A"))
    )

    assert set(files_in(tmp_path)) == {"A - Bar.m4a"}


def test_remembered_results_are_neither_used_nor_changed_without_a_search(
    tmp_path: Path, cache_directory: Path
) -> None:
    def remembered() -> dict[str, bytes]:
        return {file.name: file.read_bytes() for file in cache_directory.rglob("*") if file.is_file()}

    nextrack(URL, "--dry-run", youtube_music=FakeYouTubeMusic(finds_extended_mix=True))
    before = remembered()
    assert before

    nextrack(URL, "-o", str(tmp_path), "--no-extended-search", "--refresh")

    assert set(files_in(tmp_path)) == {SONG, MUSIC_VIDEO, USER_UPLOAD, GREYED_OUT}
    assert remembered() == before


def test_run_goes_on_if_search_results_cannot_be_remembered(
    tmp_path: Path, cache_directory: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nextrack(URL, "--dry-run")
    [file] = [file for file in cache_directory.rglob("*") if file.is_file()]
    file.write_text("This is no longer what nextrack wrote. " * 100)
    capsys.readouterr()

    exit_code = nextrack(URL, "-o", str(tmp_path))

    assert exit_code == 0
    assert len(files_in(tmp_path)) == 4
    errors = capsys.readouterr().err
    assert errors.count("Warning: Search results are not remembered") == 1
    assert str(file) in errors


def test_run_goes_on_without_a_cache_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    not_a_directory = tmp_path / "file"
    not_a_directory.touch()
    monkeypatch.setenv("XDG_CACHE_HOME", str(not_a_directory))
    monkeypatch.setenv("LOCALAPPDATA", str(not_a_directory))

    assert nextrack(URL, "-o", str(tmp_path / "music")) == 0
    assert capsys.readouterr().err.count("Warning: Search results are not remembered") == 1


def test_title_with_half_a_character_can_be_remembered(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Half of an emoji, as left behind by a program that cut the title off.
    youtube_music = music_with(playlist_entry("cut", "Foo \ud83d", "A"))

    assert nextrack(URL, "--dry-run", *BY_ID, youtube_music=youtube_music) == 0
    assert capsys.readouterr().err == ""
