"""The text of a note: Markdown, normalized on a write and stripped for the graph."""

import html
import re
from collections.abc import Iterator
from typing import Final, NamedTuple


_LINE: Final = re.compile(r"[^\n]*+\n|[^\n]++")
# A fence may stand in a quote or in a list item.
_FENCE: Final = re.compile(
    r"(?:[ \t>]|(?:[-+*]|[0-9]{1,9}[.)])[ \t])*+(?P<marker>`{3,}+|~{3,}+)(?P<rest>.*+)",
)

# A run of backticks is closed by a run of the same length in the same paragraph:
# not after a blank line, a list marker, a heading or a table row.
_CODE_SPAN: Final[str] = r"""
    \\[\\`]
    |(?<!`)(?P<ticks>`++)
     (?P<code>(?:(?!\n[ \t\r>]*+(?:\n|[-+*|]|\#|[0-9]{1,9}[.)])).)+?)
     (?<!`)(?P=ticks)(?!`)
"""
_REPEATED_SPACES: Final = re.compile(
    rf"{_CODE_SPAN}|(?P<indent>^[ \t>]++)|(?P<spaces>(?<=\S)[ ]{{2,}}+)",
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)
_MARKUP: Final = re.compile(
    rf"""
    {_CODE_SPAN}
    |\\(?P<escaped>[!-/:-@\[-`{{-~])
    |!?\[(?P<label>[^\[\]\n]*+)\]\((?:[^()\s]|\([^()\s]*+\))*+(?:[ ]"[^"\n]*+")?+\)
    |(?P<url>https?://[^\s*<>()\[\]]++)
    |</?su[bp]>
    |^[ ]{{0,3}}\#{{1,6}}[ \t]++
    |^[ \t]*+(?:>[ ]?)++
    |(?P<entity>&\#?[0-9a-z]{{1,31}};)
    |(?<![\w*])\*{{1,3}}+(?=\S)|(?<=[^\s*])\*{{1,3}}+(?!\w)
    |(?<!\w)_{{1,3}}+(?=\S)|(?<=[^\s_])_{{1,3}}+(?!\w)
    |(?<![\w~])~~(?=\S)|(?<=[^\s~])~~(?!\w)
    """,
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)


class _Chunk(NamedTuple):
    text: str
    is_code: bool = False
    is_fence: bool = False


def _split_fenced_code(content: str) -> Iterator[_Chunk]:
    """Split into the lines of the fenced blocks and the text between the blocks.

    A block without a closing fence lasts to the end.
    """
    fence = ""
    text: list[str] = []
    for line in _LINE.findall(content):
        match = _FENCE.match(line)
        marker = ""
        rest = ""
        if match:
            marker, rest = match["marker"], match["rest"]

        if fence:
            is_closing = marker.startswith(fence) and not rest.strip()
            yield _Chunk(line, is_code=True, is_fence=is_closing)
            if is_closing:
                fence = ""
        elif marker and not (marker.startswith("`") and "`" in rest):
            yield _Chunk("".join(text))
            text = []
            fence = marker
            yield _Chunk(line, is_code=True, is_fence=True)
        else:
            text.append(line)
    yield _Chunk("".join(text))


def _collapse(match: re.Match[str]) -> str:
    if match["spaces"]:
        return " "
    return match[0]


def _capitalize(content: str) -> str:
    upper = content[:1].upper()
    # "ß" becomes "SS": the content must not get longer than the limit let in.
    if len(upper) != 1:
        return content
    return f"{upper}{content[1:]}"


def normalize_content(content: str) -> str:
    """Capitalize the first letter and collapse repeated spaces.

    Code and the indentation of the lines stay as they are.
    """
    parts = []
    for chunk in _split_fenced_code(content):
        if chunk.is_code:
            parts.append(chunk.text)
        else:
            parts.append(_REPEATED_SPACES.sub(_collapse, chunk.text))
    return _capitalize("".join(parts))


def _unmark(match: re.Match[str]) -> str:
    if match["label"] is not None:
        return _MARKUP.sub(_unmark, match["label"])
    if match["ticks"]:
        return match["code"]
    if match[0] in {"\\\\", "\\`"}:
        return match[0][1]
    if match["entity"]:
        return html.unescape(match["entity"])
    return match["escaped"] or match["url"] or ""


def plain_text(content: str) -> str:
    """Drop the usual markup of Markdown; what is inside the code stays."""
    parts = []
    for chunk in _split_fenced_code(content):
        if chunk.is_fence:
            continue
        if chunk.is_code:
            parts.append(chunk.text)
        else:
            parts.append(_MARKUP.sub(_unmark, chunk.text))
    return "".join(parts).strip()
