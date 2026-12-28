"""Where the login goes, with the real ytmusicapi and yt-dlp, but without a network."""

import json
import subprocess
from email.message import Message
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

import pytest
from requests import ConnectionError, PreparedRequest, Response
from requests.adapters import HTTPAdapter
from urllib3 import HTTPResponse
from yt_dlp.extractor.youtube import YoutubeIE

from nextrack.audio import AudioSettings
from nextrack.cli import main
from nextrack.login import read_login
from nextrack.playlist import PlaylistUnreadable, Track
from nextrack.youtube import YouTube

URL = "https://music.youtube.com/playlist?list=PLprivate"
SONG = "David Novacek, George Cooper - Sientela (Radio Edit).m4a"

COOKIES = "SID=secret1; __Secure-3PAPISID=secret2; LOGIN_INFO=secret3:a=="

# What `ytmusicapi browser` makes of the headers that a browser sends to YouTube Music.
BROWSER_JSON = {
    "accept": "*/*",
    "authorization": "SAPISIDHASH 1_secret4",
    "content-type": "application/json",
    "cookie": COOKIES,
    "origin": "https://music.youtube.com",
    "user-agent": "Mozilla/5.0",
    "x-goog-authuser": "0",
    "x-goog-visitor-id": "visitor",
}


def is_youtube(host: str) -> bool:
    return host == "youtube.com" or host.endswith(".youtube.com")


class FakeInternet:
    """Answers whatever ytmusicapi and yt-dlp send, and keeps it."""

    def __init__(self, files: Path) -> None:
        self.files = files
        self.requests: list[PreparedRequest] = []
        self.redirects: dict[str, str] = {}
        """Where to redirect to, by host."""
        self.login_expired = False

    def answer(self, request: PreparedRequest) -> Response:
        self.requests.append(request)
        assert request.url
        host = urlsplit(request.url).hostname or ""
        status, headers, body = 200, {}, b""
        if host in self.redirects:
            status, headers = 307, {"Location": self.redirects[host]}
        elif host == "music.youtube.com":
            cookies = str(request.headers.get("Cookie", ""))
            # Without a login, the answer for a private Playlist lacks the contents.
            private = Path(__file__).parent / "data" / "raw_playlist.json"
            body = private.read_bytes() if cookies.startswith(COOKIES) else b"{}"
        elif host.endswith(".googlevideo.com"):
            body = (self.files / "audio.m4a").read_bytes()
        elif host.endswith(".googleusercontent.com"):
            body = (self.files / "cover.jpg").read_bytes()
        elif self.login_expired:
            # How YouTube says that it does not accept the login any more.
            deletion = "LOGIN_INFO=; Domain=.youtube.com; Path=/; Expires=Thu, 01-Jan-1970 00:00:00 GMT"
            headers = {"Set-Cookie": deletion}
        response = Response()
        response.status_code = status
        response.headers.update(headers)
        response.raw = HTTPResponse(BytesIO(body), headers, status, preload_content=False)
        # Where requests looks for cookies.
        message = Message()
        for name, value in headers.items():
            message[name] = value
        setattr(response.raw, "_original_response", SimpleNamespace(msg=message, isclosed=lambda: True))
        response.request, response.url = request, request.url
        return response

    def hosts(self) -> set[str]:
        return {urlsplit(request.url or "").hostname or "" for request in self.requests}

    def hosts_that_got_the_login(self) -> set[str]:
        return {
            urlsplit(request.url or "").hostname or ""
            for request in self.requests
            if "secret" in f"{request.url} {request.headers} {request.body!r}"
            or "Authorization" in request.headers
        }


@pytest.fixture(scope="session")
def files(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("files")
    noise = ("-f", "lavfi", "-i", "anoisesrc=duration=1", "-c:a", "aac", "audio.m4a")
    picture = ("-f", "lavfi", "-i", "color=red:size=64x64", "-frames:v", "1", "cover.jpg")
    for sound_or_image in (noise, picture):
        subprocess.run(["ffmpeg", "-v", "error", *sound_or_image], cwd=directory, check=True)
    return directory


@pytest.fixture(autouse=True)
def internet(files: Path, monkeypatch: pytest.MonkeyPatch) -> FakeInternet:
    internet = FakeInternet(files)

    def send(self: HTTPAdapter, request: PreparedRequest, **options: Any) -> Response:
        return internet.answer(request)

    monkeypatch.setattr(HTTPAdapter, "send", send)
    return internet


@pytest.fixture
def browser_json(tmp_path_factory: pytest.TempPathFactory) -> Path:
    file = tmp_path_factory.mktemp("login") / "browser.json"
    file.write_text(json.dumps(BROWSER_JSON))
    return file


@pytest.fixture
def logged_in_downloads(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Has yt-dlp find the audio of any video. Tells for each whether it was logged in."""
    logged_in = []

    def extract(self: YoutubeIE, url: str) -> dict[str, Any]:
        self._download_webpage(url, "id")
        logged_in.append(self.is_authenticated)
        audio_url = "https://rr1.googlevideo.com/videoplayback"
        audio = {"url": audio_url, "ext": "m4a", "acodec": "mp4a.40.2", "vcodec": "none"}
        return {"id": "id", "title": "Sientela", **audio}

    monkeypatch.setattr(YoutubeIE, "_real_extract", extract)
    return logged_in


def nextrack(login: Path, output: Path, *options: str) -> int:
    return main([URL, "--auth", str(login), "-o", str(output), *options])


def test_private_playlist_is_read_and_downloaded_with_the_login(
    browser_json: Path, tmp_path: Path, internet: FakeInternet, logged_in_downloads: list[bool]
) -> None:
    exit_code = nextrack(browser_json, tmp_path, "--no-extended-search")

    assert exit_code == 0
    assert [file.name for file in tmp_path.iterdir()] == [SONG]
    assert logged_in_downloads == [True]
    assert internet.hosts_that_got_the_login() == {"music.youtube.com", "www.youtube.com"}
    # The audio and the Cover come from elsewhere.
    assert {host for host in internet.hosts() if not is_youtube(host)} == {
        "rr1.googlevideo.com",
        "yt3.googleusercontent.com",
    }


def test_playlist_is_only_read_even_with_a_login(
    browser_json: Path, tmp_path: Path, internet: FakeInternet, logged_in_downloads: list[bool]
) -> None:
    before = browser_json.read_bytes()

    nextrack(browser_json, tmp_path, "--no-extended-search")

    # Whatever changes something, such as browse/edit_playlist, has an address of its own.
    sent = {urlsplit(request.url or "").path for request in internet.requests if request.body}
    assert sent == {"/youtubei/v1/browse"}
    assert browser_json.read_bytes() == before


def test_search_for_extended_mixes_does_not_use_the_login(
    browser_json: Path, tmp_path: Path, internet: FakeInternet, logged_in_downloads: list[bool]
) -> None:
    # Otherwise it could end up in the search history of the account.
    nextrack(browser_json, tmp_path)

    asked = [request for request in internet.requests if request.body]
    with_login = [str(request.body) for request in asked if "secret" in str(request.headers)]
    assert len(with_login) == 1 < len(asked)
    assert "PLprivate" in with_login[0]


def test_youtube_lists_the_videos_of_a_private_playlist_with_the_login(
    browser_json: Path, internet: FakeInternet
) -> None:
    with pytest.raises(PlaylistUnreadable):
        YouTube(read_login(browser_json)).list_videos("PLprivate")

    assert internet.hosts_that_got_the_login() == {"www.youtube.com"}


@pytest.mark.parametrize("host", ["music.youtube.com", "www.youtube.com"])
def test_login_does_not_follow_a_redirect_to_another_site(
    host: str,
    browser_json: Path,
    tmp_path: Path,
    internet: FakeInternet,
    logged_in_downloads: list[bool],
) -> None:
    internet.redirects[host] = "https://consent.example.com/"

    nextrack(browser_json, tmp_path, "--no-extended-search")

    assert "consent.example.com" in internet.hosts()
    assert all(map(is_youtube, internet.hosts_that_got_the_login()))


def test_nothing_is_sent_along_without_a_login(
    tmp_path: Path, internet: FakeInternet, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main([URL, "-o", str(tmp_path)])

    assert exit_code == 1
    assert "--auth" in capsys.readouterr().err
    assert internet.hosts_that_got_the_login() == set()


def test_message_about_a_playlist_that_is_missing_mentions_the_login(
    browser_json: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    expired = {**BROWSER_JSON, "cookie": COOKIES.replace("secret1", "expired")}
    browser_json.write_text(json.dumps(expired))

    exit_code = nextrack(browser_json, tmp_path)

    errors = capsys.readouterr().err
    assert exit_code == 1
    assert "may also have expired" in errors
    assert "public or unlisted" not in errors


OAUTH_JSON = {"access_token": "secret5", "refresh_token": "secret6", "token_type": "Bearer"}


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("", id="empty"),
        pytest.param("cookie: secret", id="raw headers"),
        pytest.param('["secret"]', id="no object"),
        pytest.param(b"\xffsecret", id="not UTF-8"),
        pytest.param(json.dumps(OAUTH_JSON), id="oauth.json"),
        pytest.param(json.dumps({**BROWSER_JSON, "authorization": "Bearer secret"}), id="token"),
        pytest.param(json.dumps({**BROWSER_JSON, "cookie": None}), id="cookie is no text"),
        pytest.param(json.dumps({**BROWSER_JSON, "cookie": "SID=secret"}), id="not logged in"),
        # Otherwise the header would be part of the error message.
        pytest.param(json.dumps({**BROWSER_JSON, "cookie": f"{COOKIES}\n"}), id="line break"),
        pytest.param(json.dumps({**BROWSER_JSON, "cookie": f" {COOKIES}"}), id="leading space"),
    ],
)
def test_unusable_login_gives_a_clear_message_without_its_content(
    content: str | bytes,
    browser_json: Path,
    tmp_path: Path,
    internet: FakeInternet,
    capsys: pytest.CaptureFixture[str],
) -> None:
    browser_json.write_bytes(content if isinstance(content, bytes) else content.encode())

    exit_code = nextrack(browser_json, tmp_path)

    errors = capsys.readouterr().err
    assert exit_code == 1
    assert f"{browser_json} is not a browser.json with a login" in errors
    assert "secret" not in errors
    assert internet.requests == []


def test_login_that_cannot_be_read_gives_a_clear_message(
    tmp_path: Path, internet: FakeInternet, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "browser.json"

    exit_code = nextrack(missing, tmp_path)

    assert exit_code == 1
    assert f"Cannot read {missing}: No such file or directory" in capsys.readouterr().err
    assert internet.requests == []


def test_missing_network_gives_a_clear_message_with_a_login(
    browser_json: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def send(self: HTTPAdapter, request: PreparedRequest, **options: Any) -> Response:
        raise ConnectionError("no network")

    monkeypatch.setattr(HTTPAdapter, "send", send)
    # Without the ID of the visitor, ytmusicapi asks for one right at the start.
    headers = {name: value for name, value in BROWSER_JSON.items() if name != "x-goog-visitor-id"}
    browser_json.write_text(json.dumps(headers))

    exit_code = nextrack(browser_json, tmp_path)

    assert exit_code == 1
    assert "Could not read the Playlist: no network" in capsys.readouterr().err


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({name.title(): value for name, value in BROWSER_JSON.items()}, id="case"),
        pytest.param({**BROWSER_JSON, "cookie": f"{COOKIES}; other=\u2026"}, id="not ASCII"),
    ],
)
def test_everything_that_ytmusicapi_takes_works_for_downloads_as_well(
    headers: dict[str, str], browser_json: Path, tmp_path: Path, logged_in_downloads: list[bool]
) -> None:
    browser_json.write_text(json.dumps(headers))

    exit_code = nextrack(browser_json, tmp_path, "--no-extended-search")

    assert exit_code == 0
    assert logged_in_downloads == [True]


def test_login_that_only_works_for_reading_the_playlist_is_mentioned(
    browser_json: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # yt-dlp takes this as not being logged in.
    headers = {**BROWSER_JSON, "cookie": COOKIES.replace("LOGIN_INFO", "OTHER")}
    browser_json.write_text(json.dumps(headers))

    nextrack(browser_json, tmp_path)

    assert "Warning: " in (errors := capsys.readouterr().err)
    assert "LOGIN_INFO" in errors
    assert "secret" not in errors


def test_expired_login_is_mentioned_once(
    browser_json: Path,
    tmp_path: Path,
    internet: FakeInternet,
    logged_in_downloads: list[bool],
    capsys: pytest.CaptureFixture[str],
) -> None:
    internet.login_expired = True
    youtube = YouTube(read_login(browser_json))

    for title in ("Sientela", "Somebody"):
        youtube.fetch(Track("cS-kmwDhBAQ", title, ("FISHER",)), AudioSettings(), tmp_path)

    errors = capsys.readouterr().err
    assert logged_in_downloads == [False, False]
    assert errors.count("Warning: ") == 1
    assert "browser.json" in errors
