"""File names as yt-dlp's own naming code produces them. No network access."""

import pytest

from nextrack.filenames import file_name
from nextrack.playlist import Track


@pytest.mark.parametrize(
    ("artists", "title", "expected"),
    [
        (("MD Dj",), "Jesce Sole", "MD Dj - Jesce Sole.m4a"),
        (("FISHER", "Gotye", "Chris Lake"), "Somebody", "FISHER, Gotye, Chris Lake - Somebody.m4a"),
        (("Björk",), "Jóga 日本", "Björk - Jóga 日本.m4a"),
        (("A",), "100% %(id)s $HOME", "A - 100% %(id)s $HOME.m4a"),
        (("A",), "Wait...", "A - Wait....m4a"),
    ],
)
def test_file_is_named_after_artists_and_title(
    artists: tuple[str, ...], title: str, expected: str
) -> None:
    assert file_name(Track("id", title, artists)) == expected


@pytest.mark.parametrize("forbidden", list('<>:"/\\|?*') + ["\n", "\t", "\0"])
def test_characters_forbidden_on_windows_are_replaced(forbidden: str) -> None:
    name = file_name(Track("id", f"a{forbidden}b", (f"c{forbidden}d",)))

    assert forbidden not in name
    assert name.startswith("c") and name.endswith("b.m4a")


def test_overlong_name_is_shortened_to_what_file_systems_allow() -> None:
    name = file_name(Track("id", "日" * 100, ("本" * 50,)))

    assert len(name.encode()) <= 255
    assert name.startswith("本") and name.endswith("日.m4a")
