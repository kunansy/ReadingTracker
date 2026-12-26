"""The text of a note: Markdown, normalized on a write and stripped for the graph."""

import enum
import html
import re
from collections import defaultdict
from collections.abc import Iterator
from typing import Final, NamedTuple


_LINE: Final = re.compile(r"[^\n]*+\n|[^\n]++")
_LIST_MARKER: Final[str] = r"(?:[-+*]|[0-9]{1,9}[.)])"
# What may stand before a block of a quote or of a list item.
_CONTAINER: Final[str] = rf"(?:[ \t>]|{_LIST_MARKER}[ \t])*+"
_FENCE: Final = re.compile(rf"{_CONTAINER}(?P<marker>`{{3,}}+|~{{3,}}+)(?P<rest>.*+)")
_CLOSING_FENCE: Final = re.compile(r"[ \t>]*+(?P<marker>`{3,}+|~{3,}+)\s*+\Z")
_HEADING: Final = re.compile(rf"(?P<container>{_CONTAINER})\#{{1,6}}[ \t]++")
_URL_START: Final = re.compile(r"https?://|www\.", re.IGNORECASE)
_TAB_SIZE: Final[int] = 4
_MAX_BLOCK_INDENT: Final[int] = 3

# A run of backticks is closed by a run of the same length in the same paragraph:
# not after a blank line, a list marker or a table row.
_CODE_SPAN: Final[str] = rf"""
    \\(?P<escaped_tick>[\\`])
    |(?<!`)(?P<ticks>`++)
     (?P<code>(?:(?!\n[ \t\r>]*+(?:[\n|]|{_LIST_MARKER}\s)).)+?)
     (?<!`)(?P=ticks)(?!`)
"""
# The indentation is matched only to be skipped. The spaces after a list marker are a part
# of it: they set how deep the next lines of the item are.
_SPACES_OUTSIDE_CODE: Final = re.compile(
    rf"""
    {_CODE_SPAN}
    |(?P<indent>^[ \t>]*+{_LIST_MARKER}[ ]++|^[ \t>]++)
    |(?P<spaces>(?<=\S)[ ]{{2,}}+)
    """,
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)
# The rules of `matchBlockFormula` and `findFormulaEnd` in frontend/src/utils/formula.ts;
# tests/fixtures/formulas.json holds the cases both sides must agree on.
_FORMULA: Final[str] = r"""
    ^[ ]{0,3}\$\$(?!\s*+\$\$)(?:(?!\n[ \t\r]*+\n)[^\\$]|\\.|\$(?!\$))++\$\$(?=[ \t\r]*+$)
    |\$\$(?!\s*+\$\$)(?:(?!\n[ \t\r]*+\n)[^\\`$]|\\.|\$(?!\$))++\$\$
    |\$(?=[^\s$])(?:[^\\`$\n]|\\[^\n])++(?<!\s)\$(?![0-9])
"""
_MARKUP: Final = re.compile(
    rf"""
    {_CODE_SPAN}
    |(?P<formula>{_FORMULA})
    |\\(?P<escaped>[!-/:-@\[-`{{-~])
    |\\(?=\r?\n)
    |!?\[(?P<label>[^\[\]\n]*+)\]\((?:[^()\s]|\([^()\s]*+\))*+(?:[ ]"[^"\n]*+")?+\)
    |(?P<url>(?i:https?)://[^\s*<>()\[\]]++)
    |(?P<sup><sup>)|</sup>|</?sub>
    |^[ \t]*+(?:>[ ]?)++
    |(?P<entity>&\#?[0-9a-zA-Z]{{1,31}};)
    |(?P<blank_line>\n[ \t\r]*+(?=\n))
    |(?P<emphasis>\*++|_++|(?<!~)~~(?!~))
    """,
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)
_LETTER_OR_DIGIT: Final = re.compile(r"[^\W_]")


class _Kind(enum.Enum):
    TEXT = enum.auto()
    HEADING = enum.auto()
    CODE_LINE = enum.auto()
    FENCE_LINE = enum.auto()


class _Chunk(NamedTuple):
    text: str
    kind: _Kind = _Kind.TEXT


class _Fence(NamedTuple):
    marker: str
    quote_depth: int
    column: int
    is_in_list: bool

    def is_left_by(self, line: str) -> bool:
        # The page keeps a line without ">" in a list item, up to a blank line or a fence.
        is_blank = not line.strip(" \t>\r\n")
        if self.is_in_list and not is_blank and not _opened_fence(line):
            return False
        prefix = line[: len(line) - len(line.lstrip(" \t>"))]
        return prefix.count(">") < self.quote_depth

    def is_closed_by(self, line: str) -> bool:
        match = _CLOSING_FENCE.match(line)
        if not match:
            return False
        closing = _to_fence(match)
        return (
            closing.marker.startswith(self.marker)
            and closing.quote_depth == self.quote_depth
            and closing.column <= self.column + _MAX_BLOCK_INDENT
        )


def _to_fence(match: re.Match[str]) -> _Fence:
    prefix = match.string[: match.start("marker")]
    quote_depth = prefix.count(">")
    column = len(prefix.expandtabs(_TAB_SIZE))
    is_in_list = prefix.strip(" \t>") != ""
    return _Fence(
        marker=match["marker"],
        quote_depth=quote_depth,
        column=column,
        is_in_list=is_in_list,
    )


def _opened_fence(line: str) -> _Fence | None:
    match = _FENCE.match(line)
    if not match:
        return None
    if match["marker"].startswith("`") and "`" in match["rest"]:
        return None
    return _to_fence(match)


def _split_blocks(content: str) -> Iterator[_Chunk]:
    """Split into the lines of the fenced blocks, the headings and the text between them.

    A block without a closing fence lasts to the end of its quote or of the note.
    A heading is its own chunk: a code span or an emphasis never continues past it.
    """
    fence: _Fence | None = None
    text: list[str] = []
    for line in _LINE.findall(content):
        if fence and fence.is_left_by(line):
            fence = None
        if fence:
            if fence.is_closed_by(line):
                yield _Chunk(line, _Kind.FENCE_LINE)
                fence = None
            else:
                yield _Chunk(line, _Kind.CODE_LINE)
        elif fence := _opened_fence(line):
            yield _Chunk("".join(text))
            text = []
            yield _Chunk(line, _Kind.FENCE_LINE)
        elif _HEADING.match(line):
            yield _Chunk("".join(text))
            text = []
            yield _Chunk(line, _Kind.HEADING)
        else:
            text.append(line)
    yield _Chunk("".join(text))


def _collapse(match: re.Match[str]) -> str:
    if match["spaces"]:
        return " "
    return match[0]


def _capitalize(content: str) -> str:
    if _URL_START.match(content):
        return content
    upper = content[:1].upper()
    # "ß" becomes "SS": the content must not get longer than the limit let in.
    if len(upper) != 1:
        return content
    return f"{upper}{content[1:]}"


def normalize_content(content: str) -> str:
    """Capitalize the first character and collapse repeated spaces.

    Code, the indentation of the lines and the spaces after a list marker stay.
    """
    parts = []
    for chunk in _split_blocks(content):
        if chunk.kind in {_Kind.CODE_LINE, _Kind.FENCE_LINE}:
            parts.append(chunk.text)
        else:
            parts.append(_SPACES_OUTSIDE_CODE.sub(_collapse, chunk.text))
    return _capitalize("".join(parts))


def _unmark(match: re.Match[str]) -> str:
    if match["label"] is not None:
        return _unmark_text(match["label"])
    if match["ticks"]:
        return match["code"]
    if match["escaped_tick"]:
        return match["escaped_tick"]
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
        # Bold may cover a part of a word; a single * or _ there is a sign or a name.
        is_strong = mark.startswith("**")
        if before.strip() and (is_strong or not _LETTER_OR_DIGIT.match(after)):
            mark = _close_emphasis(parts, opened, mark)
        if mark and after.strip() and (is_strong or not _LETTER_OR_DIGIT.match(before)):
            opened.append(len(parts))
        parts.append(mark)
    parts.append(content[end:])
    return "".join(parts)


def _drop_heading_mark(match: re.Match[str]) -> str:
    container = match["container"]
    # Deeper than this a line outside a list and a quote is not a heading.
    if not container.strip() and len(container.expandtabs(_TAB_SIZE)) > _MAX_BLOCK_INDENT:
        return match[0]
    return container


def plain_text(content: str) -> str:
    """Drop the usual markup of Markdown; what is inside the code stays."""
    parts = []
    for chunk in _split_blocks(content):
        if chunk.kind is _Kind.FENCE_LINE:
            continue
        if chunk.kind is _Kind.CODE_LINE:
            parts.append(chunk.text)
            continue
        marked = chunk.text
        if chunk.kind is _Kind.HEADING:
            marked = _HEADING.sub(_drop_heading_mark, marked, count=1)
        parts.append(_unmark_text(marked))
    return "".join(parts).strip()
