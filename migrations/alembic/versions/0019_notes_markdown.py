"""Rewrite the HTML of the notes and the cards to Markdown, their only format from now on.

Outside code `<pre>` becomes a quote and `<span class="font-weight-bold">` becomes `**`.
Inside fenced code `&lt;` and `&gt;` become the characters: they were escaped for the HTML
of the old pages. Any other tag stays as it is; the rows where `<pre>`, `<span>` or `<br>`
is left outside code are logged. A repeated upgrade changes nothing.

The downgrade changes nothing: the original HTML is not restored, and the older version
reads Markdown too.

The search index is not touched: the tracker reconciles it on the start.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-26
"""

import re
from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from alembic import op

from tracker.common.logger import logger


revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MAX_NOTE_CONTENT_LENGTH: Final[int] = 65_536

# Whatever may need a rewrite; the code around it is told apart below.
CANDIDATE_PATTERN: Final[str] = r"<(pre|span|br)|&[lg]t;"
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


_HTML: Final = re.compile(
    r"""
    (?P<fenced>^[ \t>]*(?P<fence>`{3,}(?=[^`\n]*$)|~{3,})
     .*?(?:^[ \t>]*(?P=fence)[`~]*[ \t\r]*$|\Z))
    |(?<!`)(?P<ticks>`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)(?P=ticks)(?!`)
    |\s*<pre>(?P<pre>.*?)</pre>\s*
    |<span[ ]class="font-weight-bold">\s*(?P<bold>[^<]*?)\s*</span>
    """,
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)


# The old pages rendered these tags, the new ones show them as text.
_OLD_HTML: Final = re.compile(r"<(?:pre|span|br)(?:\s[^<>]*)?/?>", re.IGNORECASE)


def _quote(text: str) -> str:
    return "\n".join(f"> {line}".rstrip() for line in text.strip("\n").split("\n"))


def _to_markdown(match: re.Match[str]) -> str:
    if match["fenced"]:
        return match["fenced"].replace("&lt;", "<").replace("&gt;", ">")
    if match["pre"]:
        body = _HTML.sub(_to_markdown, match["pre"])
        return f"\n\n{_quote(body)}\n\n"
    if match["bold"]:
        return f"**{match['bold']}**"
    return match[0]


def to_markdown(content: str) -> str:
    converted = _HTML.sub(_to_markdown, content.replace("\r\n", "\n"))
    if "\r\n" in content:
        converted = converted.replace("\n", "\r\n")
    return converted.strip()


def _drop_code(match: re.Match[str]) -> str:
    if match["fenced"] or match["ticks"]:
        return ""
    return match[0]


def has_old_html(content: str) -> bool:
    text = _HTML.sub(_drop_code, content.replace("\r\n", "\n"))
    return _OLD_HTML.search(text) is not None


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
    left = []
    for note_id, content in rows:
        converted = to_markdown(content)
        if has_old_html(converted):
            left.append(str(note_id))
        if converted == content:
            continue
        if len(converted) > MAX_NOTE_CONTENT_LENGTH:
            raise TooLongNoteError(
                f"Note {note_id} takes {len(converted)} characters in Markdown, "
                f"at most {MAX_NOTE_CONTENT_LENGTH} fit: shorten it first",
            )
        _update_one(bind, UPDATE_NOTE, {"note_id": note_id, "content": converted})
        updated.append(str(note_id))
    if left:
        logger.warning("HTML is left in %s notes: %s", len(left), left)
    logger.info("%s notes rewritten to Markdown: %s", len(updated), updated)


def _upgrade_cards(bind: sa.Connection) -> None:
    rows = bind.execute(SELECT_CARDS, {"pattern": CANDIDATE_PATTERN}).all()
    updated = []
    left = []
    for card_id, question, answer in rows:
        converted_question = to_markdown(question)
        converted_answer = answer
        if answer is not None:
            converted_answer = to_markdown(answer)
        if has_old_html(converted_question) or has_old_html(converted_answer or ""):
            left.append(str(card_id))
        if (converted_question, converted_answer) == (question, answer):
            continue
        values = {
            "card_id": card_id,
            "question": converted_question,
            "answer": converted_answer,
        }
        _update_one(bind, UPDATE_CARD, values)
        updated.append(str(card_id))
    if left:
        logger.warning("HTML is left in %s cards: %s", len(left), left)
    logger.info("%s cards rewritten to Markdown: %s", len(updated), updated)


def upgrade() -> None:
    bind = op.get_bind()
    _upgrade_notes(bind)
    _upgrade_cards(bind)


def downgrade() -> None:
    pass
