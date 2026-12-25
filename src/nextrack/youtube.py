"""YouTube, accessed through yt-dlp."""

import sys
from pathlib import Path
from typing import Any

from deno import find_deno_bin
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from nextrack.audio import DownloadFailed
from nextrack.filenames import EXTENSION
from nextrack.playlist import PlaylistUnreadable, Video


class YouTube:
    """An AudioSource and VideoListing that uses yt-dlp."""

    def list_videos(self, playlist_id: str) -> list[Video]:
        options = {"extract_flat": True, "logger": _Silence(), "color": "never"}
        try:
            with YoutubeDL(options) as ytdl:
                info = ytdl.extract_info(
                    f"https://www.youtube.com/playlist?list={playlist_id}", download=False
                )
                entries = list(info["entries"])
        except DownloadError as error:
            raise PlaylistUnreadable(f"Could not read the Playlist: {_reason(error)}") from error
        return [Video(entry["id"], entry["title"], entry.get("channel")) for entry in entries]

    def fetch(self, video_id: str, directory: Path) -> Path:
        """Shows the progress if someone is watching."""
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
            "logger": _WarningsOnly(),
            "progress_hooks": [_show_progress] if sys.stdout.isatty() else [],
            "color": "never",
        }
        try:
            with YoutubeDL(options) as ytdl:
                info = ytdl.extract_info(f"https://www.youtube.com/watch?v={video_id}")
        except DownloadError as error:
            raise DownloadFailed(_reason(error)) from error
        return Path(info["requested_downloads"][0]["filepath"])


def _reason(error: DownloadError) -> str:
    return str(error).removeprefix("ERROR: ")


class _Silence:
    """Keeps yt-dlp from printing. Errors arrive as exceptions anyway."""

    def debug(self, message: str) -> None:
        pass

    def warning(self, message: str) -> None:
        pass

    def error(self, message: str) -> None:
        pass


class _WarningsOnly(_Silence):
    def warning(self, message: str) -> None:
        print(f"Warning: {message}", file=sys.stderr)


def _show_progress(progress: dict[str, Any]) -> None:
    total = progress.get("total_bytes") or progress.get("total_bytes_estimate")
    if progress["status"] == "finished":
        print("\r      \r", end="", flush=True)
    elif progress["status"] == "downloading" and total:
        print(f"\r{progress['downloaded_bytes'] / total:6.0%}", end="", flush=True)
