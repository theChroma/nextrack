"""What nextrack makes of yt-dlp's errors, with the real yt-dlp but without a network."""

from pathlib import Path

import pytest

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
