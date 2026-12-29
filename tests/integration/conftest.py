"""What all tests have in common that run the nextrack command."""

from collections.abc import Generator
from pathlib import Path

import pytest

from nextrack.audio import DownloadFailed


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None, object, object]:
    """Skips a live test if YouTube blocks the computer, which says nothing about nextrack."""
    try:
        return (yield)
    except DownloadFailed as error:
        if item.get_closest_marker("live") and "not a bot" in str(error):
            pytest.skip("YouTube blocks this computer: it asks for a login to rule out a bot")
        raise


@pytest.fixture(autouse=True)
def cache_directory(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Keeps the tests away from the search results that nextrack remembers for the user."""
    directory = tmp_path_factory.mktemp("cache")
    monkeypatch.setenv("XDG_CACHE_HOME", str(directory))
    monkeypatch.setenv("LOCALAPPDATA", str(directory))
    return directory


@pytest.fixture(autouse=True)
def plain_output(monkeypatch: pytest.MonkeyPatch) -> None:
    """Makes the output the same whatever terminal the tests run in: no colors and no links."""
    monkeypatch.setenv("TERM", "dumb")
