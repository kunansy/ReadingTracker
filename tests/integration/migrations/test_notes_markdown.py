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
    ("<pre>`x` - y\n$a$ - b</pre>", "> `x` - y\n> $a$ - b"),
    ("- ```\n  a &lt; b\n\n  x<br>y\n  ```", "- ```\n  a < b\n\n  x<br>y\n  ```"),
    ("- ```py\n  a\n\n  b\n  ```\n\nc<br>d <pre>e</pre>", "- ```py\n  a\n\n  b\n  ```\n\nc\nd\n\n> e"),
    ("1. ```\n   a\n\n   b\n   ```\n\n&lt;i&gt; a<br>b", "1. ```\n   a\n\n   b\n   ```\n\n&lt;i&gt; a\nb"),
    (
        f"- ```\n  a &lt; b\n\nc <br> &lt;i&gt; {BOLD}d</span>",
        "- ```\n  a < b\n\nc \n &lt;i&gt; **d**",
    ),
    ("<pre>- ```\n- a\n# b</pre>", "> - ```\n> \\- a\n> \\# b"),
    ("`x<sup>2`</sup> and `y<sup>3`,</sup> z<br>", "`x^2` and `y^3`, z"),
    ("Area $x<sup>2</sup> + y^2$", "Area $x^2 + y^2$"),
    ("$x<sup>2$</sup> is", "$x^2$ is"),
    ("$x<sup>2</sup> + y<sup>2$,</sup> is", "$x^2 + y^2$, is"),
    ("$x<sup>{10}</sup> + 1$", "$x^{10} + 1$"),
    ("$x<sup>10</sup>+ y<sup>n</sup>z$", "$x^{10}+ y^nz$"),
    ("$$\r\na<sup>2</sup> &lt; b\r\n$$", "$$\r\na^2 < b\r\n$$"),
    ("$a &lt; b$ and c &gt; d<sup>2</sup>", "$a < b$ and c &gt; d<sup>2</sup>"),
    ("<pre>a\n-\nb\n--\nc\n-- \n-x</pre>", "> a\n> \\-\n> b\n> \\--\n> c\n> \\--\n> -x"),
]


@pytest.mark.parametrize(("content", "expected"), CONVERTED)
def test_html_becomes_markdown_once(content, expected):
    assert REVISION_0019.to_markdown(content) == expected
    assert REVISION_0019.to_markdown(expected) == expected


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("**O(n<sup>2)**</sup> a", "**O(n<sup>2</sup>)** a"),
        ("**time is O(n<sup>2)**.</sup>\na", "**time is O(n<sup>2</sup>)**.\na"),
        ("O(n<sup>2)</sup> a", "O(n<sup>2</sup>) a"),
        ("O(n<sup>2)</sup>\r\na", "O(n<sup>2</sup>)\r\na"),
        ("(x<sup>2</sup>+y<sup>2),</sup> a", "(x<sup>2</sup>+y<sup>2</sup>), a"),
        ("O(2<sup>(n+1))</sup> a", "O(2<sup>(n+1)</sup>) a"),
        ("(x + O(n<sup>2))</sup> a", "(x + O(n<sup>2</sup>)) a"),
        ("**(x + O(n<sup>2))**</sup> a", "**(x + O(n<sup>2</sup>))** a"),
        ("(это O(n<sup>2)),</sup> а", "(это O(n<sup>2</sup>)), а"),
        ("(x + O(2<sup>(n+1)))</sup> a", "(x + O(2<sup>(n+1)</sup>)) a"),
        ("> **a\n> O(n<sup>2)**</sup> b", "> **a\n> O(n<sup>2</sup>)** b"),
        ("> > *a\n> > x<sup>2*</sup> b", "> > *a\n> > x<sup>2</sup>* b"),
        ("**x<sup>2**</sup> a", "**x<sup>2</sup>** a"),
        ("* *x<sup>2*</sup> a", "* *x<sup>2</sup>* a"),
        ("***x<sup>2***</sup> a", "***x<sup>2</sup>*** a"),
        ("_x<sup>2_</sup> a", "_x<sup>2</sup>_ a"),
        ("_**x<sup>2**_</sup> a", "_**x<sup>2</sup>**_ a"),
        ("~~x<sup>2~~</sup> a", "~~x<sup>2</sup>~~ a"),
        ("a **<sup>2**</sup> a", "a **<sup>2</sup>** a"),
        ("mc<sup>2.</sup> a", "mc<sup>2</sup>. a"),
        ("«mc<sup>2».</sup> a", "«mc<sup>2</sup>». a"),
        ("mc<sup>2.,;:!?»…</sup> a", "mc<sup>2</sup>.,;:!?»… a"),
        ("x<sup>1).</sup> a", "x<sup>1)</sup>. a"),
        ("<pre>E = mc<sup>2</pre></sup> a", "> E = mc<sup>2</sup>\n\na"),
        ("<pre>*O(n<sup>2)*.</pre></sup>\na", "> *O(n<sup>2</sup>)*.\n\na"),
        ("O(n<sup>2)</sup><br>a", "O(n<sup>2</sup>)\na"),
        ("**`x<sup>2`**</sup> a", "**`x^2`** a"),
        ("**$x<sup>2$**</sup> a", "**$x^2$** a"),
    ],
)
def test_the_end_of_the_word_leaves_the_upper_index(content, expected):
    assert REVISION_0019.to_markdown(content) == expected
    assert REVISION_0019.to_markdown(expected) == expected


@pytest.mark.parametrize(
    "content",
    [
        "x<sup>1)</sup> a",
        "a (b) x<sup>1)</sup> a",
        "2<sup>(n+1)</sup> a",
        "(2<sup>a)(b)</sup> a",
        "x<sup>a_b</sup> a",
        "x<sup>**2**</sup> a",
        "_x<sup>a_b_</sup> a",
        "x<sup>n*</sup> a",
        "* x<sup>n*</sup> a",
        "*b* x<sup>n*</sup> a",
        "**b x<sup>n*</sup> a**",
        "*b\n\nx<sup>n*</sup> a",
        "> *b\n>\n> x<sup>n*</sup> a",
        "> *b\n> - x<sup>n*</sup> a",
        "*b\n> x<sup>n*</sup> a",
        "> *b\n> > x<sup>n*</sup> a",
        "x<sup>1))</sup> a",
        "x<sup>*</sup> a",
        "x<sup>.</sup> a",
        "x<sup>&alpha;</sup> a",
        "x<sup>&#945;</sup> a",
        "O(n<sup>2)</sup>a",
        "O(n <sup>2)</sup> a",
        "O(n<sup>2 )</sup> a",
        "`O(n<sup>2)</sup> a`",
        "```\nO(n<sup>2)</sup> a\n```",
    ],
)
def test_an_upper_index_typed_by_hand_or_in_code_is_not_touched(content):
    assert REVISION_0019.to_markdown(content) == content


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
        "`$x<sup>2</sup>$` and ```$a &lt; b$```",
        "$5 and x<sup>2</sup> for $10",
        r"\$a<sup>2</sup> b$",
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
        (f"{BOLD}a\n- b</span>", "**a\n- b**"),
        (f"{BOLD}a\n1. b</span>", "**a\n1. b**"),
        (f"{BOLD}a<br>## b</span>", "**a\n## b**"),
        (f"{BOLD}a\n >b</span>", "**a\n >b**"),
        (f"**x**{BOLD}a</span>", "**x****a**"),
        (f"{BOLD}a</span>**b**", "**a****b**"),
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
        f"{BOLD}a</span>*b*",
        f"*{BOLD}a</span>*",
        f"{BOLD}a </span>**b**",
        f"{BOLD}a\n-b\n2. c\n#d</span>",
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
        ('x<sup class="a">2</sup>', True),
        ("a <ins>b</ins>", True),
        ("<small>c</small>", True),
    ],
)
def test_old_html_is_found_outside_code(content, expected):
    assert REVISION_0019.has_old_html(content) is expected


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("```\ny = x<sup>2</sup> + 1\n```", True),
        ("`x<sup>2</sup> + 1`", True),
        ("`x<sup>2</sup>` and `<sup>` and `</sup>`", False),
        ("x<sup>2</sup> + 1", False),
    ],
)
def test_an_index_the_old_formatter_put_into_code_is_reported(content, expected):
    assert REVISION_0019.has_index_in_code(content) is expected


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("<pre>self.__init__(a)</pre>", True),
        ("<pre>a *b\nc* d</pre>", True),
        ("<pre>~~a~~</pre>", True),
        ("<pre>[a](b)</pre>", True),
        (r"<pre>r'\*'</pre>", True),
        ("<pre>snake_case_name, 2 * 3 * 4, f(*args, **kwargs)</pre>", False),
        ("<pre>`*a*` and $x*y*z$</pre>", False),
        (f"<pre>- {BOLD}a</span></pre>", False),
        ("*a* `<pre>*b*</pre>`", False),
    ],
)
def test_the_text_of_pre_that_becomes_markup_is_reported(content, expected):
    assert REVISION_0019.has_new_markup(content) is expected


@pytest.mark.parametrize(
    "content",
    [
        "a" + "\n" * 60_000 + "b <br>",
        "<sup>" * 13_000,
        "$a<sup>" * 9_000,
        "$$a\n" * 16_000,
        "- " * 30_000,
        "- ```\n" * 10_000,
        "<sup>`" * 10_000,
        "<pre>" + "*a " * 20_000 + "</pre>",
        "<pre>" + "_a " * 20_000 + "</pre>",
        "<pre>" + "[" * 60_000 + "</pre>",
        "(" * 32_000 + "a<sup>2" + ")" * 32_000 + "</sup> a",
        "a<sup>" + ";" * 65_000 + "</sup> a",
        "a<sup>2" + "_." * 32_000 + "</sup> a",
        "*a " + "b<sup>2*</sup> " * 4_300,
        "(a<sup>2)</sup> " * 4_000,
        "a<sup>2</pre></sup> " * 3_200,
        "> *a\n" + "> b<sup>2*</sup> \n" * 3_800,
    ],
    ids=range(17),
)
def test_hostile_content_is_not_converted_in_quadratic_time(content):
    started = time.perf_counter()
    REVISION_0019._convert(content)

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
        markup = _insert_note(conn, "<pre>*a*</pre>")
        formula = _insert_note(conn, "$x<sup>2</sup> + 1$")
        answer = _insert_card(conn, "Q?", "a<hr>b")
        clean = _insert_card(conn, "`<br>`", None)

        REVISION_0019.upgrade()

        warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
        assert len(warnings) == 2
        assert warnings[0].startswith(
            "Check 6 notes by hand, HTML, a broken ** or a wrong markup is left: ",
        )
        for row_id in (line_break, italic, bold_tag, closing, broken_bold, markup):
            assert str(row_id) in warnings[0]
        assert warnings[1] == (
            f"Check 1 cards by hand, HTML, a broken ** or a wrong markup is left: ['{answer}']"
        )
        for row_id in (in_code, placeholder, clean, converted, formula):
            assert str(row_id) not in "".join(warnings)
        assert _notes(conn)[converted] == "a\nb"
        assert _notes(conn)[formula] == "$x^2 + 1$"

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
