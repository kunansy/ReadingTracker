import pytest
from pydantic import HttpUrl

from tests.link_cases import CANONICAL_LINK_CASES
from tracker.materials import links


@pytest.mark.parametrize(("link", "expected"), CANONICAL_LINK_CASES)
def test_canonical_link(link, expected):
    assert links.canonical_link(HttpUrl(link)) == expected


@pytest.mark.parametrize(("link", "expected"), CANONICAL_LINK_CASES)
def test_canonical_link_is_stable(link, expected):
    assert links.canonical_link(HttpUrl(expected)) == expected


@pytest.mark.parametrize(
    ("link", "expected"),
    [
        ("http://example.com", "http://example.com/"),
        ("https://example.com/путь?q=1#frag", "https://example.com/%D0%BF%D1%83%D1%82%D1%8C?q=1#frag"),
    ],
    ids=["root-slash-added", "cyrillic-path"],
)
def test_canonical_link_returns_the_normalised_string(link, expected):
    assert links.canonical_link(HttpUrl(link)) == expected


def test_canonical_link_of_no_link_is_none():
    assert links.canonical_link(None) is None


@pytest.mark.parametrize(
    ("link", "video_id"),
    [
        ("https://www.youtube.com/watch?v=X", "X"),
        ("https://youtu.be/X", "X"),
        ("https://www.youtube.com/watch?list=X", None),
        ("https://youtu.be", None),
        ("https://youtube.com/playlist?list=PL&v=X", None),
        ("https://example.com/watch?v=X", None),
        ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/a_b-C/extra", "a_b-C"),
        ("https://youtu.be/%2C", None),
        ("https://youtu.be/a,b", None),
        ("https://youtube.com/watch?v=a%26b", None),
        ("https://youtube.com/watch?v=a%20b", None),
        ("https://youtube.com/watch?v=X%0A", None),
    ],
    ids=[
        "watch",
        "short",
        "watch-without-id",
        "short-without-id",
        "playlist",
        "other-host",
        "real-id",
        "short-with-a-tail",
        "short-encoded",
        "short-comma",
        "watch-encoded",
        "watch-space",
        "watch-trailing-newline",
    ],
)
def test_youtube_video_id(link, video_id):
    assert links.youtube_video_id(HttpUrl(link)) == video_id


def test_youtube_link_builds_the_canonical_form():
    assert str(links.youtube_link("X")) == "https://youtube.com/watch?v=X"
