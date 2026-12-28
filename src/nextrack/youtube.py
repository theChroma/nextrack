"""YouTube, accessed through yt-dlp."""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from http.cookiejar import Cookie
from pathlib import Path
from typing import Any

from deno import find_deno_bin
from yt_dlp import YoutubeDL
from yt_dlp.networking.exceptions import RequestError
from yt_dlp.utils import DownloadError, ExtractorError, bug_reports_message

from nextrack.audio import Audio, AudioSettings, DownloadFailed, VideoUnplayable
from nextrack.conversion import finish_audio
from nextrack.loggers import DownloadWarnings, Silence
from nextrack.login import Login
from nextrack.playlist import PlaylistUnreadable, Track, Video

_BEST = "bestaudio/best"

# Audio that can be copied into the format is better than any that has to be re-encoded.
_COPYABLE = {
    "aac": "bestaudio[acodec^=mp4a]",
    "m4a": "bestaudio[acodec^=mp4a]",
    "opus": "bestaudio[acodec=opus]",
    "vorbis": "bestaudio[acodec=vorbis]",
}


class YouTube:
    """An AudioSource and VideoListing that uses yt-dlp, with the login if there is one."""

    def __init__(self, login: Login | None = None) -> None:
        self._login = login
        self._logger = DownloadWarnings()

    def list_videos(self, playlist_id: str) -> list[Video]:
        options = {"extract_flat": True, "logger": Silence(), "color": "never"}
        try:
            with self._open(options) as ytdl:
                info = ytdl.extract_info(
                    f"https://www.youtube.com/playlist?list={playlist_id}", download=False
                )
                entries = list(info["entries"])
        except DownloadError as error:
            raise PlaylistUnreadable(f"Could not read the Playlist: {_reason(error)}") from error
        return [Video(entry["id"], entry["title"], entry.get("channel")) for entry in entries]

    def best_format(self, video_id: str) -> str:
        # Silent because fetch() gives the same warnings again.
        with self._open(_options(format=_BEST, logger=Silence())) as ytdl:
            codec = _extract(ytdl, video_id, download=False).get("acodec") or ""
        return codec if codec in ("opus", "vorbis") else "m4a"

    def fetch(self, track: Track, settings: AudioSettings, directory: Path) -> Audio:
        """Shows the progress if someone is watching."""
        assert track.video_id is not None
        options = _options(
            format="/".join(filter(None, (_COPYABLE.get(settings.format), _BEST))),
            paths={"home": str(directory)},
            outtmpl="%(id)s.%(ext)s",
            writethumbnail=settings.embed_thumbnail and not track.cover_url,
            progress_hooks=[_show_progress] if sys.stdout.isatty() else [],
            logger=self._logger,
        )
        with self._open(options) as ytdl:
            info = _extract(ytdl, track.video_id, download=True)
            cover = None
            if settings.embed_thumbnail:
                cover = _album_cover(ytdl, track, directory) or _video_image(info)
        # Without an album it would be the year in which the video premiered.
        if track.album and track.year is None:
            track = replace(track, year=info.get("release_year"))
        return finish_audio(
            Path(info["requested_downloads"][0]["filepath"]), track, settings, cover
        )

    @contextmanager
    def _open(self, options: dict[str, Any]) -> Iterator[YoutubeDL]:
        with YoutubeDL(options) as ytdl:
            if self._login:
                for name, value in self._login.cookies.items():
                    ytdl.cookiejar.set_cookie(_youtube_cookie(name, value))
            yield ytdl


def _youtube_cookie(name: str, value: str) -> Cookie:
    """A cookie that is only sent to YouTube, and only encrypted."""
    return Cookie(
        version=0,
        name=name,
        value=value,
        port=None,
        port_specified=False,
        domain=".youtube.com",
        domain_specified=True,
        domain_initial_dot=True,
        path="/",
        path_specified=True,
        secure=True,
        expires=None,
        discard=True,
        comment=None,
        comment_url=None,
        rest={},
    )


def _options(**options: Any) -> dict[str, Any]:
    return {
        # Installed along with nextrack, but not on the PATH.
        "js_runtimes": {"deno": {"path": find_deno_bin()}},
        # The defaults of the yt-dlp command. As a library it would not retry at all.
        "retries": 10,
        "fragment_retries": 10,
        "color": "never",
        **options,
    }


def _extract(ytdl: YoutubeDL, video_id: str, *, download: bool) -> dict[str, Any]:
    try:
        url = f"https://www.youtube.com/watch?v={video_id}"
        return dict(ytdl.extract_info(url, download=download))
    except DownloadError as error:
        kind = VideoUnplayable if _is_about_the_video(error) else DownloadFailed
        raise kind(_reason(error)) from error
    except Exception as error:
        # yt-dlp passes on whatever else goes wrong, for example if YouTube changed something.
        raise DownloadFailed(f"yt-dlp failed: {error!r}") from error


# Parts of the reasons that yt-dlp gives in the same way as "Video unavailable".
_NOT_ABOUT_THE_VIDEO = ("not a bot", "captcha", "try again later", "Requested format")


def _is_about_the_video(error: DownloadError) -> bool:
    """Whether YouTube does not play the video, rather than anything else going wrong."""
    # If the network is to blame, this is the network error instead. An unexpected error means
    # that yt-dlp did not understand the answer.
    cause = error.exc_info[1] if error.exc_info else None
    return (
        isinstance(cause, ExtractorError)
        and cause.expected
        and not any(part in str(cause) for part in _NOT_ABOUT_THE_VIDEO)
    )


def _album_cover(ytdl: YoutubeDL, track: Track, directory: Path) -> Path | None:
    if track.cover_url is None:
        return None
    file = directory / "cover.jpg"
    try:
        file.write_bytes(ytdl.urlopen(track.cover_url).read())
    except RequestError as error:
        print(f"Warning: No cover for {track.label}: {error}", file=sys.stderr)
        return None
    return file


def _video_image(info: dict[str, Any]) -> Path | None:
    """The image of the video that yt-dlp saved, if any."""
    files = [image["filepath"] for image in info.get("thumbnails") or () if "filepath" in image]
    return Path(files[-1]) if files else None


def _reason(error: DownloadError) -> str:
    # yt-dlp asks to update it and to report a bug, but it was installed along with nextrack.
    return str(error).removeprefix("ERROR: ").removesuffix(bug_reports_message())


def _show_progress(progress: dict[str, Any]) -> None:
    total = progress.get("total_bytes") or progress.get("total_bytes_estimate")
    if progress["status"] == "finished":
        print("\r      \r", end="", flush=True)
    elif progress["status"] == "downloading" and total:
        print(f"\r{progress['downloaded_bytes'] / total:6.0%}", end="", flush=True)
