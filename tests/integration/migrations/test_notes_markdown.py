"""Revision 0019: the HTML of the notes and the cards becomes Markdown."""

import datetime
import time
import uuid

import pytest
import sqlalchemy.sql as sa
from sqlalchemy.engine import Connection

from tests.integration.migrations.revisions import REVISION_0019, in_rolled_back_migration
from tracker.models import models


ADDED_AT = datetime.datetime(2024, 1, 1, 10, 20, 30)  # noqa: DTZ001
BOLD = '<span class="font-weight-bold">'


CONVERTED = [
    ("<pre>a\nb</pre>", "> a\n> b"),
    ("Text\n<pre>\na\n\n  b\n</pre>\nAfter", "Text\n\n> a\n>\n>   b\n\nAfter"),
    ("Text\r\n<pre>\r\na \r\nb</pre>\r\nAfter", "Text\r\n\r\n> a\r\n> b\r\n\r\nAfter"),
    ("Text:<pre>a</pre> after", "Text:\n\n> a\n\nafter"),
    ("<pre>a &lt; b</pre>", "> a &lt; b"),
    ("`<pre>` <pre>a</pre>", "`<pre>`\n\n> a"),
    (f"A {BOLD}b c</span> d", "A **b c** d"),
    (f"A {BOLD}b </span>?", "A **b**?"),
    ("```\na &lt; b &gt; c\n```\n&lt;", "```\na < b > c\n```\n&lt;"),
    ("~~~\r\ncat &lt; &lt;EOF\r\n~~~", "~~~\r\ncat < <EOF\r\n~~~"),
    ("```\n&lt;", "```\n<"),
    ("a ` b\n\n<pre>c</pre>\n\nd ` e", "a ` b\n\n> c\n\nd ` e"),
    (f"<pre>{BOLD}a</span> b\nc</pre>", "> **a** b\n> c"),
    ("<pre>```\na &lt; b\n```</pre>", "> ```\n> a < b\n> ```"),
    ("a<br>b<br/>c<BR />d", "a\nb\nc\nd"),
    ("`<br>` <br> ```<br>```", "`<br>` \n ```<br>```"),
    ("<pre>a<br>b</pre>", "> a\n> b"),
    (f"Термин{BOLD} важно</span> дальше", "Термин **важно** дальше"),
    (f"x{BOLD} a </span>y", "x **a** y"),
    (f"{BOLD}a</span>{BOLD} b</span> c", "**a b** c"),
    (f"a{BOLD} </span>b", "a b"),
    (f"{BOLD}Term </span>— definition", "**Term** — definition"),
    (f"{BOLD}See </span>(p. 5) and {BOLD}A </span>$x$", "**See** (p. 5) and **A** $x$"),
    (f"{BOLD}a </span>, {BOLD}b </span>» {BOLD}c </span>", "**a**, **b**» **c**"),
    (f"{BOLD}a<br>b</span>", "**a\nb**"),
    ("<pre>$$\na\n=\n- b\n$$\n- c</pre>", "> $$\n> a\n> =\n> - b\n> $$\n> \\- c"),
    ("<pre>`a\n- b`\n- c</pre>", "> `a\n> - b`\n> \\- c"),
    ("<pre>.NET\n) x\n1) y</pre>", "> .NET\n> ) x\n> 1\\) y"),
    (
        "<pre>- a\n+ b\n* c\n1. d\n2) e\n# f\n> g\n---\n* * *\n===\n  - h</pre>",
        "> \\- a\n> \\+ b\n> \\* c\n> 1\\. d\n> 2\\) e\n> \\# f\n> \\> g\n"
        "> \\---\n> \\* * *\n> \\===\n>   \\- h",
    ),
    ("<pre>-1 и 1.5\n#tag *a* -</pre>", "> -1 и 1.5\n> #tag *a* -"),
    ("<pre>`x` a\n- b</pre>", "> `x` a\n> \\- b"),
    (f"<pre>{BOLD}a</span> b\n```\n- c\n```\n- d</pre>", "> **a** b\n> ```\n> - c\n> ```\n> \\- d"),
]


@pytest.mark.parametrize(("content", "expected"), CONVERTED)
def test_html_becomes_markdown_once(content, expected):
    assert REVISION_0019.to_markdown(content) == expected
    assert REVISION_0019.to_markdown(expected) == expected


@pytest.mark.parametrize(
    "content",
    [
        "Plain **text**",
        "x<sup>2</sup> H<sub>2</sub>O",
        "ping <ip> and vector<int>",
        "a &lt; b and `&lt;`",
        "`<pre>` and `<pre>a</pre>`",
        "```\n<pre>a</pre>\n```",
        "> ```\n> <pre>a</pre>\n> ```",
        "```\n<pre>a</pre>",
        "```x``` inline\n&lt;",
        "<pre>a",
        '<span class="other">a</span>',
        "",
    ],
)
def test_other_content_is_not_touched(content):
    assert REVISION_0019.to_markdown(content) == content


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (f"{BOLD}Note:</span>text", "**Note:**text"),
        (f"a{BOLD}(b)</span> c", "a**(b)** c"),
        (f"a {BOLD}(b)</span>c", "a **(b)**c"),
        (f"<pre>a{BOLD}«b</span></pre>", "> a**«b**"),
        (f"{BOLD}a<br><br>b</span>", "**a\n\nb**"),
    ],
)
def test_a_bold_span_markdown_does_not_show_bold_is_reported(content, expected):
    assert REVISION_0019.to_markdown(content) == expected
    assert REVISION_0019.has_broken_bold(content)


@pytest.mark.parametrize(
    "content",
    [
        f"A {BOLD}b c</span> d",
        f"{BOLD}Note:</span> text",
        f"a {BOLD}(b)</span> c",
        f"a{BOLD} (b) </span>c",
        f"`{BOLD}a:</span>b`",
        "**a:**b",
    ],
)
def test_a_bold_span_markdown_shows_bold_is_not_reported(content):
    assert not REVISION_0019.has_broken_bold(content)


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("<pre>a</pre>", True),
        ("a <B>b</B>", True),
        ("`<pre>a</pre>` and vector<int>", False),
        ("x<sup>2</sup>", False),
    ],
)
def test_old_html_is_found_outside_code(content, expected):
    assert REVISION_0019.has_old_html(content) is expected


def test_a_long_run_of_line_breaks_is_not_converted_in_quadratic_time():
    content = "a" + "\n" * 60_000 + "b <br>"

    started = time.perf_counter()
    REVISION_0019.to_markdown(content)

    assert time.perf_counter() - started < 1


def _insert_note(conn: Connection, content: str, *, is_deleted: bool = False) -> uuid.UUID:
    note_id = uuid.uuid4()
    conn.execute(
        models.Notes.insert().values(
            note_id=note_id,
            material_id=uuid.uuid4(),
            content=content,
            chapter="1",
            page=1,
            tags=[],
            is_deleted=is_deleted,
            sort_key=str(note_id),
        ),
    )
    return note_id


def _insert_card(conn: Connection, question: str, answer: str | None) -> uuid.UUID:
    card_id = uuid.uuid4()
    conn.execute(
        models.Cards.insert().values(
            card_id=card_id,
            material_id=uuid.uuid4(),
            note_id=uuid.uuid4(),
            question=question,
            answer=answer,
            added_at=ADDED_AT,
            sort_key=str(card_id),
        ),
    )
    return card_id


def _notes(conn: Connection) -> dict[uuid.UUID, str]:
    rows = conn.execute(sa.text("SELECT note_id, content FROM notes"))
    return {row.note_id: row.content for row in rows}


def _cards(conn: Connection) -> dict[uuid.UUID, tuple[str, str | None]]:
    rows = conn.execute(sa.text("SELECT card_id, question, answer FROM cards"))
    return {row.card_id: (row.question, row.answer) for row in rows}


async def test_0019_upgrade_rewrites_the_notes_and_the_cards_once(caplog):
    def check(conn: Connection) -> None:
        verse = _insert_note(conn, "Стих\n<pre>а\nб</pre>")
        deleted = _insert_note(conn, "<pre>A</pre>", is_deleted=True)
        code = _insert_note(conn, "`<pre>`")
        plain = _insert_note(conn, "  as  is  ")
        question = _insert_card(conn, f"{BOLD}Q</span>?", None)
        answer = _insert_card(conn, "Q?", f"{BOLD}a</span>")
        escaped = _insert_note(conn, "```\na &lt; b\n```")
        escaped_card = _insert_card(conn, "Q?", "```\na &gt; b\n```")
        same = _insert_card(conn, "vector<span", None)
        notes = {
            verse: "Стих\n\n> а\n> б",
            deleted: "> A",
            code: "`<pre>`",
            plain: "  as  is  ",
            escaped: "```\na < b\n```",
        }
        cards = {
            question: ("**Q**?", None),
            answer: ("Q?", "**a**"),
            escaped_card: ("Q?", "```\na > b\n```"),
            same: ("vector<span", None),
        }

        REVISION_0019.upgrade()

        assert (_notes(conn), _cards(conn)) == (notes, cards)
        first_run = caplog.messages[-2:]
        assert first_run[0].startswith("3 notes rewritten to Markdown: ")
        assert first_run[1].startswith("3 cards rewritten to Markdown: ")
        for row_id in (verse, deleted, escaped):
            assert str(row_id) in first_run[0]
        for row_id in (question, answer, escaped_card):
            assert str(row_id) in first_run[1]

        REVISION_0019.upgrade()

        assert (_notes(conn), _cards(conn)) == (notes, cards)
        assert caplog.messages[-2:] == [
            "0 notes rewritten to Markdown: []",
            "0 cards rewritten to Markdown: []",
        ]

        REVISION_0019.downgrade()

        assert (_notes(conn), _cards(conn)) == (notes, cards)

    with caplog.at_level("INFO", logger=REVISION_0019.logger.name):
        await in_rolled_back_migration(check)


async def test_0019_upgrade_reports_the_html_it_leaves(caplog):
    def check(conn: Connection) -> None:
        line_break = _insert_note(conn, "a<br class=x>b")
        bold_tag = _insert_note(conn, "a <b>bold</b> <a href=\"https://e.com\">link</a>")
        closing = _insert_note(conn, "a</pre>")
        broken_bold = _insert_note(conn, f"{BOLD}Note:</span>text")
        converted = _insert_note(conn, "a<br/>b")
        italic = _insert_note(conn, "<pre>a</pre><span class=font-italic>b</span>")
        in_code = _insert_note(conn, "`<br>` and ```<pre>```\n\n~~~\n<span>\n~~~")
        placeholder = _insert_note(conn, "show <bridge_name>")
        answer = _insert_card(conn, "Q?", "a<hr>b")
        clean = _insert_card(conn, "`<br>`", None)

        REVISION_0019.upgrade()

        warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
        assert len(warnings) == 2
        assert warnings[0].startswith(
            "Check 5 notes by hand, HTML or a broken ** is left: ",
        )
        for row_id in (line_break, italic, bold_tag, closing, broken_bold):
            assert str(row_id) in warnings[0]
        assert warnings[1] == (
            f"Check 1 cards by hand, HTML or a broken ** is left: ['{answer}']"
        )
        for row_id in (in_code, placeholder, clean, converted):
            assert str(row_id) not in "".join(warnings)
        assert _notes(conn)[converted] == "a\nb"

    with caplog.at_level("INFO", logger=REVISION_0019.logger.name):
        await in_rolled_back_migration(check)


async def test_0019_upgrade_fails_on_a_note_that_does_not_fit():
    def check(conn: Connection) -> None:
        # "> a\n" a line, but no line break after the last one
        fitting = "<pre>" + "a\n" * 16_384 + "</pre>"
        assert len(REVISION_0019.to_markdown(fitting)) == 65_535
        _insert_note(conn, fitting)
        note_id = _insert_note(conn, "<pre>" + "a\n" * 16_385 + "</pre>")

        with pytest.raises(REVISION_0019.TooLongNoteError, match=str(note_id)):
            REVISION_0019.upgrade()

    await in_rolled_back_migration(check)


async def test_0019_an_update_of_no_row_is_an_error():
    def check(conn: Connection) -> None:
        with pytest.raises(REVISION_0019.RowNotUpdatedError, match="Updated 0 rows"):
            REVISION_0019._update_one(
                conn,
                REVISION_0019.UPDATE_NOTE,
                {"note_id": uuid.uuid4(), "content": "a"},
            )

    await in_rolled_back_migration(check)


async def test_0019_upgrade_reports_a_card_longer_than_the_limit(caplog):
    def check(conn: Connection) -> None:
        card_id = _insert_card(conn, "Q?", "<pre>" + "a\n" * 16_385 + "</pre>")

        REVISION_0019.upgrade()

        warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
        assert warnings == [
            f"Card {card_id} takes 65539 characters in Markdown, the limit is 65536",
        ]
        assert len(_cards(conn)[card_id][1]) == 65_539

    with caplog.at_level("INFO", logger=REVISION_0019.logger.name):
        await in_rolled_back_migration(check)
