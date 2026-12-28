"""The login that the user hands to nextrack as a browser.json."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from string import printable
from urllib.parse import quote

from requests.utils import check_header_validity


class InvalidLogin(Exception):
    """The file is not a browser.json with a login."""


@dataclass(frozen=True)
class Login:
    """As sensitive as a password, so it must never be part of a message."""

    headers: dict[str, str] = field(repr=False)
    """What the browser sent to YouTube Music, by the name in lower case. ytmusicapi sends it, too."""

    @property
    def cookies(self) -> dict[str, str]:
        # Encoded in the same way as by ytmusicapi.
        header = quote(self.headers["cookie"], safe=printable)
        pairs = (cookie.partition("=") for cookie in header.split(";"))
        return {name.strip(): value.strip() for name, _, value in pairs if name.strip()}

    @property
    def is_enough_for_downloads(self) -> bool:
        """Whether yt-dlp takes it as a login. ytmusicapi needs less."""
        return "LOGIN_INFO" in self.cookies


def read_login(file: Path) -> Login:
    """Raises OSError or InvalidLogin."""
    content = file.read_bytes()
    try:
        headers = {name.lower(): value for name, value in json.loads(content).items()}
        for header in headers.items():
            # Otherwise requests does so later, and its message contains the header.
            check_header_validity(header)
    except (ValueError, AttributeError):
        raise InvalidLogin from None
    login = Login(headers)
    # What ytmusicapi goes by: other kinds of logins have another authorization.
    if (
        "SAPISIDHASH" not in headers.get("authorization", "")
        or "cookie" not in headers
        or "__Secure-3PAPISID" not in login.cookies
    ):
        raise InvalidLogin
    return login
