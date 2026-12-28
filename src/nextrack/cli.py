"""The nextrack command."""

import argparse
import io
import re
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
from nextrack.versions import SearchFailed, SongSource, identities, preferred_version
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
    try:
        playlist = read_playlist(youtube_music, youtube, playlist_id)
        if args.dry_run:
            return _show_preferred_versions(playlist, args, youtube_music)
        args.output.mkdir(parents=True, exist_ok=True)
        return _download(playlist, args, youtube_music, youtube)
    except (PlaylistUnreadable, SearchFailed) as error:
        return _fail(str(error))
    except OSError as error:
        return _fail(f"Cannot use {args.output}: {error}")
    except KeyboardInterrupt:
        return _fail("Stopped. Files downloaded so far are kept.")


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
    playlist: Playlist, args: _Arguments, youtube_music: SongSource
) -> int:
    total = len(playlist.tracks)
    print(f"{playlist.title}: {total} Tracks")
    extended = duplicates = 0
    earlier = _EarlierVersions()
    for number, track in enumerate(playlist.tracks, start=1):
        position = f"[{number}/{total}]"
        version = _version_to_download(args, youtube_music, track)
        shown = track.label if version == track else f"{track.label} -> {version.label}"
        if first := earlier.number_of(version):
            print(f"{position} Duplicate of [{first}/{total}]: {shown}", flush=True)
            earlier.add(version, first)
            duplicates += 1
            continue
        print(f"{position} {shown}", flush=True)
        # Without a video there will be no file, so a later Track may still get one.
        if version.video_id is not None:
            earlier.add(version, number)
        if version != track:
            extended += 1
    print(
        f"Dry run: {_counted(extended, 'Extended Mix')} and "
        f"{_counted(duplicates, 'Duplicate')} found, nothing downloaded"
    )
    return 0


class _EarlierVersions:
    """The versions that need no further download, to tell which Track is a Duplicate of which.

    That of an Unavailable Track is not among them, so that a later Track can step in for it.
    """

    def __init__(self) -> None:
        self._numbers: dict[object, int] = {}

    def add(self, version: Track, number: int) -> None:
        for identity in identities(version):
            self._numbers.setdefault(identity, number)

    def number_of(self, version: Track) -> int | None:
        """The number of the first Track with the same version, if there is one."""
        numbers = (self._numbers.get(identity) for identity in identities(version))
        return min((number for number in numbers if number is not None), default=None)


def _version_to_download(args: _Arguments, youtube_music: SongSource, track: Track) -> Track:
    return preferred_version(youtube_music, track) if args.extended_search else track


def _download(
    playlist: Playlist,
    args: _Arguments,
    youtube_music: SongSource,
    youtube: AudioSource,
) -> int:
    mention_quality = args.audio_quality is not None
    year_in_name = contains_year(args.filename_template)
    total = len(playlist.tracks)
    print(f"{playlist.title}: {total} Tracks")
    downloaded = duplicates = skipped = unavailable = 0
    earlier = _EarlierVersions()
    for number, track in enumerate(playlist.tracks, start=1):
        position = f"[{number}/{total}]"
        version = _version_to_download(args, youtube_music, track)
        if first := earlier.number_of(version):
            print(f"{position} Duplicate of [{first}/{total}], skipped: {track.label}")
            earlier.add(version, first)
            duplicates += 1
            continue
        track = version
        try:
            format = args.format
            if format == "best":
                format = youtube.best_format(_require_video(track))
            if year_in_name:
                track = _with_year_if_known(youtube_music, track)
            name = file_name(track, EXTENSIONS[format], args.filename_template)
            target = args.output / name
            if target.exists():
                print(f"{position} Already exists, skipped: {name}")
                earlier.add(version, number)
                skipped += 1
                continue
            _require_video(track)
            print(f"{position} Downloading: {name}", flush=True)
            if args.embed_metadata and not year_in_name:
                track = _with_year_if_known(youtube_music, track)
            settings = AudioSettings(
                format, args.audio_quality or "0", args.embed_metadata, args.embed_thumbnail
            )
            audio = save_audio(youtube, track, settings, target)
        except ConversionFailed as error:
            return _fail(str(error))
        except DownloadFailed as error:
            if not track.greyed_out:
                return _fail(f"Download failed: {error}")
            print(f"{position} Not available: {track.label} ({error})")
            unavailable += 1
        else:
            earlier.add(version, number)
            downloaded += 1
            if mention_quality and audio.copied:
                print(
                    "Note: --audio-quality has no effect on audio that is copied unchanged, "
                    "as for this Track."
                )
                mention_quality = False
    print(
        f"Done: {downloaded} downloaded, {skipped} already there, {unavailable} not available, "
        f"{_counted(duplicates, 'Duplicate')}"
    )
    return 1 if unavailable else 0


def _counted(number: int, noun: str) -> str:
    plural = f"{noun}es" if noun.endswith("x") else f"{noun}s"
    return f"{number} {noun if number == 1 else plural}"


def _require_video(track: Track) -> str:
    if track.video_id is None:
        raise DownloadFailed("YouTube does not play it either")
    return track.video_id


def _with_year_if_known(youtube_music: AlbumSource, track: Track) -> Track:
    try:
        return with_year(youtube_music, track)
    except AlbumUnreadable as error:
        print(f"Warning: No year for {track.label}: {error}", file=sys.stderr)
        return track


def _fail(message: str) -> int:
    print(f"nextrack: {message}", file=sys.stderr)
    return 1
