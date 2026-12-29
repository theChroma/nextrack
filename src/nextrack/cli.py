"""The nextrack command."""

import argparse
import errno
import io
import os
import re
import shlex
import shutil
import sys
from collections.abc import Iterable, Mapping, Sequence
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
from nextrack.filenames import InvalidTemplate, check_template, contains_year
from nextrack.memory import RememberedSearches, cache_directory
from nextrack.planning import (
    AlreadyThere,
    Download,
    Duplicate,
    Failed,
    OnConflict,
    Plan,
    PlanSettings,
    Unavailable,
    download_failure,
    plan_downloads,
    save_failure,
    with_year_if_known,
)
from nextrack.playlist import (
    AlbumSource,
    InvalidPlaylistUrl,
    PlaylistSource,
    PlaylistUnreadable,
    VideoListing,
    playlist_id_from_url,
    read_playlist,
)
from nextrack.terminal import highlighted, linked, os_reason, print_error, someone_can_answer
from nextrack.versions import SongSource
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
    on_conflict: OnConflict
    refresh: bool
    yes: bool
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

    if not (args.yes or args.dry_run or someone_can_answer()):
        return _fail(
            "There is no terminal to confirm the downloads in. "
            "Use --yes to download without confirmation."
        )

    on_conflict = args.on_conflict
    if on_conflict == "ask" and not someone_can_answer():
        on_conflict = "skip"
    youtube_music = _ReadingAlbumsOnce(youtube_music or YTMusic())
    youtube = youtube or YouTube()
    memory = RememberedSearches(cache_directory() / "searches.db", refresh=args.refresh)
    failures = _Failures()
    exit_code = 0
    try:
        playlist = read_playlist(youtube_music, youtube, playlist_id)
        print(f"{playlist.title}: {_counted(len(playlist.tracks), 'Track', 'Tracks')}")
        settings = PlanSettings(
            args.output,
            args.format,
            args.filename_template,
            args.extended_search,
            on_conflict,
        )
        if not args.dry_run:
            _check_can_be_directory(args.output)
        plans = _show_plans(
            plan_downloads(playlist, settings, youtube_music, youtube, memory),
            failures,
            dry_run=args.dry_run,
        )
        if not args.dry_run:
            exit_code = _download(plans, args, on_conflict, youtube_music, youtube, failures)
    except PlaylistUnreadable as error:
        return _fail(str(error))
    except OSError as error:
        return _fail(f"Cannot use {args.output}: {os_reason(error)}")
    except KeyboardInterrupt:
        exit_code = _fail("Stopped. Files downloaded so far are kept.")
    finally:
        memory.close()
    if failures:
        failures.show(argv)
        exit_code = 1
    return exit_code


_LEGAL_NOTICE = """\
Copyright (C) 2026 theChroma. Licensed under GPL-3.0-or-later, without any warranty.
You may redistribute it under the terms of that license:
https://github.com/theChroma/nextrack/blob/main/LICENSE"""


class _KeepLinesOfEpilog(argparse.HelpFormatter):
    """Wraps the help as usual, except for the legal notice, whose link has to stay whole."""

    def _fill_text(self, text: str, width: int, indent: str) -> str:
        return text if text == _LEGAL_NOTICE else super()._fill_text(text, width, indent)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nextrack",
        description="Download the audio of every Track in a YouTube Music Playlist: "
        "of its Extended Mix if there is one, otherwise of the Track itself. "
        "Duplicates are only downloaded once. "
        "The Playlist has to be public or unlisted, and is never changed.",
        epilog=_LEGAL_NOTICE,
        formatter_class=_KeepLinesOfEpilog,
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
        "--on-conflict",
        choices=("ask", "skip", "replace"),
        default="ask",
        help="what to do with files that already exist; ask does so before the first download, "
        "and skips them if there is no terminal (default: ask)",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="search for all Extended Mixes again, instead of using the search results of the "
        "last 7 days",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="download without asking for confirmation. What happens to files that already exist "
        "is up to --on-conflict",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="only show what is otherwise shown before the first download: which version of each "
        "Track would be downloaded, which Tracks are Duplicates, which files already exist and "
        "which Tracks would get the same file name. Download nothing and ask nothing",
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


def _check_can_be_directory(path: Path) -> None:
    """Raises OSError if there is a file in the way, before the user waits for the searches.

    Creates nothing, because the user may still decide against the downloads.
    """
    path = path.absolute()
    existing = next((place for place in (path, *path.parents) if place.exists()), None)
    if existing is None:
        # A drive that does not exist, on Windows.
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), str(path))
    if not existing.is_dir():
        raise NotADirectoryError(errno.ENOTDIR, os.strerror(errno.ENOTDIR), str(existing))


def _show_plans(plans: Iterable[Plan], failures: "_Failures", *, dry_run: bool) -> list[Plan]:
    """Shows each plan as soon as it is made, and returns all of them."""
    shown_plans: list[Plan] = []
    extended = duplicates = existing = 0
    for plan in plans:
        shown_plans.append(plan)
        match plan:
            case Failed() | Unavailable():
                _report(plan, failures)
            case Duplicate() | Download() | AlreadyThere():
                shown = linked(plan.track, sys.stdout)
                if plan.preferred.label != plan.track.label:
                    shown = highlighted(f"{shown} -> {linked(plan.preferred, sys.stdout)}")
                    extended += 1
                if isinstance(plan, Duplicate):
                    shown = f"Duplicate of {plan.first}: {shown}"
                    duplicates += 1
                elif isinstance(plan, AlreadyThere) or plan.is_conflict:
                    shown += f" (already exists: {plan.name})"
                    existing += 1
                print(f"{plan.position} {shown}", flush=True)
    found = (
        f"{_counted(extended, 'Extended Mix', 'Extended Mixes')}, "
        f"{_counted(duplicates, 'Duplicate', 'Duplicates')} and "
        f"{_counted(existing, 'existing file', 'existing files')} found"
    )
    print(f"Dry run: {found}, nothing downloaded" if dry_run else found, flush=True)
    return shown_plans


def _report(plan: Failed | Unavailable, failures: "_Failures") -> None:
    if isinstance(plan, Failed):
        failures.add(f"{plan.position} {plan.reason}", plan.update_might_help)
    else:
        shown = linked(plan.preferred, sys.stdout)
        print(f"{plan.position} Not available: {shown} ({plan.reason})")


def _download(
    plans: Sequence[Plan],
    args: _Arguments,
    on_conflict: OnConflict,
    youtube_music: AlbumSource,
    youtube: AudioSource,
    failures: "_Failures",
) -> int:
    """Returns the exit code if there are no failures."""
    downloaded = 0
    downloads = [plan for plan in plans if isinstance(plan, Download)]
    skipped = sum(isinstance(plan, AlreadyThere) for plan in plans)
    duplicates = sum(isinstance(plan, Duplicate) for plan in plans)
    unavailable = sum(isinstance(plan, Unavailable) for plan in plans)

    if skipped and on_conflict != args.on_conflict:
        print(
            "Note: Existing files are skipped, because there is no terminal to ask in. "
            "Use --on-conflict replace to replace them."
        )
    if on_conflict == "ask":
        for plan in _ask_what_to_skip([plan for plan in downloads if plan.is_conflict]):
            print(f"{plan.position} Already exists, skipped: {_linked_name(plan)}")
            downloads.remove(plan)
            skipped += 1
    if downloads and not args.yes and not _confirmed(len(downloads)):
        print("Nothing downloaded.")
        return 0
    if downloads:
        args.output.mkdir(parents=True, exist_ok=True)

    mention_quality = args.audio_quality is not None
    for plan in downloads:
        print(f"{plan.position} Downloading: {_linked_name(plan)}", flush=True)
        preferred = plan.preferred
        if args.embed_metadata and not contains_year(args.filename_template):
            preferred = with_year_if_known(youtube_music, preferred)
        settings = AudioSettings(
            plan.format, args.audio_quality or "0", args.embed_metadata, args.embed_thumbnail
        )
        try:
            audio = save_audio(youtube, preferred, settings, plan.target, replace=plan.is_conflict)
        except ConversionFailed as error:
            shown = linked(preferred, sys.stderr)
            failures.add(f"{plan.position} Conversion failed: {shown} ({error})")
        except OSError as error:
            _report(save_failure(plan.position, preferred, error), failures)
        except DownloadFailed as error:
            failure = download_failure(plan.position, preferred, error)
            _report(failure, failures)
            unavailable += isinstance(failure, Unavailable)
        else:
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
    return 1 if unavailable else 0


def _linked_name(plan: Download) -> str:
    return linked(plan.preferred, sys.stdout, plan.name)


def _confirmed(downloads: int) -> bool:
    question = f"Download {_counted(downloads, 'Track', 'Tracks')}? [Y/n] "
    return _answer(question, _CONFIRMATIONS, if_input_ends="no") == "yes"


_CONFIRMATIONS = {"": "yes", "y": "yes", "yes": "yes", "n": "no", "no": "no"}

_CONFLICT_CHOICES = {
    "": "skip",
    "s": "skip",
    "skip": "skip",
    "r": "replace",
    "replace": "replace",
    "sa": "skip all",
    "skip all": "skip all",
    "ra": "replace all",
    "replace all": "replace all",
}


def _ask_what_to_skip(conflicts: Sequence[Download]) -> list[Download]:
    """The Conflicts in which the user wants to keep the existing file."""
    if not conflicts:
        return []
    print(f"{_counted(len(conflicts), 'file', 'files')} already there. Your choices for each:")
    print("  s   skip (default)")
    print("  r   replace")
    print("  sa  skip this and all remaining")
    print("  ra  replace this and all remaining")
    to_skip: list[Download] = []
    for index, plan in enumerate(conflicts):
        question = f"{plan.position} Already exists: {_linked_name(plan)} [S/r/sa/ra] "
        match _answer(question, _CONFLICT_CHOICES, if_input_ends="skip all"):
            case "skip":
                to_skip.append(plan)
            case "skip all":
                return [*to_skip, *conflicts[index:]]
            case "replace all":
                return to_skip
    return to_skip


def _answer(question: str, answers: Mapping[str, str], *, if_input_ends: str) -> str:
    """One of the values of answers, whose keys are what the user may type."""
    while True:
        try:
            reply = input(question)
        except EOFError:
            print(f"\nNo answer, taken as: {if_input_ends}")
            return if_input_ends
        except KeyboardInterrupt:
            print()
            raise
        if answer := answers.get(" ".join(reply.lower().split())):
            return answer


class _Failures:
    """The Tracks that failed. Each is reported right away, and all of them again at the end."""

    def __init__(self) -> None:
        self._messages: list[str] = []
        self._update_might_help = False

    def __len__(self) -> int:
        return len(self._messages)

    def add(self, message: str, update_might_help: bool = False) -> None:
        print_error(message)
        self._messages.append(message)
        self._update_might_help |= update_might_help

    def show(self, argv: Sequence[str]) -> None:
        print_error(f"\n{_counted(len(self), 'Track', 'Tracks')} failed:")
        for message in self._messages:
            print_error(f"  {message}")
        print_error(f"To try again, run:\n  {_command(argv)}")
        if self._update_might_help:
            print_error(f"YouTube changes often, so an update might help:\n  {_how_to_update()}")


def _is_standalone_executable() -> bool:
    """Whether nextrack was installed as one. PyInstaller sets the attribute."""
    return getattr(sys, "frozen", False)


def _how_to_update() -> str:
    if _is_standalone_executable():
        return "https://github.com/theChroma/nextrack/releases/latest"
    return "uv tool upgrade nextrack"


def _command(argv: Sequence[str]) -> str:
    """What to type into a terminal to run nextrack with these arguments."""
    return " ".join([_program(), *map(_quoted, argv)])


def _program() -> str:
    if not _is_standalone_executable():
        return "nextrack"
    file = Path(sys.executable)
    # Short forms where possible, because PowerShell does not run a path in quotes.
    if file.parent == Path.cwd():
        return _quoted(f".{os.sep}{file.name}")
    found = shutil.which("nextrack")
    if found and file.samefile(found):
        return "nextrack"
    return _quoted(str(file))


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


def _fail(message: str) -> int:
    print_error(f"nextrack: {message}")
    return 1
