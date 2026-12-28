"""File names as yt-dlp's own naming code produces them. No network access."""

from pathlib import Path

import pytest

from nextrack.filenames import InvalidTemplate, check_template, file_name
from nextrack.playlist import Track

TRACK = Track("cS-kmwDhBAQ", "Somebody", ("FISHER", "Gotye"), album="Somebody (2024)", year=2024)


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
    assert file_name(Track("id", title, artists), "m4a") == expected


@pytest.mark.parametrize("forbidden", list('<>:"/\\|?*') + ["\n", "\t", "\0"])
@pytest.mark.parametrize("template", [None, "%(artist)s - %(title)s.%(ext)s"])
def test_characters_forbidden_on_windows_are_replaced(template: str | None, forbidden: str) -> None:
    name = file_name(Track("id", f"a{forbidden}b", (f"c{forbidden}d",)), "m4a", template)

    assert forbidden not in name
    assert name.startswith("c") and name.endswith("b.m4a")


@pytest.mark.parametrize("extension", ["m4a", "flac"])
def test_overlong_name_is_shortened_to_what_file_systems_allow(extension: str) -> None:
    name = file_name(Track("id", "日" * 100, ("本" * 50,)), extension)

    assert len(name.encode()) <= 255
    assert name.startswith("本") and name.endswith(f"日.{extension}")


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("%(title)s.%(ext)s", "Somebody.mp3"),
        ("%(artist)s - %(title)s.%(ext)s", "FISHER, Gotye - Somebody.mp3"),
        ("%(artists.0)s/%(title)s [%(id)s].%(ext)s", "FISHER/Somebody [cS-kmwDhBAQ].mp3"),
        ("%(release_year)s/%(album)s/%(title)s.%(ext)s", "2024/Somebody (2024)/Somebody.mp3"),
        ("%(title).4s %(release_year+1)d.%(ext)s", "Some 2025.mp3"),
        ("%(uploader)s %(name)s %(track)s.%(ext)s", "NA NA NA.mp3"),
        ("%(uploader|Unknown)s.%(ext)s", "Unknown.mp3"),
    ],
)
def test_custom_template_follows_yt_dlps_syntax(template: str, expected: str) -> None:
    assert Path(file_name(TRACK, "mp3", template)) == Path(expected)


@pytest.mark.parametrize(
    ("template", "expected"),
    [("%(title)s", "Somebody.mp3"), ("a.b/%(title)s.x", "a.b/Somebody.x.mp3")],
)
def test_extension_is_added_to_a_template_without_one(template: str, expected: str) -> None:
    assert Path(file_name(TRACK, "mp3", template)) == Path(expected)


def test_forbidden_characters_in_the_template_itself_are_replaced() -> None:
    name = file_name(TRACK, "mp3", 'what?/"%(title)s".%(ext)s')

    assert not set('?"') & set(name)
    assert Path(name).parent != Path(".")


@pytest.mark.parametrize("dots", [".", ".."])
def test_track_details_never_lead_to_another_directory(dots: str) -> None:
    track = Track("id", "Somebody", (dots,), album=dots)

    name = file_name(track, "mp3", "%(album)s/%(artists.0)s/%(artist)s/%(title)s.%(ext)s")

    assert Path(name) == Path("_/_/_/Somebody.mp3")


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("%(artist).2s/%(title)s", "_/Somebody.mp3"),
        ("%(artist).1s/%(title)s", "_/Somebody.mp3"),
        ("%(title)s/%(artist.0:2)s/%(id)s", "Somebody/_/id.mp3"),
        ("%(album|)s/%(title)s", "Somebody.mp3"),
        ("%(title)s/%(album|)s/%(id)s", "Somebody/id.mp3"),
    ],
)
def test_shortened_or_empty_details_never_lead_to_another_directory(
    template: str, expected: str
) -> None:
    track = Track("id", "Somebody", ("...And You Will Know Us by the Trail of Dead",))

    assert Path(file_name(track, "mp3", template)) == Path(expected)


@pytest.mark.parametrize("directory", ["..", "../..", "/music", "../music"])
def test_template_itself_may_lead_to_another_directory(directory: str) -> None:
    name = file_name(TRACK, "mp3", f"{directory}/%(title)s.%(ext)s")

    assert Path(name) == Path(directory, "Somebody.mp3")


def test_details_a_track_lacks_come_out_as_na() -> None:
    track = Track("id", "Somebody", ())

    name = file_name(track, "mp3", "%(artist)s %(album)s %(release_year)s.%(ext)s")

    assert name == "NA NA NA.mp3"


def test_template_that_comes_out_empty_still_gives_a_name() -> None:
    assert file_name(Track("id", "Somebody", ()), "mp3", "%(album|)s") == "_.mp3"


@pytest.mark.parametrize("template", ["%(title)", "%(title", "%(title)z", "", " "])
def test_broken_template_is_rejected(template: str) -> None:
    with pytest.raises(InvalidTemplate):
        check_template(template)


@pytest.mark.parametrize("template", ["%(title)s", "100%", "%(artists)l/%(title).20B.%(ext)s"])
def test_working_template_is_accepted(template: str) -> None:
    check_template(template)
