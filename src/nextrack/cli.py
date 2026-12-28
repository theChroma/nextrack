"""The nextrack command."""

import argparse
import io
import os
import re
import shlex
import shutil
import sys
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import Protocol

from ytmusicapi import YTMusic

from nextrack.audio import (
    EXTENSIONS,
    AudioSettings,
    AudioSource,
    ConversionFailed,
    DownloadFailed,
    VideoUnplayable,
    save_audio,
)
from nextrack.filenames import InvalidTemplate, check_template, contains_year, file_name
from nextrack.playlist import (
    AlbumSource,
    AlbumUnreadable,
    InvalidPlaylistUrl,
    Playlist,
    PlaylistSource,
    PlaylistUnreadable,
    Track,
    VideoListing,
    playlist_id_from_url,
    read_playlist,
    with_year,
)
from nextrack.versions import EarlierVersions, SearchFailed, SongSource, preferred_version
from nextrack.youtube import YouTube


class YouTubeMusicSource(PlaylistSource, SongSource, Protocol):
    pass


class YouTubeSource(AudioSource, VideoListing, Protocol):
    pass


class _Arguments(argparse.Namespace):
    """What _parser() finds on the command line."""

    playlist_url: str
    output: Path
    format: str
    audio_quality: str | None
    filename_template: str | None
    embed_metadata: bool
    embed_thumbnail: bool
    extended_search: bool
    dry_run: bool


def main(
    argv: Sequence[str] | None = None,
    *,
    youtube_music: YouTubeMusicSource | None = None,
    youtube: YouTubeSource | None = None,
) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")

    if argv is None:
        argv = sys.argv[1:]
    parser = _parser()
    args = parser.parse_args(argv, _Arguments())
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

    youtube_music = _ReadingAlbumsOnce(youtube_music or YTMusic())
    youtube = youtube or YouTube()
    failures = _Failures()
    unavailable = 0
    try:
        playlist = read_playlist(youtube_music, youtube, playlist_id)
        if args.dry_run:
            _show_preferred_versions(playlist, args, youtube_music, failures)
        else:
            args.output.mkdir(parents=True, exist_ok=True)
            unavailable = _download(playlist, args, youtube_music, youtube, failures)
    except PlaylistUnreadable as error:
        return _fail(str(error))
    except OSError as error:
        return _fail(f"Cannot use {args.output}: {_reason(error)}")
    except KeyboardInterrupt:
        return _fail("Stopped. Files downloaded so far are kept.")
    if failures:
        failures.show(argv)
    return 1 if failures or unavailable else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nextrack",
        description="Download the audio of every Track in a YouTube Music Playlist: "
        "of its Extended Mix if there is one, otherwise of the Track itself. "
        "Duplicates are only downloaded once. "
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
    parser.add_argument(
        "--format",
        choices=("best", *EXTENSIONS),
        default="m4a",
        help="audio format; best keeps whatever YouTube has (default: m4a)",
    )
    parser.add_argument(
        "--audio-quality",
        metavar="QUALITY",
        type=_audio_quality,
        help="0 (best) to 10, or a bitrate such as 320K. "
        "Has no effect on lossless formats and on audio that is copied unchanged (default: 0)",
    )
    parser.add_argument(
        "--filename-template",
        metavar="TEMPLATE",
        type=_filename_template,
        help="file name in yt-dlp's template syntax, for example "
        '"%%(artist)s/%%(title)s.%%(ext)s". Knows id, title, artist, artists, album, '
        "release_year and ext (default: Artist 1, Artist 2 - Title)",
    )
    parser.add_argument(
        "--no-embed-metadata",
        dest="embed_metadata",
        action="store_false",
        help="leave out the tags: title, artists, album and year",
    )
    parser.add_argument(
        "--no-embed-thumbnail",
        dest="embed_thumbnail",
        action="store_false",
        help="leave out the cover",
    )
    parser.add_argument(
        "--no-extended-search",
        dest="extended_search",
        action="store_false",
        help="do not search for Extended Mixes; download each Track as it is",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show which version of each Track would be downloaded and which Tracks are "
        "Duplicates, but download nothing",
    )
    return parser


def _audio_quality(text: str) -> str:
    match = re.fullmatch(r"(\d+)([kK]?)", text)
    if not match or (match[2] and int(match[1]) <= 10):
        raise argparse.ArgumentTypeError("must be 0 (best) to 10, or a bitrate such as 320K")
    return text


def _filename_template(text: str) -> str:
    try:
        check_template(text)
    except InvalidTemplate as error:
        raise argparse.ArgumentTypeError(f"not a yt-dlp template: {error}") from None
    return text


class _ReadingAlbumsOnce:
    """YouTube Music, but an album needed for both the search and the year is only read once."""

    def __init__(self, source: YouTubeMusicSource) -> None:
        self.get_playlist = source.get_playlist
        self.search = source.search
        self.get_album = cache(source.get_album)


def _show_preferred_versions(
    playlist: Playlist, args: _Arguments, youtube_music: SongSource, failures: "_Failures"
) -> None:
    total = len(playlist.tracks)
    print(f"{playlist.title}: {total} Tracks")
    extended = duplicates = 0
    earlier = EarlierVersions()
    for number, track in enumerate(playlist.tracks, start=1):
        position = f"[{number}/{total}]"
        try:
            preferred = _version_to_download(args, youtube_music, track)
        except SearchFailed as error:
            failures.add(f"{position} {error}")
            continue
        shown = track.label
        if preferred != track:
            shown += f" -> {preferred.label}"
            extended += 1
        if first := earlier.duplicate_of(preferred):
            print(f"{position} Duplicate of [{first}/{total}]: {shown}", flush=True)
            duplicates += 1
            continue
        print(f"{position} {shown}", flush=True)
        # An Unavailable Track gets no file, so a later one can step in for it.
        if preferred.video_id is not None:
            earlier.add(preferred, number)
    print(
        f"Dry run: {_counted(extended, 'Extended Mix', 'Extended Mixes')} and "
        f"{_counted(duplicates, 'Duplicate', 'Duplicates')} found, nothing downloaded"
    )


def _version_to_download(args: _Arguments, youtube_music: SongSource, track: Track) -> Track:
    return preferred_version(youtube_music, track) if args.extended_search else track


def _download(
    playlist: Playlist,
    args: _Arguments,
    youtube_music: SongSource,
    youtube: AudioSource,
    failures: "_Failures",
) -> int:
    """Returns the number of Unavailable Tracks."""
    mention_quality = args.audio_quality is not None
    year_in_name = contains_year(args.filename_template)
    total = len(playlist.tracks)
    print(f"{playlist.title}: {total} Tracks")
    downloaded = skipped = unavailable = duplicates = 0
    # Without the Unavailable Tracks, because a later Track can step in for them.
    earlier = EarlierVersions()
    for number, track in enumerate(playlist.tracks, start=1):
        position = f"[{number}/{total}]"
        try:
            preferred = _version_to_download(args, youtube_music, track)
        except SearchFailed as error:
            failures.add(f"{position} {error}")
            continue
        if first := earlier.duplicate_of(preferred):
            print(f"{position} Duplicate of [{first}/{total}], skipped: {track.label}")
            duplicates += 1
            continue
        try:
            format = args.format
            if format == "best":
                format = youtube.best_format(_require_video(preferred))
            if year_in_name:
                preferred = _with_year_if_known(youtube_music, preferred)
            name = file_name(preferred, EXTENSIONS[format], args.filename_template)
            target = args.output / name
            if target.exists():
                print(f"{position} Already exists, skipped: {name}")
                earlier.add(preferred, number)
                skipped += 1
                continue
            _require_video(preferred)
            print(f"{position} Downloading: {name}", flush=True)
            if args.embed_metadata and not year_in_name:
                preferred = _with_year_if_known(youtube_music, preferred)
            settings = AudioSettings(
                format, args.audio_quality or "0", args.embed_metadata, args.embed_thumbnail
            )
            audio = save_audio(youtube, preferred, settings, target)
        except ConversionFailed as error:
            failures.add(f"{position} Conversion failed: {preferred.label} ({error})")
            earlier.add(preferred, number)
        except OSError as error:
            failures.add(f"{position} Could not save the file: {preferred.label} ({_reason(error)})")
            earlier.add(preferred, number)
        except DownloadFailed as error:
            if preferred.greyed_out and isinstance(error, VideoUnplayable):
                print(f"{position} Not available: {preferred.label} ({error})")
                unavailable += 1
                continue
            failures.add(f"{position} Download failed: {preferred.label} ({error})")
            failures.update_might_help = True
            earlier.add(preferred, number)
        else:
            earlier.add(preferred, number)
            downloaded += 1
            if mention_quality and audio.copied:
                print(
                    "Note: --audio-quality has no effect on audio that is copied unchanged, "
                    "as for this Track."
                )
                mention_quality = False
    print(
        f"Done: {downloaded} downloaded, {skipped} already there, {unavailable} not available, "
        f"{_counted(duplicates, 'Duplicate', 'Duplicates')}, {len(failures)} failed"
    )
    return unavailable


class _Failures:
    """The Tracks that failed. Each is reported right away, and all of them again at the end."""

    def __init__(self) -> None:
        self._messages: list[str] = []
        self.update_might_help = False

    def __len__(self) -> int:
        return len(self._messages)

    def add(self, message: str) -> None:
        _print_error(message)
        self._messages.append(message)

    def show(self, argv: Sequence[str]) -> None:
        _print_error(f"\n{_counted(len(self), 'Track', 'Tracks')} failed:")
        for message in self._messages:
            _print_error(f"  {message}")
        _print_error(f"To try again, run:\n  {_command(argv)}")
        if self.update_might_help:
            _print_error(
                "YouTube changes often, so an update might help:\n  uv tool upgrade nextrack"
            )


def _command(argv: Sequence[str]) -> str:
    """What to type into a terminal to run nextrack with these arguments."""
    return " ".join(["nextrack", *map(_quoted, argv)])


def _quoted(argument: str) -> str:
    if os.name != "nt":
        return shlex.quote(argument)
    if re.fullmatch(r"[\w.:/\\=+-]+", argument):
        return argument
    # subprocess.list2cmdline() would leave the & of a link unquoted. Backslashes are only
    # special in front of a quote, including the one that is added at the end.
    escaped = re.sub(r'(\\*)"', r'\1\1\\"', argument)
    return '"' + re.sub(r"(\\+)$", r"\1\1", escaped) + '"'


def _counted(number: int, singular: str, plural: str) -> str:
    return f"{number} {singular if number == 1 else plural}"


def _require_video(track: Track) -> str:
    if track.video_id is None:
        raise VideoUnplayable("YouTube does not play it either")
    return track.video_id


def _with_year_if_known(youtube_music: AlbumSource, track: Track) -> Track:
    try:
        return with_year(youtube_music, track)
    except AlbumUnreadable as error:
        print(f"Warning: No year for {track.label}: {error}", file=sys.stderr)
        return track


def _reason(error: OSError) -> str:
    # The text of the exception itself is in the language of the system on Windows.
    return os.strerror(error.errno) if error.errno else str(error)


def _print_error(message: str) -> None:
    # Otherwise the two come in the wrong order if both go to the same file.
    sys.stdout.flush()
    print(message, file=sys.stderr, flush=True)


def _fail(message: str) -> int:
    print(f"nextrack: {message}", file=sys.stderr)
    return 1
