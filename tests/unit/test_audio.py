from pathlib import Path

import pytest

from nextrack.audio import Audio, AudioSettings, DownloadFailed, save_audio
from nextrack.playlist import Track

TRACK = Track("abc", "B", ("A",))
SETTINGS = AudioSettings()


class FakeAudioSource:
    """Leaves files behind the way yt-dlp does: named after the video, in the given directory."""

    def best_format(self, video_id: str) -> str:
        return "m4a"

    def fetch(self, track: Track, settings: AudioSettings, directory: Path) -> Audio:
        file = directory / f"{track.video_id}.m4a"
        file.write_text(f"audio of {track.video_id}")
        return Audio(file, copied=True)


class BrokenAudioSource(FakeAudioSource):
    def fetch(self, track: Track, settings: AudioSettings, directory: Path) -> Audio:
        (directory / f"{track.video_id}.m4a.part").write_text("half")
        raise DownloadFailed("HTTP Error 403: Forbidden")


def test_audio_ends_up_in_the_target_file_and_nothing_else_is_left(tmp_path: Path) -> None:
    save_audio(FakeAudioSource(), TRACK, SETTINGS, tmp_path / "A - B.m4a")

    assert [file.name for file in tmp_path.iterdir()] == ["A - B.m4a"]
    assert (tmp_path / "A - B.m4a").read_text() == "audio of abc"


def test_missing_directories_of_the_target_are_created(tmp_path: Path) -> None:
    save_audio(FakeAudioSource(), TRACK, SETTINGS, tmp_path / "A" / "2024" / "B.m4a")

    assert (tmp_path / "A" / "2024" / "B.m4a").read_text() == "audio of abc"


@pytest.mark.parametrize("target", ["A - B.m4a", "A/2024/B.m4a"])
def test_failed_download_leaves_nothing_behind(target: str, tmp_path: Path) -> None:
    with pytest.raises(DownloadFailed):
        save_audio(BrokenAudioSource(), TRACK, SETTINGS, tmp_path / target)

    assert list(tmp_path.iterdir()) == []


def test_other_files_in_the_directory_are_not_touched(tmp_path: Path) -> None:
    (tmp_path / "abc.m4a").write_text("mine")
    (tmp_path / "A - B.webm").write_text("mine")

    save_audio(FakeAudioSource(), TRACK, SETTINGS, tmp_path / "A - B.m4a")

    assert (tmp_path / "abc.m4a").read_text() == "mine"
    assert (tmp_path / "A - B.webm").read_text() == "mine"


def test_file_that_appeared_during_the_download_is_not_overwritten(tmp_path: Path) -> None:
    target = tmp_path / "A - B.m4a"

    class SlowAudioSource(FakeAudioSource):
        def fetch(self, track: Track, settings: AudioSettings, directory: Path) -> Audio:
            target.write_text("mine")
            return super().fetch(track, settings, directory)

    with pytest.raises(FileExistsError):
        save_audio(SlowAudioSource(), TRACK, SETTINGS, target)

    assert target.read_text() == "mine"
