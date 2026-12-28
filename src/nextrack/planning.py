"""Deciding what to do with each Track of a Playlist before the first download."""

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from nextrack.audio import EXTENSIONS, AudioSource, DownloadFailed, VideoUnplayable
from nextrack.filenames import contains_year, file_name
from nextrack.playlist import AlbumSource, AlbumUnreadable, Playlist, Track, with_year
from nextrack.terminal import clear_progress, print_error, show_progress
from nextrack.versions import EarlierVersions, SearchFailed, SongSource, preferred_version


@dataclass(frozen=True)
class PlanSettings:
    output: Path
    format: str
    """One of EXTENSIONS, or best."""
    filename_template: str | None
    extended_search: bool
    on_conflict: str
    """ask, skip or replace."""


@dataclass(frozen=True)
class Download:
    number: int
    """The position of the Track in the Playlist, as in all of these."""
    track: Track
    preferred: Track
    format: str
    """One of EXTENSIONS."""
    name: str
    target: Path
    exists: bool
    """There is a file already, so this is only to be done if the user wants to replace it."""


@dataclass(frozen=True)
class AlreadyThere:
    """There is a file already, and it stays."""

    number: int
    track: Track
    preferred: Track
    name: str


@dataclass(frozen=True)
class Duplicate:
    number: int
    track: Track
    preferred: Track
    first: int
    """The number of the Track whose Duplicate it is."""


@dataclass(frozen=True)
class Unavailable:
    number: int
    preferred: Track
    reason: str


@dataclass(frozen=True)
class Failed:
    number: int
    reason: str
    update_might_help: bool = False


type Plan = Download | AlreadyThere | Duplicate | Unavailable | Failed


def plan_downloads(
    playlist: Playlist, settings: PlanSettings, youtube_music: SongSource, youtube: AudioSource
) -> Iterator[Plan]:
    """The plan for each Track, in the order of the Playlist.

    Shows the progress if someone is watching.
    """
    total = len(playlist.tracks)
    planner = _Planner(settings, youtube_music, youtube, total)
    for number, track in enumerate(playlist.tracks, start=1):
        show_progress(f"Checking {number}/{total}")
        try:
            plan = planner.plan(number, track)
        finally:
            clear_progress()
        yield plan


class _Planner:
    def __init__(
        self, settings: PlanSettings, youtube_music: SongSource, youtube: AudioSource, total: int
    ) -> None:
        self._settings = settings
        self._youtube_music = youtube_music
        self._youtube = youtube
        self._total = total
        # Both without the Unavailable Tracks, because a later Track can step in for them.
        self._earlier = EarlierVersions()
        self._names: dict[str, tuple[int, Track]] = {}

    def plan(self, number: int, track: Track) -> Plan:
        preferred = track
        if self._settings.extended_search:
            try:
                preferred = preferred_version(self._youtube_music, track)
            except SearchFailed as error:
                return Failed(number, str(error))
        if first := self._earlier.duplicate_of(preferred):
            return Duplicate(number, track, preferred, first)
        try:
            plan = self._plan_file(number, track, preferred)
        except DownloadFailed as error:
            plan = download_failure(number, preferred, error)
        except OSError as error:
            plan = save_failure(number, preferred, error)
        if not isinstance(plan, Unavailable):
            self._earlier.add(preferred, number)
        return plan

    def _plan_file(self, number: int, track: Track, preferred: Track) -> Plan:
        """Raises DownloadFailed or OSError."""
        settings = self._settings
        format = settings.format
        if format == "best":
            format = self._youtube.best_format(_require_video(preferred))
        if contains_year(settings.filename_template):
            preferred = with_year_if_known(self._youtube_music, preferred)
        name = file_name(preferred, EXTENSIONS[format], settings.filename_template)

        # Windows does not tell upper from lower case.
        key = str(Path(name)).casefold()
        if key in self._names:
            first, other = self._names[key]
            return Failed(
                number,
                f"Same file name as [{first}/{self._total}]: {preferred.label} and {other.label} "
                f"would both be {name}. To tell them apart, add a field such as %(id)s to "
                "--filename-template",
            )
        self._names[key] = number, preferred

        target = settings.output / name
        exists = target.exists()
        already_there = AlreadyThere(number, track, preferred, name)
        if exists and settings.on_conflict == "skip":
            return already_there
        if preferred.greyed_out and settings.format != "best":
            # Only YouTube knows whether it is an Unavailable Track.
            try:
                self._youtube.best_format(_require_video(preferred))
            except VideoUnplayable:
                if exists and settings.on_conflict == "ask":
                    # There is nothing to replace it with, so there is no point in asking.
                    return already_there
                del self._names[key]
                raise
        return Download(number, track, preferred, format, name, target, exists)


def download_failure(number: int, preferred: Track, error: DownloadFailed) -> Unavailable | Failed:
    if preferred.greyed_out and isinstance(error, VideoUnplayable):
        return Unavailable(number, preferred, str(error))
    return Failed(number, f"Download failed: {preferred.label} ({error})", update_might_help=True)


def save_failure(number: int, preferred: Track, error: OSError) -> Failed:
    return Failed(number, f"Could not save the file: {preferred.label} ({os_reason(error)})")


def _require_video(track: Track) -> str:
    if track.video_id is None:
        raise VideoUnplayable("YouTube does not play it either")
    return track.video_id


def with_year_if_known(youtube_music: AlbumSource, track: Track) -> Track:
    try:
        return with_year(youtube_music, track)
    except AlbumUnreadable as error:
        clear_progress()
        print_error(f"Warning: No year for {track.label}: {error}")
        return track


def os_reason(error: OSError) -> str:
    # The text of the exception itself is in the language of the system on Windows.
    return os.strerror(error.errno) if error.errno else str(error)
