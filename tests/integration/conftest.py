"""What all tests have in common that run the nextrack command."""

from pathlib import Path

import pytest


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
def no_colors(monkeypatch: pytest.MonkeyPatch) -> None:
    """Makes the output the same whatever terminal the tests run in."""
    monkeypatch.setenv("NO_COLOR", "1")
