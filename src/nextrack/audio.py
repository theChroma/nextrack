"""Downloading the audio of a video from YouTube."""

import sys
import tempfile
from pathlib import Path
from typing import Any, Protocol

from deno import find_deno_bin
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from nextrack.filenames import EXTENSION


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


class YouTube:
    """Downloads with yt-dlp, showing the progress if someone is watching."""

    def fetch(self, video_id: str, directory: Path) -> Path:
        options = {
            "format": f"bestaudio[ext={EXTENSION}]/bestaudio/best",
            "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": EXTENSION}],
            "paths": {"home": str(directory)},
            "outtmpl": "%(id)s.%(ext)s",
            # Installed along with nextrack, but not on the PATH.
            "js_runtimes": {"deno": {"path": find_deno_bin()}},
            # The defaults of the yt-dlp command. As a library it would not retry at all.
            "retries": 10,
            "fragment_retries": 10,
            "logger": _Logger(),
            "progress_hooks": [_show_progress] if sys.stdout.isatty() else [],
            "color": "never",
        }
        try:
            with YoutubeDL(options) as ytdl:
                info = ytdl.extract_info(f"https://www.youtube.com/watch?v={video_id}")
        except DownloadError as error:
            raise DownloadFailed(str(error).removeprefix("ERROR: ")) from error
        return Path(info["requested_downloads"][0]["filepath"])


class _Logger:
    """Passes on warnings only. Errors arrive as exceptions."""

    def debug(self, message: str) -> None:
        pass

    def warning(self, message: str) -> None:
        print(f"Warning: {message}", file=sys.stderr)

    def error(self, message: str) -> None:
        pass


def _show_progress(progress: dict[str, Any]) -> None:
    total = progress.get("total_bytes") or progress.get("total_bytes_estimate")
    if progress["status"] == "finished":
        print("\r      \r", end="", flush=True)
    elif progress["status"] == "downloading" and total:
        print(f"\r{progress['downloaded_bytes'] / total:6.0%}", end="", flush=True)
