"""Rewrite the HTML of the notes and the cards to Markdown, their only format from now on.

Outside code `<pre>` becomes a quote, `<span class="font-weight-bold">` becomes `**` and
`<br>` becomes a line break. Inside fenced code `&lt;` and `&gt;` become the characters:
they were escaped for the HTML of the old pages; inline code stays as it is typed. Inside
formulas they become the characters too, and `<sup>`, which the old formatter made of `^`,
becomes `^` again, as does one that took in the closing backtick of inline code. In the
text `<sup>` that took in the end of the word, as in `**O(n<sup>2)**</sup>`, closes right
after the index: `**O(n<sup>2</sup>)**`. Any other tag stays as it is.

The rows to check by hand are logged: those where a tag of HTML is left outside code,
those where `**` does not make the text bold, those where the text of `<pre>` becomes
markup, and those where the old formatter could have put `<sup>` into code.

A repeated upgrade changes nothing, unless `<pre>` or the bold spans were nested.

The downgrade changes nothing: the original HTML is not restored, and the older version
reads Markdown too.

The search index is not touched: the tracker reconciles it on the start.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-26
"""

import re
from collections.abc import Sequence
from typing import Final, NamedTuple

import sqlalchemy as sa
from alembic import op

from tracker.common.logger import logger


revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The limits at this revision, copied on purpose: a migration does not follow the models.
MAX_NOTE_CONTENT_LENGTH: Final[int] = 65_536
MAX_CARD_TEXT_LENGTH: Final[int] = 65_536

# The tags the old pages rendered and the new ones show as text, except <sup> and <sub>.
_TAG_NAMES: Final[str] = (
    "pre|span|br|b|i|u|s|em|strong|a|img|code|kbd|mark|del|p|div|hr|ul|ol|li"
    "|table|thead|tbody|tfoot|tr|td|th|caption|h[1-6]|blockquote|details|summary|font"
    "|center|ins|small|big|strike|tt|q|cite|dfn|abbr|var|samp|dl|dt|dd|figure|section"
)
# Whatever may need a rewrite or a look; the code around it is told apart below.
CANDIDATE_PATTERN: Final[str] = rf"</?({_TAG_NAMES})[\s/>]|<su[bp]|&[lg]t;"
SELECT_NOTES = sa.text(
    "SELECT note_id, content FROM notes WHERE content ~* :pattern ORDER BY note_id",
)
UPDATE_NOTE = sa.text("UPDATE notes SET content = :content WHERE note_id = :note_id")
SELECT_CARDS = sa.text(
    "SELECT card_id, question, answer FROM cards "
    "WHERE question ~* :pattern OR answer ~* :pattern ORDER BY card_id",
)
UPDATE_CARD = sa.text(
    "UPDATE cards SET question = :question, answer = :answer WHERE card_id = :card_id",
)


class TooLongNoteError(Exception):
    pass


class RowNotUpdatedError(Exception):
    pass


_BOLD_OPENER: Final[str] = r'<span[ ]class="font-weight-bold">'
_BR: Final[str] = r"(?i:<br\s*/?>)"
_FENCED_CODE: Final[str] = r"""
    (?P<fenced>^[ \t>]*+
     (?P<item>(?:[-+*]|[0-9]{1,9}[.)])[ \t](?:[ \t>]|(?:[-+*]|[0-9]{1,9}[.)])[ \t])*+)?+
     (?P<fence>`{3,}(?=[^`\n]*$)|~{3,})
     # A block inside a list item ends with the item, at a line without an indentation.
     .*?(?:(?(item)(?=^[^ \t\n>])|(?!))|^[ \t>]*(?P=fence)[`~]*[ \t\r]*$|\Z))
"""
_CODE_SPAN: Final[str] = (
    r"(?<!`)(?P<ticks>`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)(?P=ticks)(?!`)"
)
# A copy of `_FORMULA` in tracker/notes/text.py at this revision.
_FORMULA: Final[str] = r"""
    (?P<formula>
     ^[ ]{0,3}\$\$(?!\s*+\$\$)(?:(?!\n[ \t\r]*+\n)[^\\$]|\\.|\$(?!\$))++\$\$(?=[ \t\r]*+$)
     |\$\$(?!\s*+\$\$)(?:(?!\n[ \t\r]*+\n)[^\\`$]|\\.|\$(?!\$))++\$\$
     |\$(?=[^\s$])(?:[^\\`$\n]|\\[^\n])++(?<!\s)\$(?![0-9])
    )
"""
# The code is matched to be left alone, or to be dropped before a search for the tags.
_CODE_OR_OLD_HTML: Final = re.compile(
    rf"""
    {_FENCED_CODE}
    |{_CODE_SPAN}
    # The spaces are taken from the first one only: from each one it is quadratic.
    |(?:(?<!\s)\s+)?<pre>(?P<pre>.*?)</pre>\s*
    |(?P<bold>(?:{_BOLD_OPENER}(?:[^<]|{_BR})*?</span>)+)
    |(?P<br>{_BR})
    """,
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)
_CODE_OR_FORMULA: Final[str] = rf"{_FENCED_CODE}|{_CODE_SPAN}|\\[\\$]|{_FORMULA}"
_CODE_OR_FORMULA_PATTERN: Final = re.compile(
    _CODE_OR_FORMULA,
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)
_UPPER_INDEX: Final = re.compile(r"<sup>(?P<index>(?:(?!</?sup>).)*+)</sup>", re.DOTALL)
# The old formatter raised the rest of the word, with the closing tick or dollar in it.
_UPPER_INDEX_WITH_TICKS: Final = re.compile(
    r"<sup>(?P<index>(?:(?!</?sup>)[^\s`])*+`++(?:(?!</?sup>)[^\s`])*+)</sup>(?=\s)",
)
_FORMATTED_INDEX: Final = re.compile(r"\S<sup>(?:(?!</?sup>)\S)++</sup>\s")
_UPPER_INDEX_IN_TEXT: Final = re.compile(
    rf"{_CODE_OR_FORMULA}|(?<=\S)<sup>(?P<index>(?:(?!</?sup>)\S)++)</sup>(?=\s)",
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)
# An entity is one token: its semicolon is not a punctuation.
_INDEX_TOKEN: Final = re.compile(r"&\#?\w+;|</pre>|\*+|_+|~+|.")
# The page takes the same punctuation out of an index.
_INDEX_PUNCTUATION: Final[str] = ".,;:!?»…"
_UPPER_INDEX_WITH_DOLLAR: Final = re.compile(
    rf"""
    {_FENCED_CODE}
    |{_CODE_SPAN}
    |<sup>(?P<index>(?:(?!</?sup>)[^\s$])*+\$(?:(?!</?sup>)\S)*+)</sup>
    """,
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)
_BOLD_TAG: Final = re.compile(rf"{_BOLD_OPENER}|</span>")
_LINE_BREAK_TAG: Final = re.compile(_BR)
# A blank line, a list item, a heading or a quote: an emphasis does not go through it.
_BLOCK_BREAK: Final = re.compile(
    r"\n[ \t]*(?:\n|(?:[-+*]|1[.)]|#{1,6})[ \t]|>)",
)
_QUOTE_MARKS: Final = re.compile(r"(?:[ \t]*>)+")
# After a space the old pages showed these next to the bold text all the same.
_CLOSING_PUNCTUATION: Final[str] = ".,;:!?)]}»…"
_OLD_HTML: Final = re.compile(
    rf"</?(?:{_TAG_NAMES})(?:\s[^<>]*)?/?>|<su[bp]\s[^<>]*>",
    re.IGNORECASE,
)
_PUNCTUATION: Final = re.compile(r"[^\w\s]")
# The start of a line Markdown takes for a list item, a heading, a quote or a rule.
# Code and formulas are matched to be left alone: there a backslash would be shown.
_BLOCK_MARKER: Final = re.compile(
    rf"""
    {_CODE_OR_FORMULA}
    |^(?P<before>[ \t]*(?:[0-9]{{1,9}}(?=[.)][ \t]))?)
     (?=[-+*][ \t]|\#{{1,6}}[ \t]|>|(?<=[0-9])[.)]
      |(?:[-*_][ \t]*){{3,}}$|(?:=+|-+)[ \t]*$)
    """,
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)
# What was plain text in `<pre>` and is an emphasis, a link or an escape in a quote.
_INLINE_MARKUP: Final = re.compile(
    r"""
    \*(?=[^\s*])[^*]*+(?<=\S)\*
    |(?<!\w)_++(?=\S)[^_]*+(?<=\S)_++(?!\w)
    |~~(?=[^\s~])[^~]*+(?<=\S)~~
    |\[[^\[\]\n]*+\]\(
    |\\[!-/:-@\[-`{-~]
    """,
    re.VERBOSE,
)


class _Bold(NamedTuple):
    leading_spaces: str
    text: str
    trailing_spaces: str
    char_before: str
    char_after: str
    # "**x****a**" is one bold text with the stars inside.
    is_next_to_stars: bool

    def to_markdown(self) -> str:
        if not self.text:
            return f"{self.leading_spaces}{self.trailing_spaces}"
        if self.char_after and self.char_after in _CLOSING_PUNCTUATION:
            return f"{self.leading_spaces}**{self.text}**"
        return f"{self.leading_spaces}**{self.text}**{self.trailing_spaces}"

    def is_shown_bold(self) -> bool:
        """Whether Markdown takes the `**` around the text for an emphasis."""
        if self.is_next_to_stars or _BLOCK_BREAK.search(self.text):
            return False
        opens = (
            self.leading_spaces
            or not self.char_before.isalnum()
            or not _PUNCTUATION.match(self.text[:1])
        )
        closes = (
            self.trailing_spaces
            or not self.char_after.isalnum()
            or not _PUNCTUATION.match(self.text[-1:])
        )
        return bool(opens and closes)


def _to_bold(match: re.Match[str]) -> _Bold:
    """Adjacent spans make one: `**a****b**` is not bold."""
    inner = _LINE_BREAK_TAG.sub("\n", _BOLD_TAG.sub("", match["bold"]))
    text = inner.strip()
    stripped_left = inner.lstrip()
    leading_spaces = inner[: len(inner) - len(stripped_left)]
    trailing_spaces = stripped_left[len(text) :]
    before = match.string[max(match.start() - 2, 0) : match.start()]
    after = match.string[match.end() : match.end() + 2]
    is_after_stars = not leading_spaces and before == "**"
    is_before_stars = not trailing_spaces and after == "**"
    char_before = before[-1:]
    char_after = after[:1]
    is_next_to_stars = is_after_stars or is_before_stars
    return _Bold(
        leading_spaces=leading_spaces,
        text=text,
        trailing_spaces=trailing_spaces,
        char_before=char_before,
        char_after=char_after,
        is_next_to_stars=is_next_to_stars,
    )


def _unescape(text: str) -> str:
    return text.replace("&lt;", "<").replace("&gt;", ">")


def _to_caret_with_dollar(match: re.Match[str]) -> str:
    if match["index"]:
        return f"^{match['index']}"
    return match[0]


def _to_caret(match: re.Match[str]) -> str:
    index = match["index"]
    # The formatter raised whole words as they were typed; other tags were typed by hand.
    is_word_end = match.string[match.end() : match.end() + 1].isspace()
    if len(index) == 1 or is_word_end or index.startswith("{"):
        return f"^{index}"
    return f"^{{{index}}}"


def _restore_formula(match: re.Match[str]) -> str:
    if match["formula"]:
        return _unescape(_UPPER_INDEX.sub(_to_caret, match["formula"]))
    return match[0]


def _restore_formulas(text: str) -> str:
    with_dollars = _UPPER_INDEX_WITH_DOLLAR.sub(_to_caret_with_dollar, text)
    return _CODE_OR_FORMULA_PATTERN.sub(_restore_formula, with_dollars)


def _restore_ticks(text: str) -> str:
    return _UPPER_INDEX_WITH_TICKS.sub(r"^\g<index>", text)


def _unpaired_brackets(text: str) -> dict[int, str]:
    """Map the position of each bracket without a pair to the bracket."""
    opened: list[int] = []
    unpaired = {}
    for position, char in enumerate(text):
        if char == "(":
            opened.append(position)
            unpaired[position] = char
        elif char == ")" and opened:
            del unpaired[opened.pop()]
        elif char == ")":
            unpaired[position] = char
    return unpaired


def _is_mark_open(before: str, mark: str) -> bool:
    """Whether the nearest such mark in the text before the index opens an emphasis."""
    start = before.rfind(mark)
    if start == -1:
        return False
    line_start = before.rfind("\n", 0, start) + 1
    text = before[start:]
    # The next lines of the same quote do not end an emphasis.
    if quote := _QUOTE_MARKS.match(before, line_start):
        depth = quote[0].count(">")
        text = re.sub(rf"\n(?:[ \t]*>){{1,{depth}}}", "\n", text)
    if _BLOCK_BREAK.search(text):
        return False
    char_before = before[max(start - 1, 0) : start]
    after = start + len(mark)
    char_after = before[after : after + 1]
    is_after_word = char_before.isalnum() or char_before == mark[0]
    return not is_after_word and not char_after.isspace()


def _move_tail_out(match: re.Match[str]) -> str:
    index = match["index"]
    if index is None:
        return match[0]
    before = match.string[: match.start()]
    word = before.rsplit(maxsplit=1)[-1]
    # A bracket typed by hand, as in <sup>1)</sup>, closes nothing in the word.
    is_bracket_open = "(" in _unpaired_brackets(word).values()
    unpaired = _unpaired_brackets(index)
    end = len(index)
    for token in reversed(list(_INDEX_TOKEN.finditer(index))):
        text = token[0]
        start = token.start()
        if text == ")":
            is_tail = is_bracket_open and start in unpaired
        elif text[0] in "*_~":
            is_tail = text not in index[:start] and _is_mark_open(before, text)
        else:
            is_tail = text == "</pre>" or text in _INDEX_PUNCTUATION
        if not is_tail:
            break
        end = start
    if end == 0:
        return match[0]
    return f"<sup>{index[:end]}</sup>{index[end:]}"


def _move_tails_out(text: str) -> str:
    return _UPPER_INDEX_IN_TEXT.sub(_move_tail_out, text)


def _escape_block_marker(match: re.Match[str]) -> str:
    if match["before"] is None:
        return match[0]
    return f"{match['before']}\\"


def _quote(text: str) -> str:
    return "\n".join(f"> {line}".rstrip() for line in text.strip("\n").split("\n"))


def _to_markdown(match: re.Match[str]) -> str:
    if match["fenced"]:
        return _unescape(match["fenced"])
    if match["pre"]:
        body = _CODE_OR_OLD_HTML.sub(_to_markdown, match["pre"])
        return f"\n\n{_quote(_BLOCK_MARKER.sub(_escape_block_marker, body))}\n\n"
    if match["bold"]:
        return _to_bold(match).to_markdown()
    if match["br"]:
        return "\n"
    return match[0]


def to_markdown(content: str) -> str:
    restored = _restore_formulas(_restore_ticks(content.replace("\r\n", "\n")))
    # A tail may hold </pre>, so it is moved before <pre> is converted.
    converted = _CODE_OR_OLD_HTML.sub(_to_markdown, _move_tails_out(restored)).strip()
    # An index before <br> ends a word only now: a repeated upgrade would change it.
    moved = _move_tails_out(converted)
    if "\r\n" in content:
        return moved.replace("\n", "\r\n")
    return moved


def _drop_code(match: re.Match[str]) -> str:
    if match["fenced"] or match["ticks"]:
        return ""
    return match[0]


def has_old_html(content: str) -> bool:
    text = _CODE_OR_OLD_HTML.sub(_drop_code, content.replace("\r\n", "\n"))
    return _OLD_HTML.search(text) is not None


def has_broken_bold(content: str) -> bool:
    """Whether a bold span of the HTML becomes `**` that Markdown shows as it is."""
    for match in _CODE_OR_OLD_HTML.finditer(content.replace("\r\n", "\n")):
        if match["pre"] and has_broken_bold(match["pre"]):
            return True
        if match["bold"] and not _to_bold(match).is_shown_bold():
            return True
    return False


def has_new_markup(content: str) -> bool:
    """Whether the text of a `<pre>` holds what Markdown does not show as it is."""
    for match in _CODE_OR_OLD_HTML.finditer(content.replace("\r\n", "\n")):
        if not match["pre"]:
            continue
        text = _CODE_OR_FORMULA_PATTERN.sub("", match["pre"])
        if _INLINE_MARKUP.search(text):
            return True
    return False


def has_index_in_code(content: str) -> bool:
    """Whether code holds `<sup>` the old formatter could have made of `^`."""
    for match in _CODE_OR_OLD_HTML.finditer(content.replace("\r\n", "\n")):
        is_code = match["fenced"] or match["ticks"]
        if is_code and _FORMATTED_INDEX.search(match[0]):
            return True
    return False


class _Converted(NamedTuple):
    text: str
    is_to_check: bool


def _convert(value: str) -> _Converted:
    converted = to_markdown(value)
    is_to_check = (
        has_old_html(converted)
        or has_index_in_code(converted)
        or has_broken_bold(value)
        or has_new_markup(value)
    )
    return _Converted(converted, is_to_check)


def _report(kind: str, updated: list[str], to_check: list[str]) -> None:
    if to_check:
        logger.warning(
            "Check %s %s by hand, HTML, a broken ** or a wrong markup is left: %s",
            len(to_check),
            kind,
            to_check,
        )
    logger.info("%s %s rewritten to Markdown: %s", len(updated), kind, updated)


def _update_one(
    bind: sa.Connection,
    stmt: sa.TextClause,
    values: dict[str, object],
) -> None:
    updated = bind.execute(stmt, values).rowcount
    if updated != 1:
        raise RowNotUpdatedError(f"Updated {updated} rows instead of 1 by {stmt}")


def _upgrade_notes(bind: sa.Connection) -> None:
    rows = bind.execute(SELECT_NOTES, {"pattern": CANDIDATE_PATTERN}).all()
    updated = []
    to_check = []
    for note_id, content in rows:
        converted = _convert(content)
        if converted.is_to_check:
            to_check.append(str(note_id))
        if converted.text == content:
            continue
        if len(converted.text) > MAX_NOTE_CONTENT_LENGTH:
            raise TooLongNoteError(
                f"Note {note_id} takes {len(converted.text)} characters in Markdown, "
                f"at most {MAX_NOTE_CONTENT_LENGTH} fit: shorten it first",
            )
        _update_one(bind, UPDATE_NOTE, {"note_id": note_id, "content": converted.text})
        updated.append(str(note_id))
    _report("notes", updated, to_check)


def _upgrade_cards(bind: sa.Connection) -> None:
    rows = bind.execute(SELECT_CARDS, {"pattern": CANDIDATE_PATTERN}).all()
    updated = []
    to_check = []
    for card_id, question, answer in rows:
        converted_question = _convert(question)
        # A card without an answer keeps NULL.
        converted_answer = _convert(answer or "")
        new_answer = answer and converted_answer.text
        if converted_question.is_to_check or converted_answer.is_to_check:
            to_check.append(str(card_id))
        if (converted_question.text, new_answer) == (question, answer):
            continue
        longest = max(len(converted_question.text), len(converted_answer.text))
        # Nothing reads a card through the limit, so the migration goes on.
        if longest > MAX_CARD_TEXT_LENGTH:
            logger.warning(
                "Card %s takes %s characters in Markdown, the limit is %s",
                card_id,
                longest,
                MAX_CARD_TEXT_LENGTH,
            )
        values = {
            "card_id": card_id,
            "question": converted_question.text,
            "answer": new_answer,
        }
        _update_one(bind, UPDATE_CARD, values)
        updated.append(str(card_id))
    _report("cards", updated, to_check)


def upgrade() -> None:
    bind = op.get_bind()
    _upgrade_notes(bind)
    _upgrade_cards(bind)


def downgrade() -> None:
    pass
