"""The text of a note: Markdown, normalized on a write and stripped for the graph."""

import html
import re
from collections import defaultdict
from collections.abc import Iterator
from typing import Final, NamedTuple


_LINE: Final = re.compile(r"[^\n]*+\n|[^\n]++")
# What may stand before a block of a quote or of a list item.
_CONTAINER: Final[str] = r"(?:[ \t>]|(?:[-+*]|[0-9]{1,9}[.)])[ \t])*+"
_FENCE: Final = re.compile(rf"{_CONTAINER}(?P<marker>`{{3,}}+|~{{3,}}+)(?P<rest>.*+)")
_CLOSING_FENCE: Final = re.compile(r"[ \t>]*+(?P<marker>`{3,}+|~{3,}+)\s*+\Z")
_HEADING: Final = re.compile(rf"{_CONTAINER}\#{{1,6}}[ \t]")
_TAB_SIZE: Final[int] = 4
_MAX_FENCE_INDENT: Final[int] = 3

# A run of backticks is closed by a run of the same length in the same paragraph:
# not after a blank line, a list marker or a table row.
_CODE_SPAN: Final[str] = r"""
    \\[\\`]
    |(?<!`)(?P<ticks>`++)
     (?P<code>(?:(?!\n[ \t\r>]*+(?:[\n|]|(?:[-+*]|[0-9]{1,9}[.)])\s)).)+?)
     (?<!`)(?P=ticks)(?!`)
"""
_REPEATED_SPACES: Final = re.compile(
    rf"{_CODE_SPAN}|(?P<indent>^[ \t>]++)|(?P<spaces>(?<=\S)[ ]{{2,}}+)",
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)
# The rules of `findInlineFormulaEnd` in frontend/src/utils/formula.ts.
_FORMULA: Final[str] = r"""
    \$\$(?!\s*+\$\$)(?:(?!\n[ \t\r]*+\n)[^\\`$]|\\.|\$(?!\$))++\$\$
    |\$(?=[^\s$])(?:[^\\`$\n]|\\[^\n])++(?<!\s)\$(?![0-9])
"""
_MARKUP: Final = re.compile(
    rf"""
    {_CODE_SPAN}
    |(?P<formula>{_FORMULA})
    |\\(?P<escaped>[!-/:-@\[-`{{-~])
    |!?\[(?P<label>[^\[\]\n]*+)\]\((?:[^()\s]|\([^()\s]*+\))*+(?:[ ]"[^"\n]*+")?+\)
    |(?P<url>https?://[^\s*<>()\[\]]++)
    |(?P<sup><sup>)|</sup>|</?sub>
    |^[ ]{{0,3}}\#{{1,6}}[ \t]++
    |^[ \t]*+(?:>[ ]?)++
    |(?P<entity>&\#?[0-9a-z]{{1,31}};)
    |(?P<blank_line>\n[ \t\r]*+(?=\n))
    |(?P<emphasis>\*++|_++|(?<!~)~~(?!~))
    """,
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)
_LETTER_OR_DIGIT: Final = re.compile(r"[^\W_]")


class _Chunk(NamedTuple):
    text: str
    is_code: bool = False
    is_fence: bool = False


class _Fence(NamedTuple):
    marker: str
    quote_depth: int
    column: int

    def is_closed_by(self, line: str) -> bool:
        match = _CLOSING_FENCE.match(line)
        if not match:
            return False
        closing = _to_fence(match)
        return (
            closing.marker.startswith(self.marker)
            and closing.quote_depth == self.quote_depth
            and closing.column <= self.column + _MAX_FENCE_INDENT
        )


def _to_fence(match: re.Match[str]) -> _Fence:
    prefix = match.string[: match.start("marker")]
    quote_depth = prefix.count(">")
    column = len(prefix.expandtabs(_TAB_SIZE))
    return _Fence(marker=match["marker"], quote_depth=quote_depth, column=column)


def _opened_fence(line: str) -> _Fence | None:
    match = _FENCE.match(line)
    if not match:
        return None
    if match["marker"].startswith("`") and "`" in match["rest"]:
        return None
    return _to_fence(match)


def _split_blocks(content: str) -> Iterator[_Chunk]:
    """Split into the lines of the fenced blocks, the headings and the text between them.

    A block without a closing fence lasts to the end.
    """
    fence: _Fence | None = None
    text: list[str] = []
    for line in _LINE.findall(content):
        if fence:
            is_closing = fence.is_closed_by(line)
            yield _Chunk(line, is_code=True, is_fence=is_closing)
            if is_closing:
                fence = None
        elif fence := _opened_fence(line):
            yield _Chunk("".join(text))
            text = []
            yield _Chunk(line, is_code=True, is_fence=True)
        elif _HEADING.match(line):
            yield _Chunk("".join(text))
            text = []
            yield _Chunk(line)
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
    """Capitalize the first character and collapse repeated spaces.

    Code and the indentation of the lines stay as they are.
    """
    parts = []
    for chunk in _split_blocks(content):
        if chunk.is_code:
            parts.append(chunk.text)
        else:
            parts.append(_REPEATED_SPACES.sub(_collapse, chunk.text))
    return _capitalize("".join(parts))


def _unmark(match: re.Match[str]) -> str:
    if match["label"] is not None:
        return _unmark_text(match["label"])
    if match["ticks"]:
        return match["code"]
    if match[0] in {"\\\\", "\\`"}:
        return match[0][1]
    if match["entity"]:
        return html.unescape(match["entity"])
    if match["sup"]:
        return "^"
    return match["formula"] or match["escaped"] or match["url"] or ""


def _close_emphasis(parts: list[str], openers: list[int], mark: str) -> str:
    """Drop the pairs of the mark from the parts, return what is left without a pair."""
    while mark and openers:
        opener = parts[openers[-1]]
        paired = min(len(mark), len(opener))
        parts[openers[-1]] = opener[paired:]
        mark = mark[paired:]
        if paired == len(opener):
            openers.pop()
    return mark


def _unmark_text(content: str) -> str:
    """Drop the markup; an emphasis mark without a pair in its paragraph stays."""
    parts: list[str] = []
    openers: defaultdict[str, list[int]] = defaultdict(list)
    end = 0
    for match in _MARKUP.finditer(content):
        parts.append(content[end : match.start()])
        end = match.end()
        if match["blank_line"]:
            openers.clear()
            parts.append(match["blank_line"])
            continue
        mark = match["emphasis"]
        if not mark:
            parts.append(_unmark(match))
            continue

        before = content[match.start() - 1 : match.start()]
        after = content[end : end + 1]
        opened = openers[mark[0]]
        if before.strip() and not _LETTER_OR_DIGIT.match(after):
            mark = _close_emphasis(parts, opened, mark)
        if mark and after.strip() and not _LETTER_OR_DIGIT.match(before):
            opened.append(len(parts))
        parts.append(mark)
    parts.append(content[end:])
    return "".join(parts)


def plain_text(content: str) -> str:
    """Drop the usual markup of Markdown; what is inside the code stays."""
    parts = []
    for chunk in _split_blocks(content):
        if chunk.is_fence:
            continue
        if chunk.is_code:
            parts.append(chunk.text)
        else:
            parts.append(_unmark_text(chunk.text))
    return "".join(parts).strip()
