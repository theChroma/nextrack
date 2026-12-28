"""Naming the audio file of a Track."""

from functools import cache

from yt_dlp import YoutubeDL

from nextrack.playlist import Track

# File systems allow 255 bytes per name. The rest is room for the extension.
_DEFAULT_TEMPLATE = "%(name).250B.%(ext)s"


class InvalidTemplate(Exception):
    """The text is not a template yt-dlp understands. The message says why."""


def check_template(template: str) -> None:
    if not template.strip():
        raise InvalidTemplate("it is empty")
    if error := YoutubeDL.validate_outtmpl(template):
        raise InvalidTemplate(str(error))


def file_name(track: Track, extension: str, template: str | None = None) -> str:
    """The name yt-dlp gives the file, with characters Windows forbids replaced.

    With a template of the user's own it may contain directories. Only the fields below are
    known before the download; yt-dlp fills in "NA" for any other.
    """
    fields = {
        "name": track.label,
        "id": track.video_id,
        "title": _harmless(track.title),
        "track": _harmless(track.title),
        "artist": _harmless(", ".join(track.artists)) if track.artists else None,
        "artists": [_harmless(artist) for artist in track.artists] or None,
        "album": _harmless(track.album) if track.album else None,
        "release_year": track.year,
        "ext": extension,
    }
    name = _ytdl(template or _DEFAULT_TEMPLATE).prepare_filename(fields) or "_"
    return name if name.endswith(f".{extension}") else f"{name}.{extension}"


def _harmless(value: str) -> str:
    """As a directory of its own, a name of nothing but dots would lead somewhere else."""
    return value if value.strip(". ") else "_"


@cache
def _ytdl(template: str) -> YoutubeDL:
    return YoutubeDL({"quiet": True, "windowsfilenames": True, "outtmpl": template})
