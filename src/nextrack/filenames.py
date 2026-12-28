"""Naming the audio file of a Track."""

import re
from functools import cache
from typing import Any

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


def contains_year(template: str | None) -> bool:
    """Whether file_name() needs the year of the Track for this template."""
    return template is not None and "release_year" in template


def file_name(track: Track, extension: str, template: str | None = None) -> str:
    """The name yt-dlp gives the file, with characters Windows forbids replaced.

    With a template of the user's own it may contain directories. Only the fields below are
    known before the download; yt-dlp fills in "NA" for any other.
    """
    fields = {
        "id": track.video_id,
        "title": track.title,
        "artist": ", ".join(track.artists) or None,
        "artists": list(track.artists) or None,
        "album": track.album,
        "release_year": track.year,
        "ext": extension,
    }
    if template is None:
        template = _DEFAULT_TEMPLATE
        fields["name"] = track.label
    name = _namer(template).prepare_filename(fields) or "_"
    return name if name.endswith(f".{extension}") else f"{name}.{extension}"


class _Namer(YoutubeDL):  # type: ignore[misc]
    """Names files like yt-dlp, but only the template decides about the directory.

    In yt-dlp an artist called ".." leads to the parent directory, and an empty first field to
    the root directory.
    """

    def evaluate_outtmpl(self, outtmpl: str, *args: Any, **kwargs: Any) -> str:
        root = re.match(r"(?:[A-Za-z]:)?[/\\]*(?:\.\.?[/\\]+)*", outtmpl)
        assert root is not None
        name = super().evaluate_outtmpl(outtmpl[root.end() :], *args, **kwargs)
        name = re.sub(r"(?<![^/\\])[. ]+(?![^/\\])", "_", name)
        return root[0] + name.lstrip("/\\")


@cache
def _namer(template: str) -> _Namer:
    return _Namer({"quiet": True, "windowsfilenames": True, "outtmpl": template})
