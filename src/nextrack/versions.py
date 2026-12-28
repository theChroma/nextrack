"""Finding the Preferred Version of a Track."""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from requests import RequestException
from ytmusicapi.exceptions import YTMusicError

from nextrack.playlist import AlbumSource, AlbumUnreadable, Track, album_tracks, track_from_entry


class SearchFailed(Exception):
    """It is unknown whether there is an Extended Mix. The message says why."""


class SongSource(AlbumSource, Protocol):
    """The part of ytmusicapi that finds songs."""

    def search(self, query: str, filter: Literal["songs"]) -> list[dict[str, Any]]: ...


def preferred_version(source: SongSource, track: Track) -> Track:
    """The Extended Mix of the Track if there is one, otherwise the Track itself.

    Raises SearchFailed.
    """
    if track.user_upload or _Title.parse(track.title).is_extended:
        return track
    try:
        return _from_album(source, track) or _from_search(source, track) or track
    except (AlbumUnreadable, KeyError, YTMusicError, RequestException) as error:
        raise SearchFailed(f"Could not search for an Extended Mix of {track.label}: {error}") from error


def _from_album(source: SongSource, track: Track) -> Track | None:
    if track.album_id is None:
        return None
    return _longest_extended_mix(album_tracks(source, track.album_id), track)


def _from_search(source: SongSource, track: Track) -> Track | None:
    query = f"{' '.join(track.artists)} {track.title} Extended"
    return _longest_extended_mix(map(track_from_entry, source.search(query, filter="songs")), track)


def _longest_extended_mix(candidates: Iterable[Track], track: Track) -> Track | None:
    matches = [candidate for candidate in candidates if _is_extended_mix(candidate, track)]
    return max(matches, key=lambda match: match.duration or 0, default=None)


def _is_extended_mix(candidate: Track, track: Track) -> bool:
    return (
        candidate.video_id is not None
        and _Title.parse(candidate.title).is_extended_mix_of(_Title.parse(track.title))
        and _same_artists(candidate, track)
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


def _artists(track: Track) -> set[str]:
    # Some names consist of nothing but punctuation.
    return {"".join(_words(_plain(name))) or name for name in track.artists}


# Words that say nothing about which recording it is, as long as they are in the addition.
_NEUTRAL = {"extended", "mix", "version", "edit", "remix", "original", "radio"}


@dataclass(frozen=True)
class _Title:
    """A title in the form in which it is compared: without case, accents and punctuation."""

    core: str
    addition: frozenset[str]
    """The words in brackets or after " - "."""
    name: str
    """What is left of the addition without the neutral words, such as the name of a remixer."""

    @classmethod
    def parse(cls, title: str) -> "_Title":
        core: list[str] = []
        addition: list[str] = []
        depth = 0
        after_dash = False
        for piece in re.split(r"([()\[\]])", _plain(title)):
            if piece in ("(", "["):
                depth += 1
            elif piece in (")", "]"):
                depth = max(depth - 1, 0)
            elif depth or after_dash:
                addition += _words(_without_guests(piece))
            else:
                before, dash, after = piece.partition(" - ")
                after_dash = bool(dash)
                core += _words(_without_guests(before))
                addition += _words(_without_guests(after))
        # Joined, because punctuation may stand for a space or for nothing: "Re-Work", "Don't".
        return cls(
            core="".join(core),
            addition=frozenset(addition),
            name="".join(word for word in addition if word not in _NEUTRAL),
        )

    @property
    def is_extended(self) -> bool:
        return "extended" in self.addition

    def is_extended_mix_of(self, original: "_Title") -> bool:
        is_nameless_remix = "remix" in original.addition and not original.name
        return (
            self.is_extended
            and not original.is_extended
            and bool(self.core or self.name)
            and self.core == original.core
            and self.name == original.name
            and ("remix" in self.addition or not is_nameless_remix)
        )


def _plain(text: str) -> str:
    """The text without case and accents."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _without_guests(text: str) -> str:
    return re.sub(r"(^|\s)(feat\b|ft\.|featuring\b).*", "", text)


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text)
