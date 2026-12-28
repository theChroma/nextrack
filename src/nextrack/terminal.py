"""Talking to the user in the terminal."""

import sys


def someone_can_answer() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def print_error(message: str) -> None:
    # Otherwise the two come in the wrong order if both go to the same file.
    sys.stdout.flush()
    print(message, file=sys.stderr, flush=True)


_PROGRESS_WIDTH = 30


def show_progress(text: str) -> None:
    """Show the text until clear_progress(), if someone is watching."""
    if sys.stdout.isatty():
        print(f"\r{text:{_PROGRESS_WIDTH}}", end="", flush=True)


def clear_progress() -> None:
    if sys.stdout.isatty():
        print(f"\r{'':{_PROGRESS_WIDTH}}\r", end="", flush=True)
