"""Talking to the user in the terminal."""

import os
import sys
from contextlib import suppress

from yt_dlp.utils import supports_terminal_sequences, windows_enable_vt_mode


def someone_can_answer() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def print_error(message: str) -> None:
    # Otherwise the two come in the wrong order if both go to the same file.
    sys.stdout.flush()
    print(message, file=sys.stderr, flush=True)


def os_reason(error: OSError) -> str:
    # The text of the exception itself is in the language of the system on Windows.
    return os.strerror(error.errno) if error.errno else str(error)


def highlighted(text: str) -> str:
    """The text in green, if the output goes to a terminal that shows colors."""
    return f"\033[32m{text}\033[0m" if _shows_colors() else text


def _shows_colors() -> bool:
    # See https://no-color.org.
    if os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return False
    if os.name == "nt":
        # The classic Windows console only shows colors if asked to. Without a console this fails.
        with suppress(Exception):
            windows_enable_vt_mode()
    return bool(supports_terminal_sequences(sys.stdout))


_PROGRESS_WIDTH = 30


def show_progress(text: str) -> None:
    """Show the text until clear_progress(), if someone is watching."""
    if sys.stdout.isatty():
        print(f"\r{text:{_PROGRESS_WIDTH}}", end="", flush=True)


def clear_progress() -> None:
    if sys.stdout.isatty():
        print(f"\r{'':{_PROGRESS_WIDTH}}\r", end="", flush=True)
