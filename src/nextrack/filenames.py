"""Naming the audio file of a Track."""

from functools import cache

from yt_dlp import YoutubeDL

from nextrack.playlist import Track

EXTENSION = "m4a"

# File systems allow 255 bytes per name. The rest is room for the extension.
_TEMPLATE = "%(name).250B.%(ext)s"


def file_name(track: Track) -> str:
    """The name yt-dlp gives the file, with characters Windows forbids replaced."""
    name = f"{', '.join(track.artists)} - {track.title}"
    return str(_namer().prepare_filename({"name": name, "ext": EXTENSION}))


@cache
def _namer() -> YoutubeDL:
    return YoutubeDL({"quiet": True, "windowsfilenames": True, "outtmpl": _TEMPLATE})
