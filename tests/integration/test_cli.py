"""The nextrack command in a real directory, with YouTube Music and YouTube replaced by fakes."""

import io
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest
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
    """Answers like ytmusicapi, with recordings of a real public Playlist and the album of its song.

    The search finds nothing, or if asked to, what the real one finds for the greyed-out Track:
    its Extended Mix and other songs.
    """

    def __init__(self, *, finds_extended_mix: bool = False) -> None:
        data = Path(__file__).parent / "data"
        self.playlist = json.loads((data / "playlist.json").read_text("utf-8"))
        self.album = json.loads((data / "album.json").read_text("utf-8"))
        self.found = json.loads((data / "search.json").read_text("utf-8")) if finds_extended_mix else []

    def get_playlist(self, playlistId: str, limit: int | None = 100) -> dict[str, Any]:
        if playlistId != self.playlist["id"]:
            # What ytmusicapi raises for a Playlist that is private or does not exist.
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
        self.errors: dict[str | None, DownloadFailed] = {}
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


def nextrack(
    *args: str,
    youtube: FakeYouTube | None = None,
    youtube_music: FakeYouTubeMusic | None = None,
) -> int:
    return main(
        args,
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
    """What nextrack says at the end of a run in which a single Track failed."""
    return errors.split("1 Track failed:\n")[1]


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
    assert "3 downloaded, 0 already there, 0 not available, 0 Duplicates, 1 failed" in output
    summary = failure_summary(errors)
    assert (
        "[2/4] Could not search for an Extended Mix of FISHER, Gotye, Chris Lake - Somebody: "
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
        "Dry run: 1 Extended Mix and 0 Duplicates found, nothing downloaded",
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
    assert "[2/4] Could not search for an Extended Mix of FISHER" in summary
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
    """An entry of a Playlist as ytmusicapi returns it, greyed out if it has no video ID."""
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
"""Keeps Duplicates from being skipped just because their file is there already."""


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
    assert "[3/4] Duplicate of [1/4], skipped: A - Foo\n" in output
    assert "[4/4] Duplicate of [1/4], skipped: A - Foo\n" in output
    assert "Done: 2 downloaded, 0 already there, 0 not available, 2 Duplicates" in output


def test_track_and_its_extended_mix_are_duplicates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    youtube_music = music_with(
        playlist_entry("track", "No Scrubs", "Kevin McKay", "Giovi"),
        # The same entry as the search finds, although the Playlist credits it differently.
        playlist_entry("oA4WPyknEwA", "No Scrubs - Extended", "Kevin McKay"),
        finds_extended_mix=True,
    )

    nextrack(URL, "-o", str(tmp_path), *BY_ID, youtube_music=youtube_music)

    assert files_in(tmp_path) == {"oA4WPyknEwA.m4a": "audio of oA4WPyknEwA"}
    assert "[2/2] Duplicate of [1/2], skipped: Kevin McKay - No Scrubs - Extended\n" in capsys.readouterr().out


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
    assert "[3/3] Duplicate of [1/3], skipped: A, B - Foo\n" in capsys.readouterr().out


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
        # YouTube lists a video for the second Track, but does not play it.
        youtube=FakeYouTube(unplayable="greyed-out"),
    )

    assert files_in(tmp_path) == {"foo.m4a": "audio of foo", "scrubs.m4a": "audio of scrubs"}
    output = capsys.readouterr().out
    assert "[1/5] Not available: A - Foo" in output
    assert "[2/5] Not available: Kevin McKay - No Scrubs" in output
    assert "[5/5] Duplicate of [3/5], skipped: A - Foo\n" in output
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
    assert "[2/2] Duplicate of [1/2], skipped: A - Foo\n" in output
    assert "1 Track failed:" in errors


def test_track_whose_file_already_exists_may_have_duplicates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "first.m4a").write_text("mine")
    youtube_music = music_with(
        playlist_entry("first", "Foo", "A"), playlist_entry("second", "Foo", "A")
    )

    nextrack(URL, "-o", str(tmp_path), *BY_ID, youtube_music=youtube_music)

    assert files_in(tmp_path) == {"first.m4a": "mine"}
    assert "[2/2] Duplicate of [1/2], skipped: A - Foo\n" in capsys.readouterr().out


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
        "Dry run: 2 Extended Mixes and 2 Duplicates found, nothing downloaded",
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
    assert f"[2/4] Already exists, skipped: {MUSIC_VIDEO}" in capsys.readouterr().out


def test_failed_download_is_reported_at_the_end_and_the_others_go_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = nextrack(URL, "-o", str(tmp_path), youtube=FakeYouTube(broken="cS-kmwDhBAQ"))

    output, errors = capsys.readouterr()
    assert exit_code == 1
    assert set(files_in(tmp_path)) == {SONG, USER_UPLOAD, GREYED_OUT}
    assert "3 downloaded, 0 already there, 0 not available, 0 Duplicates, 1 failed" in output
    summary = failure_summary(errors)
    assert (
        "[2/4] Download failed: FISHER, Gotye, Chris Lake - Somebody (HTTP Error 403: Forbidden)"
        in summary
    )


def test_run_goes_on_if_a_file_cannot_be_saved(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A file is in the place of the directory for this Track.
    (tmp_path / "FISHER").write_text("mine")

    exit_code = nextrack(
        URL, "-o", str(tmp_path), "--filename-template", "%(artists.0)s/%(id)s.%(ext)s"
    )

    output, errors = capsys.readouterr()
    assert exit_code == 1
    assert files_in(tmp_path)["FISHER"] == "mine"
    assert "Kevin McKay/greyed-out.m4a" in files_in(tmp_path)
    assert "3 downloaded, 0 already there, 0 not available, 0 Duplicates, 1 failed" in output
    summary = failure_summary(errors)
    assert "[2/4] Could not save the file: FISHER, Gotye, Chris Lake - Somebody (" in summary


QUOTE = '"' if os.name == "nt" else "'"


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
        f"--filename-template {QUOTE}%(title)s{QUOTE} --format=mp3"
    )


def test_command_to_run_again_is_the_one_the_user_ran(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["/somewhere/nextrack", URL, "--format", "opus"])

    main(youtube_music=BrokenSearch(), youtube=FakeYouTube())

    assert f"nextrack {QUOTE}{URL}{QUOTE} --format opus\n" in capsys.readouterr().err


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
        "--dry-run",
    ):
        assert option in help_text
