import time
from textwrap import dedent

import pytest

from tracker.models.models import MAX_NOTE_CONTENT_LENGTH
from tracker.notes import text


PYTHON_BLOCK = dedent('''\
    ```python
    def f(x: "int") -> dict[str, int]:
        # two  spaces,  "quotes",  x^2  --  \\inf
        return {"a":  1,
                "b":  2}
    ```''')

# A linear pass takes a fraction of a second, a quadratic one takes minutes.
MAX_SECONDS = 5


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("", ""),
        ("привет", "Привет"),
        ("Hello", "Hello"),
        ("1 a", "1 a"),
        ("`code` first", "`code` first"),
        ("**bold** first", "**bold** first"),
        ("ßa", "ßa"),
        ("ŉa", "ŉa"),
        ("ﬁx", "ﬁx"),
        ("ǆa", "Ǆa"),
    ],
    ids=[
        "empty",
        "cyrillic",
        "already-upper",
        "digit",
        "code",
        "markup",
        "upper-of-two-letters",
        "upper-with-apostrophe",
        "ligature",
        "digraph",
    ],
)
def test_the_first_letter_is_capitalized(content, expected):
    assert text.normalize_content(content) == expected


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("A  b   c", "A b c"),
        ("A  \nb", "A \nb"),
        ("A\n    b  c", "A\n    b c"),
        ("- a  b\n    - c  d\n        e  f", "- a b\n    - c d\n        e f"),
        (">     a  b", ">     a b"),
        ("> -   a  b", "> - a b"),
        ("> - a  b\n>   - c", "> - a b\n>   - c"),
        ("1.  a  b", "1. a b"),
        ("A - b  - c", "A - b - c"),
        ("#  Title  x", "# Title x"),
        ("A\n   \nb", "A\n   \nb"),
        ("A\r\n  b  c\r\n", "A\r\n  b c\r\n"),
        ("A\r  b  c", "A\r  b c"),
        ("A\t\tb", "A\t\tb"),
        ("A\u00a0\u00a0b", "A\u00a0\u00a0b"),
    ],
    ids=[
        "runs",
        "before-a-line-break",
        "indentation",
        "nested-list",
        "quote-indentation",
        "list-in-a-quote",
        "nested-list-in-a-quote",
        "ordered-list",
        "hyphen-inside-a-line",
        "heading",
        "blank-line",
        "crlf",
        "cr",
        "tabs",
        "no-break-spaces",
    ],
)
def test_repeated_spaces_collapse_after_text_only(content, expected):
    assert text.normalize_content(content) == expected


@pytest.mark.parametrize(
    "content",
    ['Odd " quote', "A -> b -- c <- d", "X^2 y", "To \\inf and", "A &lt; b <ip>", "$a_1$"],
)
def test_symbols_are_kept(content):
    assert text.normalize_content(content) == content


@pytest.mark.parametrize(
    "content",
    [
        PYTHON_BLOCK,
        PYTHON_BLOCK.replace("\n", "\r\n"),
        PYTHON_BLOCK.replace("```", "~~~"),
        PYTHON_BLOCK.replace("```", "`````"),
        "```\na  b\n``\nc  d\n````  \nText",
        "~~~ a`b\nc  d\n```\ne  f\n~~~",
        "```\na  b\n\n\nc  d",
        "   ```\n   a  b\n   ```",
        "- item\n\n  ```\n  a  b\n\n  c  d\n  ```",
        "- ```\n  a  b\n  ```",
        "1. a\n   - b\n     ```\n     c  d\n     ```",
        "- a\n    ```\n    c  d\n    ```",
        "-\ta\n\n\t```\n\tc  d\n\t```",
        "> ```\n> a  b\n> ```",
        "> - ```\n>   a  b\n>   ```",
        "Text\n```\na  b\n```",
    ],
    ids=[
        "python",
        "crlf",
        "tildes",
        "long-fence",
        "closed-by-a-longer-fence",
        "tildes-with-ticks-inside",
        "unclosed",
        "three-spaces",
        "in-a-list-item",
        "opened-on-the-marker-line",
        "in-a-nested-list",
        "deep-indentation-in-a-list",
        "tabs",
        "in-a-quote",
        "in-a-list-in-a-quote",
        "after-a-paragraph",
    ],
)
def test_a_fenced_block_is_kept(content):
    assert text.normalize_content(content) == content


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("```\na  b\n```\nc  d", "```\na  b\n```\nc d"),
        ("``` a`b\nc  d", "``` a`b\nc d"),
        ("- a\nlazy  text\n  ```\n  c  d\n  ```", "- a\nlazy text\n  ```\n  c  d\n  ```"),
    ],
    ids=[
        "after-the-fence",
        "tick-in-the-info-is-no-fence",
        "after-a-lazy-line",
    ],
)
def test_text_next_to_a_fence_is_normalized(content, expected):
    assert text.normalize_content(content) == expected


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("A  `b  c`  d", "A `b  c` d"),
        ("``a  `b``  c", "``a  `b`` c"),
        ("A `b  c", "A `b c"),
        ("A ``b  c` d", "A ``b c` d"),
        ("A `b\n  c  d`  e", "A `b\n  c  d` e"),
        ("> `a\n> b  c`  d", "> `a\n> b  c` d"),
        ("A `b\n\nc  d` e", "A `b\n\nc d` e"),
        ("- a ` b\n- `c  d`  e", "- a ` b\n- `c  d` e"),
        (r"A \`b  c`", r"A \`b c`"),
        (r"A \\`b  c`", r"A \\`b  c`"),
        (r"A `b\`  c  d`", r"A `b\` c d`"),
        ("A ```b  c```", "A ```b  c```"),
    ],
    ids=[
        "span",
        "double-ticks",
        "unclosed",
        "runs-of-different-length",
        "over-a-line-break",
        "over-a-line-break-in-a-quote",
        "not-over-a-blank-line",
        "not-over-list-items",
        "escaped-tick",
        "escaped-backslash",
        "no-escapes-inside",
        "triple-ticks-in-a-line",
    ],
)
def test_an_inline_code_span_is_kept(content, expected):
    assert text.normalize_content(content) == expected


def _all_samples() -> list[str]:
    pieces = ["a  b", "`", "``", "```", "~~~", "\n", "\r\n", "> ", "- ", "    ", "\\", "#  "]
    return [
        first + second + third + fourth
        for first in pieces
        for second in pieces
        for third in pieces
        for fourth in pieces
    ]


def test_normalization_is_idempotent_and_never_lengthens():
    for content in _all_samples():
        normalized = text.normalize_content(content)

        assert text.normalize_content(normalized) == normalized, content
        assert len(normalized) <= len(content)
        assert normalized.replace(" ", "").lower() == content.replace(" ", "").lower()


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("", ""),
        ("plain", "plain"),
        ("**b** and *i* and __b__ and _i_", "b and i and b and i"),
        ("***both*** ~~gone~~ **_nested_**", "both gone nested"),
        ("**a *b* c**", "a b c"),
        ("**a `b` c**", "a b c"),
        ("snake_case_name a__init__b", "snake_case_name a__init__b"),
        ("__init__ and `__init__`", "init and __init__"),
        ("a * b * c", "a * b * c"),
        ("2 ** 3, ~5 and ~6", "2 ** 3, ~5 and ~6"),
        ("odd * star and _under", "odd * star and under"),
        ("`a_b_c * d*`", "a_b_c * d*"),
        ("`` `tick` ``", "`tick`"),
        ("```py\nx  = a_b_  # **c**\n```\nafter", "x  = a_b_  # **c**\nafter"),
        ("# Title\ntext", "Title\ntext"),
        ("#tag", "#tag"),
        ("> quote\n> > nested\n\nafter", "quote\nnested\n\nafter"),
        ("- a\n  - *b*\n1. c", "- a\n  - b\n1. c"),
        ("[text](https://e.com/a_b_c) x", "text x"),
        ("[w](https://e.com/a_(b)) c", "w c"),
        ("![alt](i.png)", "alt"),
        ("[no] (link) [x] [a](b c d)", "[no] (link) [x] [a](b c d)"),
        ("a] b", "a] b"),
        ("https://e.com/_a_b *https://e.com/_a*", "https://e.com/_a_b https://e.com/_a"),
        ("x<sup>2</sup> H<sub>2</sub>O", "x2 H2O"),
        ("vector<int> <ip> <b>x</b>", "vector<int> <ip> <b>x</b>"),
        (r"\*a\* \_b\_ \inf \[c\](d)", r"*a* _b_ \inf [c](d)"),
        ("a &lt; b &amp;lt; &#x41; &unknown;", "a < b &lt; A &unknown;"),
        ("`&lt;`", "&lt;"),
        ("a\r\n**b**\r\n", "a\r\nb"),
    ],
)
def test_plain_text_drops_the_markup(content, expected):
    assert text.plain_text(content) == expected


_N = MAX_NOTE_CONTENT_LENGTH
HOSTILE_PIECES = [
    "a  ",
    " ",
    "`",
    "``a `b ",
    "\\",
    "\n",
    "\r",
    "> ",
    "- ",
    "- a\n",
    "*",
    "*a ",
    "a* ",
    "_a b* ",
    "*a_ ",
    "~~a ",
    "[",
    "]",
    "[](",
    "](a ",
    "[](<",
    '[](a "',
    "<https:",
    "https://a_",
    "<",
    "&",
    "&#",
    "```\n",
    "~~~a\n",
    "#",
    "1",
    "\t",
]
HOSTILE = [
    *((piece * _N)[:_N] for piece in HOSTILE_PIECES),
    # every run of ticks has its own length
    " ".join("`" * size for size in range(1, 360)),
    "- " * (_N // 4) + "\n" * (_N // 2),
    ">" * (_N // 2) + "\n>" * (_N // 4),
    "[](" + " " * (_N - 3),
    "_a " * (_N // 6) + "b* " * (_N // 6),
    "[](" * (_N // 6) + "(a)" * (_N // 6),
    "a" + " " * (_N - 2) + "`",
]


@pytest.mark.parametrize("transform", [text.normalize_content, text.plain_text])
def test_hostile_content_is_processed_in_linear_time(transform):
    for content in HOSTILE:
        assert len(content) <= _N
        started = time.perf_counter()
        transform(content)
        assert time.perf_counter() - started < MAX_SECONDS, content[:20]
