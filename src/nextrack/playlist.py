"""Reading a Playlist from YouTube Music."""

from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import parse_qs, urlsplit

from requests import RequestException
from ytmusicapi.exceptions import YTMusicError


class InvalidPlaylistUrl(Exception):
    """The given text is not a link to a YouTube Music Playlist."""


class PlaylistUnreadable(Exception):
    """YouTube Music did not hand out the Playlist. The message says why."""


class PlaylistSource(Protocol):
    """The part of ytmusicapi that nextrack uses."""

    def get_playlist(self, playlistId: str, limit: int | None = 100) -> dict[str, Any]: ...


def playlist_id_from_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        raise InvalidPlaylistUrl(url) from None
    is_youtube = host in ("youtube.com", "youtu.be") or host.endswith(".youtube.com")
    playlist_ids = parse_qs(parts.query).get("list")
    if not is_youtube or not playlist_ids:
        raise InvalidPlaylistUrl(url)
    return playlist_ids[0]


@dataclass(frozen=True)
class Track:
    video_id: str | None
    """None if YouTube Music lists the Track but no longer plays it."""
    title: str
    artists: tuple[str, ...]


def track_from_entry(entry: dict[str, Any]) -> Track:
    return Track(
        video_id=entry["videoId"],
        title=entry["title"],
        artists=tuple(artist["name"] for artist in entry["artists"]),
    )


@dataclass(frozen=True)
class Playlist:
    title: str
    tracks: tuple[Track, ...]


def read_playlist(source: PlaylistSource, playlist_id: str) -> Playlist:
    try:
        playlist = source.get_playlist(playlist_id, limit=None)
    except KeyError:
        # ytmusicapi has no error of its own for this: the response just lacks the contents.
        raise PlaylistUnreadable(
            "YouTube Music did not return this Playlist. "
            "Check the link, and that the Playlist is public or unlisted."
        ) from None
    except (YTMusicError, RequestException) as error:
        raise PlaylistUnreadable(f"Could not read the Playlist: {error}") from error
    return Playlist(playlist["title"], tuple(map(track_from_entry, playlist["tracks"])))
