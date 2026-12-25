"""The nextrack command."""

import argparse
import io
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from ytmusicapi import YTMusic

from nextrack.audio import AudioSource, DownloadFailed, YouTube, save_audio
from nextrack.filenames import file_name
from nextrack.playlist import (
    InvalidPlaylistUrl,
    Playlist,
    PlaylistSource,
    PlaylistUnreadable,
    playlist_id_from_url,
    read_playlist,
)


def main(
    argv: Sequence[str] | None = None,
    *,
    youtube_music: PlaylistSource | None = None,
    youtube: AudioSource | None = None,
) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")

    parser = _parser()
    args = parser.parse_args(argv)
    try:
        playlist_id = playlist_id_from_url(args.playlist_url)
    except InvalidPlaylistUrl:
        parser.error(f"not a link to a YouTube Music Playlist: {args.playlist_url}")

    # yt-dlp needs both; they are installed together.
    for program in ("ffmpeg", "ffprobe"):
        if not shutil.which(program):
            return _fail(
                f"{program} was not found. Install ffmpeg (https://ffmpeg.org/download.html) "
                "and make sure it is on your PATH."
            )

    try:
        playlist = read_playlist(youtube_music or YTMusic(), playlist_id)
        args.output.mkdir(parents=True, exist_ok=True)
        return _download(playlist, args.output, youtube or YouTube())
    except PlaylistUnreadable as error:
        return _fail(str(error))
    except OSError as error:
        return _fail(f"Cannot use {args.output}: {error}")
    except KeyboardInterrupt:
        return _fail("Stopped. Files downloaded so far are kept.")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nextrack",
        description="Download the audio of every Track in a YouTube Music Playlist. "
        "The Playlist has to be public or unlisted, and is never changed.",
    )
    parser.add_argument("playlist_url", metavar="playlist-url", help="link to the Playlist")
    parser.add_argument(
        "-o",
        "--output",
        metavar="DIR",
        type=Path,
        default=Path(),
        help="target directory (default: current directory)",
    )
    return parser


def _download(playlist: Playlist, directory: Path, youtube: AudioSource) -> int:
    total = len(playlist.tracks)
    print(f"{playlist.title}: {total} Tracks")
    downloaded = skipped = unavailable = 0
    for number, track in enumerate(playlist.tracks, start=1):
        position = f"[{number}/{total}]"
        name = file_name(track)
        target = directory / name
        if target.exists():
            print(f"{position} Already exists, skipped: {name}")
            skipped += 1
        elif track.video_id is None:
            print(
                f"{position} Not available on YouTube Music: "
                f"{', '.join(track.artists)} - {track.title}"
            )
            unavailable += 1
        else:
            print(f"{position} Downloading: {name}", flush=True)
            try:
                save_audio(youtube, track.video_id, target)
            except DownloadFailed as error:
                return _fail(f"Download failed: {error}")
            downloaded += 1
    print(f"Done: {downloaded} downloaded, {skipped} already there, {unavailable} not available")
    return 1 if unavailable else 0


def _fail(message: str) -> int:
    print(f"nextrack: {message}", file=sys.stderr)
    return 1
