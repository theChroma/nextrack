from pathlib import Path

import pytest

from nextrack.audio import DownloadFailed, save_audio


class FakeAudioSource:
    """Leaves files behind the way yt-dlp does: named after the video, in the given directory."""

    def fetch(self, video_id: str, directory: Path) -> Path:
        file = directory / f"{video_id}.m4a"
        file.write_text(f"audio of {video_id}")
        return file


class BrokenAudioSource:
    def fetch(self, video_id: str, directory: Path) -> Path:
        (directory / f"{video_id}.m4a.part").write_text("half")
        raise DownloadFailed("HTTP Error 403: Forbidden")


def test_audio_ends_up_in_the_target_file_and_nothing_else_is_left(tmp_path: Path) -> None:
    save_audio(FakeAudioSource(), "abc", tmp_path / "A - B.m4a")

    assert [file.name for file in tmp_path.iterdir()] == ["A - B.m4a"]
    assert (tmp_path / "A - B.m4a").read_text() == "audio of abc"


def test_failed_download_leaves_nothing_behind(tmp_path: Path) -> None:
    with pytest.raises(DownloadFailed):
        save_audio(BrokenAudioSource(), "abc", tmp_path / "A - B.m4a")

    assert list(tmp_path.iterdir()) == []


def test_other_files_in_the_directory_are_not_touched(tmp_path: Path) -> None:
    (tmp_path / "abc.m4a").write_text("mine")
    (tmp_path / "A - B.webm").write_text("mine")

    save_audio(FakeAudioSource(), "abc", tmp_path / "A - B.m4a")

    assert (tmp_path / "abc.m4a").read_text() == "mine"
    assert (tmp_path / "A - B.webm").read_text() == "mine"


def test_file_that_appeared_during_the_download_is_not_overwritten(tmp_path: Path) -> None:
    target = tmp_path / "A - B.m4a"

    class SlowAudioSource(FakeAudioSource):
        def fetch(self, video_id: str, directory: Path) -> Path:
            target.write_text("mine")
            return super().fetch(video_id, directory)

    with pytest.raises(FileExistsError):
        save_audio(SlowAudioSource(), "abc", target)

    assert target.read_text() == "mine"
