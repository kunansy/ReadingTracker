import re
from urllib.parse import quote, urlencode

import pytest
from hypothesis import assume, given, strategies as st
from pydantic import HttpUrl

from tracker.materials import links


KNOWN_HOSTS = sorted(
    links.HABR_HOSTS | links.YOUTUBE_WATCH_HOSTS | links.YOUTUBE_SHORT_HOSTS,
)
known_segments = st.sampled_from(
    [
        "watch",
        "playlist",
        "ru",
        "en",
        "articles",
        "post",
        "amp",
        "publications",
        "company",
        "companies",
        "blog",
        "12345",
        "",
    ],
)
video_ids = st.from_regex(r"[A-Za-z0-9_-]{1,11}", fullmatch=True)
article_paths = st.builds(
    "{}{}/{}{}".format,
    st.sampled_from(["", "ru/", "en/"]),
    st.sampled_from(["articles", "post", "amp/publications", "company/a/blog"]),
    st.integers(min_value=0),
    st.sampled_from(["", "/", "/comments/"]),
)
paths = article_paths | st.lists(
    known_segments | video_ids | st.text(max_size=5), max_size=6
).map("/".join)
queries = st.lists(
    st.tuples(
        st.sampled_from(["v", "list", "t"]) | st.text(max_size=3),
        video_ids | st.text(max_size=8),
    ),
    max_size=3,
)


@st.composite
def urls(draw) -> HttpUrl:
    scheme = draw(st.sampled_from(["http", "https"]))
    host = draw(st.sampled_from([*KNOWN_HOSTS, "example.com"]))
    path = draw(paths.map(quote) | paths.filter(lambda path: not set(path) & set("?#")))
    query = urlencode(draw(queries))
    fragment = quote(draw(st.text(max_size=5)))
    return HttpUrl(f"{scheme}://{host}/{path}?{query}#{fragment}")


def _assert_stays_as_it_is(link: HttpUrl) -> None:
    canonical = links.canonical_link(link)

    assert links.canonical_link(HttpUrl(canonical)) == canonical


@given(urls())
def test_the_canonical_link_stays_as_it_is(link):
    video_id = links.youtube_video_id(link)
    # the characters of the ids YouTube gives; the others are in the test below
    assume(video_id is None or re.fullmatch(r"[A-Za-z0-9_-]+", video_id))

    _assert_stays_as_it_is(link)


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="BUG: youtube_link does not encode the id, and youtu.be ids are not decoded",
)
@pytest.mark.parametrize(
    "link",
    ["https://youtu.be/%2C", "https://youtube.com/watch?v=a%26b"],
    ids=["short", "watch"],
)
def test_the_canonical_link_of_an_encoded_video_id_stays_as_it_is(link):
    _assert_stays_as_it_is(HttpUrl(link))
