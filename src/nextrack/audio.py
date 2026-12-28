"""Saving the audio of a video as a file."""

import dataclasses
import errno
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from nextrack.playlist import Track

EXTENSIONS = {
    "aac": "m4a",
    "alac": "m4a",
    "flac": "flac",
    "m4a": "m4a",
    "mp3": "mp3",
    "opus": "opus",
    "vorbis": "ogg",
    "wav": "wav",
}
"""The formats audio can be saved in, and the file extension of each."""


@dataclass(frozen=True)
class AudioSettings:
    format: str = "m4a"
    """One of EXTENSIONS."""
    quality: str = "0"
    """0 (best) to 10, or a bitrate such as 320K. Only matters if the audio is re-encoded."""
    embed_metadata: bool = True
    embed_thumbnail: bool = True


@dataclass(frozen=True)
class Audio:
    file: Path
    copied: bool = False
    """Taken over unchanged rather than re-encoded, so that the quality setting had no effect."""


class DownloadFailed(Exception):
    """The audio could not be downloaded. The message says why."""


class VideoUnplayable(DownloadFailed):
    """YouTube answered, but does not play the video."""


class ConversionFailed(Exception):
    """The downloaded audio could not be turned into the file. The message says why."""


class AudioSource(Protocol):
    def best_format(self, video_id: str) -> str:
        """The format in which the best audio of the video can be saved without re-encoding.

        Raises DownloadFailed, or more precisely VideoUnplayable where that is the reason.
        """

    def fetch(self, track: Track, settings: AudioSettings, directory: Path) -> Audio:
        """Put the finished audio of the Track's video into the directory.

        Raises DownloadFailed (as best_format() does) or ConversionFailed.
        """


def save_audio(
    source: AudioSource,
    track: Track,
    settings: AudioSettings,
    target: Path,
    *,
    replace: bool = False,
) -> Audio:
    """Download into the target file, without touching any other file.

    If the target exists already, it is replaced once the download is complete, or if that is not
    wanted, FileExistsError is raised.

    yt-dlp overwrites and deletes intermediate files next to its output, so it works in a
    directory of its own. That lies as close to the target as possible, so that the final step
    is a plain rename, and missing directories are only created for a file to put there.
    """
    existing = next(parent for parent in target.absolute().parents if parent.is_dir())
    with tempfile.TemporaryDirectory(prefix=".nextrack-", dir=existing) as directory:
        audio = source.fetch(track, settings, Path(directory))
        target.parent.mkdir(parents=True, exist_ok=True)
        if not replace and target.exists():
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(target))
        audio.file.replace(target)
    return dataclasses.replace(audio, file=target)
