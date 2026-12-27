import re

from pydantic import HttpUrl


HABR_HOSTS = frozenset({"habr.com", "habr.ru", "www.habr.com", "www.habr.ru"})
YOUTUBE_WATCH_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com"})
YOUTUBE_SHORT_HOSTS = frozenset({"youtu.be", "www.youtu.be"})

# Habr serves an article by its id under each of these paths
_HABR_ARTICLE_PATH = re.compile(
    r"/(?:(?P<language>ru|en)/)?"
    r"(?:articles|post|amp/publications|compan(?:y|ies)/[^/]+/(?:articles|blog))"
    r"/(?P<article_id>[0-9]+)(?:/.*)?",
)
_HABR_DEFAULT_LANGUAGE = "ru"
# Any other text is no id: put into a link unencoded, it would change on the next reading.
_YOUTUBE_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]+")


def youtube_video_id(link: HttpUrl) -> str | None:
    """Get the id of the video a YouTube link points to; None when it is no video link."""
    if link.host in YOUTUBE_WATCH_HOSTS and link.path == "/watch":
        video_id = dict(link.query_params()).get("v", "")
    elif link.host in YOUTUBE_SHORT_HOSTS:
        video_id = (link.path or "").strip("/").split("/")[0]
    else:
        return None
    if _YOUTUBE_VIDEO_ID.fullmatch(video_id) is None:
        return None
    return video_id


def youtube_link(video_id: str) -> HttpUrl:
    return HttpUrl.build(
        scheme="https",
        host="youtube.com",
        path="watch",
        query=f"v={video_id}",
    )


def habr_page_url(link: HttpUrl) -> str:
    """Get the address to load: only the path is taken from the link."""
    return f"https://habr.com{link.path or '/'}"


def _habr_article_link(link: HttpUrl) -> str | None:
    if link.host not in HABR_HOSTS:
        return None
    match = _HABR_ARTICLE_PATH.fullmatch(link.path or "")
    if match is None:
        return None
    language = match["language"] or _HABR_DEFAULT_LANGUAGE
    return f"https://habr.com/{language}/articles/{match['article_id']}/"


def canonical_link(link: HttpUrl | None) -> str | None:
    """Get the form a link is stored and compared in: one spelling per video or article.

    The migration 0014 rewrites the stored links by the same rule.
    """
    if link is None:
        return None
    video_id = youtube_video_id(link)
    if video_id is not None:
        return str(youtube_link(video_id))
    return _habr_article_link(link) or str(link)
