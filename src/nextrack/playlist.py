"""Reading a Playlist, and the albums of its Tracks, from YouTube Music."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any, Protocol
from urllib.parse import parse_qs, urlsplit

from requests import RequestException
from ytmusicapi.exceptions import YTMusicError


UNEXPECTED_ANSWER = (LookupError, TypeError, ValueError, AttributeError)
"""What reading an answer of YouTube Music raises if it has another form than expected.

ytmusicapi has no error of its own for this. It also happens if the answer is just an error page.
"""


class InvalidPlaylistUrl(Exception):
    """The given text is not a link to a YouTube Music Playlist."""


class PlaylistUnreadable(Exception):
    """YouTube Music did not hand out the Playlist. The message says why."""


class AlbumUnreadable(Exception):
    """YouTube Music did not hand out the album. The message says why."""


class PlaylistSource(Protocol):
    """The part of ytmusicapi that reads Playlists."""

    def get_playlist(self, playlistId: str, limit: int | None = 100) -> dict[str, Any]: ...


class AlbumSource(Protocol):
    """The part of ytmusicapi that reads albums."""

    def get_album(self, browseId: str) -> dict[str, Any]: ...


@dataclass(frozen=True)
class Video:
    """An entry of a Playlist as YouTube lists it, rather than YouTube Music."""

    id: str
    title: str | None
    """None if the video was deleted or is private."""
    channel: str | None


class VideoListing(Protocol):
    def list_videos(self, playlist_id: str) -> list[Video]:
        """Raises PlaylistUnreadable."""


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
    """None if there is no video to download."""
    title: str
    artists: tuple[str, ...]
    greyed_out: bool = False
    """YouTube Music shows the Track but does not play it. YouTube itself may still do."""
    album: str | None = None
    album_id: str | None = None
    """None for a greyed-out Track of a Playlist, even if the name of the album is known."""
    cover_url: str | None = None
    """The square Cover of an Album Track. None for any other Track."""
    year: int | None = None
    """When the album was released. Only the album itself says so; see with_year()."""
    duration: int | None = None
    """In seconds."""
    user_upload: bool = False
    """A video uploaded by an ordinary user. Unknown for a greyed-out Track, and then False."""

    @property
    def label(self) -> str:
        return " - ".join(filter(None, (", ".join(self.artists), self.title)))

    @property
    def url(self) -> str | None:
        """Where to listen to the Track. None if there is no video."""
        if self.video_id is None:
            return None
        # YouTube Music does not play a Greyed-out Track, but YouTube itself may.
        host = "www.youtube.com" if self.greyed_out else "music.youtube.com"
        return f"https://{host}/watch?v={self.video_id}"

    @property
    def has_known_artists(self) -> bool:
        return bool(self.artists) and self.artists != _NO_NAME


def track_from_entry(entry: dict[str, Any]) -> Track:
    album = entry.get("album") or {}
    return Track(
        video_id=entry["videoId"],
        title=entry["title"],
        # Search results may lack the artists altogether.
        artists=tuple(artist["name"] for artist in entry.get("artists") or ()),
        greyed_out=entry["videoId"] is None,
        album=album.get("name"),
        album_id=album.get("id"),
        cover_url=_cover_url(entry.get("thumbnails") or []),
        duration=entry.get("duration_seconds"),
        user_upload=entry.get("videoType") == "MUSIC_VIDEO_TYPE_UGC",
    )


def _cover_url(thumbnails: list[dict[str, Any]]) -> str | None:
    """Entries only link to small versions of the Cover, but the size is part of the link."""
    square = [image["url"] for image in thumbnails if image["width"] == image["height"]]
    return re.sub(r"=w\d+-h\d+", "=w544-h544", square[-1]) if square else None


def with_year(source: AlbumSource, track: Track) -> Track:
    """Look up when the Track's album was released.

    Raises AlbumUnreadable.
    """
    if track.album_id is None:
        return track
    with _reading_an_album():
        return replace(track, year=_year(source.get_album(track.album_id)))


def tracks_on_album(source: AlbumSource, album_id: str) -> tuple[Track, ...]:
    """Everything on the album, in the form of Tracks, whether or not it is in the Playlist.

    Raises AlbumUnreadable.
    """
    with _reading_an_album():
        album = source.get_album(album_id)
        # What all of them have in common is only given once, for the album.
        common = {
            "album": {"name": album["title"], "id": album_id},
            "thumbnails": album["thumbnails"],
        }
        tracks = [track_from_entry({**entry, **common}) for entry in album["tracks"]]
        return tuple(replace(track, year=_year(album)) for track in tracks)


@contextmanager
def _reading_an_album() -> Iterator[None]:
    """Turns whatever goes wrong into AlbumUnreadable."""
    try:
        yield
    except (YTMusicError, RequestException) as error:
        raise AlbumUnreadable(str(error)) from error
    except UNEXPECTED_ANSWER as error:
        raise AlbumUnreadable("YouTube Music did not return the album.") from error


def _year(album: dict[str, Any]) -> int | None:
    year = album.get("year")
    return int(year) if year else None


@dataclass(frozen=True)
class Playlist:
    title: str
    tracks: tuple[Track, ...]


def read_playlist(source: PlaylistSource, listing: VideoListing, playlist_id: str) -> Playlist:
    try:
        playlist = source.get_playlist(playlist_id, limit=None)
    except (YTMusicError, RequestException) as error:
        raise PlaylistUnreadable(f"Could not read the Playlist: {error}") from error
    except UNEXPECTED_ANSWER as error:
        raise PlaylistUnreadable(
            "YouTube Music did not return this Playlist. "
            "Check the link, and that the Playlist is public or unlisted."
        ) from error
    tracks = tuple(map(track_from_entry, playlist["tracks"]))
    if any(track.greyed_out or track.artists == _NO_NAME for track in tracks):
        tracks = _completed(tracks, listing.list_videos(playlist_id))
    return Playlist(playlist["title"], tracks)


# What YouTube Music now and then reports instead of the channel name.
_NO_NAME = ("null",)


def _completed(tracks: tuple[Track, ...], videos: list[Video]) -> tuple[Track, ...]:
    """Fill in what YouTube Music leaves out: greyed-out Tracks have no video ID there.

    Those are matched by title and channel. Videos without any counterpart are not added:
    YouTube Music replaces some videos by the song, so they may be in the Playlist already
    under another ID.
    """
    channels = {video.id: video.channel for video in videos}
    known_ids = {track.video_id for track in tracks}
    unclaimed = [video for video in videos if video.id not in known_ids]

    def completed(track: Track) -> Track:
        if track.greyed_out:
            video = next((video for video in unclaimed if _is_video_of(track, video)), None)
            if video:
                unclaimed.remove(video)
                track = replace(track, video_id=video.id)
        channel = channels.get(track.video_id or "")
        if track.artists == _NO_NAME and channel:
            track = replace(track, artists=(channel,))
        return track

    return tuple(map(completed, tracks))


def _is_video_of(track: Track, video: Video) -> bool:
    if video.title != track.title:
        return False
    if not track.has_known_artists:
        return True
    channel = video.channel
    return channel is not None and any(_same_name(artist, channel) for artist in track.artists)


def _same_name(artist: str, channel: str) -> bool:
    """Whether the channel is the artist's, such as "Foo - Topic" or "Foo Productions" for "foo"."""
    channel = channel.removesuffix(" - Topic")
    if artist == channel:
        return True
    shorter, longer = sorted((_words(artist), _words(channel)), key=len)
    return bool(shorter) and longer[: len(shorter)] == shorter


def _words(name: str) -> list[str]:
    return re.findall(r"\w+", name.casefold())
