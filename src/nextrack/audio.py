"""Saving the audio of a video as a file."""

import tempfile
from pathlib import Path
from typing import Protocol


class DownloadFailed(Exception):
    """The audio could not be downloaded. The message says why."""


class AudioSource(Protocol):
    def fetch(self, video_id: str, directory: Path) -> Path:
        """Put the audio of the video into the directory and return the file.

        Raises DownloadFailed.
        """


def save_audio(source: AudioSource, video_id: str, target: Path) -> None:
    """Download into the target file, without touching any file that is already there.

    yt-dlp overwrites and deletes intermediate files next to its output, so it works in a
    directory of its own. That lies beside the target, so the final step is a plain rename.
    """
    with tempfile.TemporaryDirectory(prefix=".nextrack-", dir=target.parent) as directory:
        audio = source.fetch(video_id, Path(directory))
        if target.exists():
            raise FileExistsError(target)
        audio.rename(target)
