"""Remembering search results from one run to the next."""

import json
import os
import sqlite3
import time
from collections.abc import Callable
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any

from nextrack.playlist import Track
from nextrack.terminal import clear_progress, os_reason, print_error

_LIFETIME = 7 * 24 * 60 * 60

# Part of what is looked up, so that an update of nextrack that changes the form of a track does
# not come across results in the old one.
_FORM = ",".join(field.name for field in fields(Track))


class RememberedSearches:
    """A SearchMemory that keeps the results in a file for 7 days.

    With refresh, it only replaces the results that are there already. If the file cannot be used,
    it says so once, and every search is made anew.
    """

    def __init__(self, file: Path, *, refresh: bool) -> None:
        self._file = file
        self._refresh = refresh
        self._database: sqlite3.Connection | None = None
        self._is_usable = True

    def results(self, search: str, find: Callable[[], tuple[Track, ...]]) -> tuple[Track, ...]:
        # SQLite does not take every string: titles may contain half a character.
        search = ascii(search)
        if not self._refresh:
            rows = self._execute(
                "SELECT results FROM searches WHERE search = ? AND form = ?", search, _FORM
            )
            if rows:
                return tuple(map(_track_from_json, json.loads(rows[0][0])))
        results = find()
        self._execute(
            "REPLACE INTO searches (search, form, found_at, results) VALUES (?, ?, ?, ?)",
            search,
            _FORM,
            time.time(),
            json.dumps(list(map(asdict, results))),
        )
        return results

    def close(self) -> None:
        if self._database:
            self._database.close()

    def _execute(self, statement: str, *values: str | float) -> list[tuple[str]]:
        if not self._is_usable:
            return []
        try:
            # Not opened earlier, so that a run without a search leaves the file alone.
            if self._database is None:
                self._open()
            assert self._database is not None
            return self._database.execute(statement, values).fetchall()
        except (OSError, sqlite3.Error) as error:
            self._is_usable = False
            reason = os_reason(error) if isinstance(error, OSError) else error
            clear_progress()
            print_error(f"Warning: Search results are not remembered in {self._file}: {reason}")
            return []

    def _open(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._database = sqlite3.connect(self._file, isolation_level=None)
        # Before looking at the clock, so that no other nextrack can save anything in between,
        # which would look as if it came from the future.
        self._database.execute("BEGIN IMMEDIATE")
        self._database.execute(
            "CREATE TABLE IF NOT EXISTS searches "
            "(search TEXT, form TEXT, found_at REAL, results TEXT, PRIMARY KEY (search, form))"
        )
        # Results from the future come from a clock that was wrong.
        now = time.time()
        self._database.execute(
            "DELETE FROM searches WHERE found_at NOT BETWEEN ? AND ?", (now - _LIFETIME, now)
        )
        self._database.execute("COMMIT")


def _track_from_json(track: dict[str, Any]) -> Track:
    return Track(**{**track, "artists": tuple(track["artists"])})


def cache_directory() -> Path:
    """Where nextrack keeps files of this user that it can do without."""
    parent = Path(os.environ.get("LOCALAPPDATA" if os.name == "nt" else "XDG_CACHE_HOME") or "")
    return (parent if parent.is_absolute() else Path.home() / ".cache") / "nextrack"
