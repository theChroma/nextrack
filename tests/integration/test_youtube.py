"""What nextrack makes of yt-dlp's errors, with the real yt-dlp but without a network."""

from pathlib import Path

import pytest
from yt_dlp.extractor.youtube import YoutubeIE
from yt_dlp.utils import ExtractorError

from nextrack.audio import AudioSettings, DownloadFailed, VideoUnplayable
from nextrack.playlist import Track
from nextrack.youtube import YouTube


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
        monkeypatch.setenv(name.upper(), "http://127.0.0.1:9")
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)


def test_missing_network_is_no_reason_to_call_a_video_unplayable(tmp_path: Path) -> None:
    track = Track("cS-kmwDhBAQ", "Somebody", ("FISHER",))

    with pytest.raises(DownloadFailed) as failure:
        YouTube().fetch(track, AudioSettings(), tmp_path)

    assert not isinstance(failure.value, VideoUnplayable)


def test_reason_does_not_ask_to_report_a_bug_to_yt_dlp_or_to_update_it() -> None:
    with pytest.raises(DownloadFailed, match="Unable to download") as failure:
        YouTube().best_format("cS-kmwDhBAQ")

    assert "yt-dlp" not in str(failure.value)


def failing_with(error: Exception, monkeypatch: pytest.MonkeyPatch) -> DownloadFailed:
    """What becomes of an error that yt-dlp comes across while it looks at the video."""

    def extract(self: YoutubeIE, url: str) -> None:
        raise error

    monkeypatch.setattr(YoutubeIE, "_real_extract", extract)
    with pytest.raises(DownloadFailed) as failure:
        YouTube().best_format("cS-kmwDhBAQ")
    return failure.value


@pytest.mark.parametrize(
    "reason",
    [
        "Video unavailable",
        "Private video. Sign in if you've been granted access to this video",
        "This video has been removed by the uploader",
    ],
)
def test_video_that_youtube_does_not_play_is_unplayable(
    reason: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    failure = failing_with(ExtractorError(reason, expected=True), monkeypatch)

    assert isinstance(failure, VideoUnplayable)
    assert reason in str(failure)


# The first four are what yt-dlp makes of answers that are not about the video itself.
@pytest.mark.parametrize(
    "error",
    [
        ExtractorError("Sign in to confirm you\u2019re not a bot. Use --cookies", expected=True),
        ExtractorError(
            "Video unavailable. YouTube is requiring a captcha challenge before playback",
            expected=True,
        ),
        ExtractorError(
            "Video unavailable. This content isn't available, try again later. The current session "
            "has been rate-limited by YouTube for up to an hour.",
            expected=True,
        ),
        ExtractorError("Requested format is not available. Use --list-formats", expected=True),
        ExtractorError("Unable to extract player version"),
        TypeError("'NoneType' object is not subscriptable"),
    ],
)
def test_other_errors_say_nothing_about_the_video(
    error: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    failure = failing_with(error, monkeypatch)

    assert not isinstance(failure, VideoUnplayable)
    assert str(error).split(";")[0] in str(failure)
