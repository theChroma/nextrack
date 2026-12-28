"""Finding the Preferred Version of a Track, and telling which versions are the same."""

import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from requests import RequestException
from ytmusicapi.exceptions import YTMusicError

from nextrack.playlist import (
    UNEXPECTED_ANSWER,
    AlbumSource,
    AlbumUnreadable,
    Track,
    track_from_entry,
    tracks_on_album,
)


class SearchFailed(Exception):
    """It is unknown whether the Track has an Extended Mix. The message says why."""

    def __init__(self, track: Track, reason: object) -> None:
        super().__init__(f"Could not search for an Extended Mix of {track.label}: {reason}")


class SongSource(AlbumSource, Protocol):
    """The part of ytmusicapi that finds songs."""

    def search(self, query: str, filter: Literal["songs"]) -> list[dict[str, Any]]: ...


class SearchMemory(Protocol):
    def results(self, search: str, find: Callable[[], tuple[Track, ...]]) -> tuple[Track, ...]:
        """What the search is remembered to have found, otherwise what find() returns.

        The latter is remembered, unless find() raises an exception. The text has to tell the
        search from all others, including those of another kind.
        """


class _NoMemory:
    def results(self, search: str, find: Callable[[], tuple[Track, ...]]) -> tuple[Track, ...]:
        return find()


def preferred_version(
    source: SongSource, track: Track, memory: SearchMemory = _NoMemory()
) -> Track:
    """The Extended Mix of the Track if there is one, otherwise the Track itself.

    Raises SearchFailed.
    """
    if track.user_upload or _Title.parse(track.title).is_extended:
        return track
    return _from_album(source, track, memory) or _from_search(source, track, memory) or track


type _Identity = str | tuple[frozenset[str], str]


class EarlierVersions:
    """The versions of earlier Tracks, to tell which Track is a Duplicate of which."""

    def __init__(self) -> None:
        self._numbers: dict[_Identity, int] = {}

    def add(self, version: Track, number: int) -> None:
        """Remember the Preferred Version of the Track with this number in the Playlist."""
        for identity in _identities(version):
            self._numbers.setdefault(identity, number)

    def duplicate_of(self, version: Track) -> int | None:
        """The number of the first Track with the same version, if there is one."""
        numbers = [self._numbers.get(identity) for identity in _identities(version)]
        first = min((number for number in numbers if number is not None), default=None)
        if first is not None:
            # The same version may come with other artists, by which later Tracks match.
            self.add(version, first)
        return first


def _identities(version: Track) -> set[_Identity]:
    """Two versions are the same if they have any of these in common."""
    identities: set[_Identity] = set()
    if version.video_id is not None:
        identities.add(version.video_id)
    if version.has_known_artists:
        # Punctuation counts: "Foo 1.1" is not "Foo 11", and a wrong match loses a Track.
        title = " ".join(_normalized(version.title).split())
        identities.add((frozenset(_artists(version)), title))
    return identities


def _from_album(source: SongSource, track: Track, memory: SearchMemory) -> Track | None:
    album_id = track.album_id
    if album_id is None:
        return None
    try:
        # All of the candidates are remembered rather than the Extended Mix, so that a change of
        # the rules by which it is chosen takes effect at once.
        candidates = memory.results(
            f"album {album_id}", lambda: tracks_on_album(source, album_id)
        )
    except AlbumUnreadable as error:
        raise SearchFailed(track, error) from error
    return _longest_extended_mix(candidates, track)


def _from_search(source: SongSource, track: Track, memory: SearchMemory) -> Track | None:
    # With a label, the search often finds the video but not the Extended Mix.
    query = f"{' '.join(track.artists)} {_without_labels(track.title)} Extended"
    try:
        candidates = memory.results(
            f"songs {query}",
            lambda: tuple(map(track_from_entry, source.search(query, filter="songs"))),
        )
    except (YTMusicError, RequestException) as error:
        raise SearchFailed(track, error) from error
    except UNEXPECTED_ANSWER as error:
        raise SearchFailed(track, "YouTube Music did not return any results.") from error
    return _longest_extended_mix(candidates, track)


def _longest_extended_mix(candidates: Iterable[Track], track: Track) -> Track | None:
    matches = [candidate for candidate in candidates if _is_extended_mix(candidate, track)]
    return max(matches, key=lambda match: match.duration or 0, default=None)


def _is_extended_mix(candidate: Track, track: Track) -> bool:
    return (
        candidate.video_id is not None
        and _Title.parse(candidate.title).is_extended_mix_of(_Title.parse(track.title))
        and _same_artists(candidate, track)
        and not _is_remix_by_someone_else(candidate, track)
        and _is_longer(candidate, track)
    )


def _is_longer(candidate: Track, track: Track) -> bool:
    if candidate.duration is None or track.duration is None:
        return False
    return candidate.duration > track.duration


def _same_artists(one: Track, other: Track) -> bool:
    """Whether all artists of one side appear on the other. Unknown artists are never the same."""
    fewer, more = sorted((_artists(one), _artists(other)), key=len)
    return bool(fewer) and fewer <= more


def _is_remix_by_someone_else(candidate: Track, track: Track) -> bool:
    """Whether only the candidate is a remix, probably made by an artist the Track lacks."""
    return (
        _Title.parse(candidate.title).is_remix
        and not _Title.parse(track.title).is_remix
        and not _artists(candidate) <= _artists(track)
    )


def _artists(track: Track) -> set[str]:
    # Some names consist of nothing but punctuation.
    return {" ".join(_words(_normalized(name))) or name for name in track.artists}


# Words that say nothing about which recording it is, as long as they are in the addition.
_NEUTRAL = {"extended", "mix", "version", "edit", "remix", "original", "radio"}


@dataclass(frozen=True)
class _Title:
    """The words of a title, without case, accents, punctuation, labels and guests ("feat. ...")."""

    core: tuple[str, ...]
    addition: tuple[tuple[str, ...], ...]
    """What is in brackets or after " - ". Each of these is a part of its own."""

    @classmethod
    def parse(cls, title: str) -> "_Title":
        core: list[str] = []
        addition: list[tuple[str, ...]] = []
        depth = 0
        after_dash = False
        relevant = _without_guests(_without_labels(_normalized(title)))
        for piece in re.split(r"([()\[\]]| - )", relevant):
            if piece in ("(", "["):
                depth += 1
            elif piece in (")", "]"):
                depth = max(depth - 1, 0)
            elif piece == " - ":
                after_dash = after_dash or not depth
            elif depth or after_dash:
                addition.append(tuple(_words(piece)))
            else:
                core += _words(piece)
        return cls(tuple(core), tuple(addition))

    @property
    def is_extended(self) -> bool:
        return any("extended" in part for part in self.addition)

    @property
    def is_remix(self) -> bool:
        return any("remix" in part for part in self.addition)

    @property
    def is_nameless_remix(self) -> bool:
        """Whether it is a remix, but does not say whose: "Foo (Of the Night) [Remix]"."""
        return any("remix" in part and _NEUTRAL.issuperset(part) for part in self.addition)

    @property
    def qualifier(self) -> tuple[str, ...]:
        """What the addition says about the recording, such as who made the remix."""
        return tuple(word for part in self.addition for word in part if word not in _NEUTRAL)

    def is_extended_mix_of(self, original: "_Title") -> bool:
        return (
            self.is_extended
            and not original.is_extended
            and bool(self.core or self.qualifier)
            and self.core == original.core
            and self.qualifier == original.qualifier
            and (self.is_remix or not original.is_nameless_remix)
        )


def _normalized(text: str) -> str:
    """The text without case, and with the usual form of characters such as full-width brackets."""
    # Unicode would turn this one, often used as an apostrophe, into a space and an accent.
    return unicodedata.normalize("NFKC", text.casefold().replace("\N{ACUTE ACCENT}", "'"))


# A bracket that says nothing but what kind of video it is, such as "(Official Video)".
_LABEL = re.compile(
    r"[(\[]"
    r"(?:[^\w()\[\]]*\b(?:official|music|video|videoclip|audio|lyrics?|visuali[sz]er|hd|4k)\b)+"
    r"[^\w()\[\]]*[)\]]",
    re.IGNORECASE,
)


def _without_labels(title: str) -> str:
    return _LABEL.sub(" ", title)


def _without_guests(title: str) -> str:
    return re.sub(r"(?<=[\s(\[])(feat\b|ft\.|featuring\b)((?! - )[^()\[\]])*", "", title)


# "Don't" is one word, and so is "S.O.S.". The last two only choose how an emoji is drawn.
_WITHIN_WORDS = dict.fromkeys(map(ord, ".'`\u2018\u2019\u02bc\ufe0e\ufe0f"))


def _words(text: str) -> list[str]:
    decomposed = unicodedata.normalize("NFD", text.translate(_WITHIN_WORDS))
    # Only these are accents. In other scripts such marks make up different letters.
    without_accents = unicodedata.normalize("NFC", re.sub("[\u0300-\u036f]", "", decomposed))
    return "".join(" " if _separates_words(char) else char for char in without_accents).split()


def _separates_words(char: str) -> bool:
    """Whether it is punctuation, a space or a control character."""
    return unicodedata.category(char)[0] in "PZC"
