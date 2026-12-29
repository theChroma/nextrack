"""Deciding what to do with each track of a playlist before the first download."""

import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from nextrack.audio import EXTENSIONS, AudioSource, DownloadFailed, VideoUnplayable
from nextrack.filenames import contains_year, file_name
from nextrack.playlist import AlbumSource, AlbumUnreadable, Playlist, Track, with_year
from nextrack.terminal import clear_progress, linked, os_reason, print_error, show_progress
from nextrack.versions import (
    EarlierVersions,
    SearchFailed,
    SearchMemory,
    SongSource,
    preferred_version,
)


type OnConflict = Literal["ask", "skip", "replace"]


@dataclass(frozen=True)
class PlanSettings:
    output: Path
    format: str
    """One of EXTENSIONS, or best."""
    filename_template: str | None
    extended_search: bool
    on_conflict: OnConflict


@dataclass(frozen=True)
class Download:
    position: str
    """Of the track in the playlist, such as [2/4]. The same in all of these."""
    track: Track
    preferred: Track
    format: str
    """One of EXTENSIONS."""
    name: str
    target: Path
    is_conflict: bool
    """There is a file already, which this replaces if the user agrees."""


@dataclass(frozen=True)
class AlreadyThere:
    """There is a file already, and it stays, or there is nothing to replace it with."""

    position: str
    track: Track
    preferred: Track
    name: str


@dataclass(frozen=True)
class Duplicate:
    position: str
    track: Track
    preferred: Track
    first: str
    """The position of the track whose duplicate it is."""


@dataclass(frozen=True)
class Unavailable:
    position: str
    preferred: Track
    reason: str


@dataclass(frozen=True)
class Failed:
    position: str
    reason: str
    """Meant for stderr, because the tracks in it may be links."""
    update_might_help: bool = False


type Plan = Download | AlreadyThere | Duplicate | Unavailable | Failed


def plan_downloads(
    playlist: Playlist,
    settings: PlanSettings,
    youtube_music: SongSource,
    youtube: AudioSource,
    memory: SearchMemory,
) -> Iterator[Plan]:
    """The plan for each track, in the order of the playlist.

    Shows the progress if someone is watching.
    """
    total = len(playlist.tracks)
    planner = _Planner(settings, youtube_music, youtube, memory, total)
    for number, track in enumerate(playlist.tracks, start=1):
        show_progress(f"Checking {number}/{total}")
        try:
            plan = planner.plan(number, track)
        finally:
            clear_progress()
        yield plan


class _Planner:
    def __init__(
        self,
        settings: PlanSettings,
        youtube_music: SongSource,
        youtube: AudioSource,
        memory: SearchMemory,
        total: int,
    ) -> None:
        self._settings = settings
        self._youtube_music = youtube_music
        self._youtube = youtube
        self._memory = memory
        self._total = total
        # Both without the unavailable tracks, because a later track can step in for them.
        self._earlier = EarlierVersions()
        self._names: dict[str, tuple[str, Track]] = {}
        """The track that got the name, by the name without regard to case."""

    def plan(self, number: int, track: Track) -> Plan:
        position = self._position(number)
        preferred = track
        if self._settings.extended_search:
            try:
                preferred = preferred_version(self._youtube_music, track, self._memory)
            except SearchFailed as error:
                shown = linked(track, sys.stderr)
                return Failed(
                    position, f"Could not search for an extended mix of {shown}: {error}"
                )
        if first := self._earlier.duplicate_of(preferred):
            return Duplicate(position, track, preferred, self._position(first))
        if contains_year(self._settings.filename_template):
            preferred = with_year_if_known(self._youtube_music, preferred)

        format = self._settings.format
        failure = None
        # Only YouTube knows the best format, and which greyed-out tracks are unavailable tracks.
        if format == "best" or preferred.greyed_out:
            try:
                best = self._youtube.best_format(_require_video(preferred))
                format = best if format == "best" else format
            except DownloadFailed as error:
                failure = download_failure(position, preferred, error)
        try:
            if isinstance(failure, Unavailable):
                return self._existing_file(position, track, preferred, format) or failure
            self._earlier.add(preferred, number)
            if format == "best":
                assert failure is not None
                self._reserve_names(position, preferred)
                return failure
            # Any other failure may be over by the time of the download.
            return self._plan_file(position, track, preferred, format)
        except OSError as error:
            return save_failure(position, preferred, error)

    def _existing_file(
        self, position: str, track: Track, preferred: Track, format: str
    ) -> AlreadyThere | None:
        """The file of an unavailable track, unless the user wants a new one.

        The track does not claim it, because it can just as well be that of a later track.
        """
        if format == "best" or self._settings.on_conflict == "replace":
            return None
        name = self._name(preferred, EXTENSIONS[format])
        if not (self._settings.output / name).exists():
            return None
        return AlreadyThere(position, track, preferred, name)

    def _reserve_names(self, position: str, preferred: Track) -> None:
        """For a track that failed before its extension was known.

        Otherwise the next run would take the file of a different track for that of this one.
        """
        for extension in set(EXTENSIONS.values()):
            name = self._name(preferred, extension)
            self._names.setdefault(_ignoring_case(name), (position, preferred))

    def _plan_file(self, position: str, track: Track, preferred: Track, format: str) -> Plan:
        """Raises OSError."""
        name = self._name(preferred, EXTENSIONS[format])
        first, other = self._names.setdefault(_ignoring_case(name), (position, preferred))
        if first != position:
            return Failed(
                position,
                f"Same file name as {first}: {linked(preferred, sys.stderr)} and "
                f"{linked(other, sys.stderr)} would both be {name}. "
                "To tell them apart, add a field such as %(id)s to --filename-template",
            )
        target = self._settings.output / name
        exists = target.exists()
        if exists and self._settings.on_conflict == "skip":
            return AlreadyThere(position, track, preferred, name)
        return Download(position, track, preferred, format, name, target, is_conflict=exists)

    def _name(self, preferred: Track, extension: str) -> str:
        return file_name(preferred, extension, self._settings.filename_template)

    def _position(self, number: int) -> str:
        return f"[{number}/{self._total}]"


def _ignoring_case(name: str) -> str:
    # Windows does not tell upper from lower case.
    return str(Path(name)).casefold()


def download_failure(position: str, preferred: Track, error: DownloadFailed) -> Unavailable | Failed:
    if preferred.greyed_out and isinstance(error, VideoUnplayable):
        return Unavailable(position, preferred, str(error))
    shown = linked(preferred, sys.stderr)
    return Failed(position, f"Download failed: {shown} ({error})", update_might_help=True)


def save_failure(position: str, preferred: Track, error: OSError) -> Failed:
    shown = linked(preferred, sys.stderr)
    return Failed(position, f"Could not save the file: {shown} ({os_reason(error)})")


def _require_video(track: Track) -> str:
    if track.video_id is None:
        raise VideoUnplayable("YouTube does not play it either")
    return track.video_id


def with_year_if_known(youtube_music: AlbumSource, track: Track) -> Track:
    try:
        return with_year(youtube_music, track)
    except AlbumUnreadable as error:
        clear_progress()
        print_error(f"Warning: No year for {linked(track, sys.stderr)}: {error}")
        return track
