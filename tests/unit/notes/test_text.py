import time
from pathlib import Path
from textwrap import dedent

import orjson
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

# The slowest input takes a fraction of a second, a quadratic pass takes minutes.
MAX_SECONDS = 2
# The cases frontend/src/utils/formula.test.ts reads too.
FORMULA_CASES = orjson.loads(
    (Path(__file__).parents[2] / "fixtures" / "formulas.json").read_bytes(),
)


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
        ("https://e.com/_a_/ x", "https://e.com/_a_/ x"),
        ("HTTP://e.com", "HTTP://e.com"),
        ("www.e.com/a x", "www.e.com/a x"),
        ("https is a protocol", "Https is a protocol"),
        ("www is a prefix", "Www is a prefix"),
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
        "url",
        "url-in-upper-case",
        "url-without-a-scheme",
        "not-a-url",
        "not-a-url-without-a-scheme",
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
        ("> -   a  b", "> -   a b"),
        ("> - a  b\n>   - c", "> - a b\n>   - c"),
        ("1.  a  b", "1.  a b"),
        ("-   a  b\n  - c  d", "-   a b\n  - c d"),
        ("12)  a  b", "12)  a b"),
        ("-1  + 2", "-1 + 2"),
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
        "spaces-after-a-list-marker",
        "ordered-list-with-a-bracket",
        "not-a-list-marker",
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
        "```diff\n- ```\n+a  =  1\n```",
        "```\n1. ```\na  b\n```",
        "```\n> ```\na  b\n```",
        "```\n    ```\na  b\n```",
        "```\n\t```\na  b\n```",
        "> ```\n> > ```\n> a  b\n> ```",
        "> - ```\n  x  =  *a*\n  ```\n\nb  c",
        "> - ```\n>   a\nb  c",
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
        "list-marker-before-a-fence-inside",
        "ordered-marker-before-a-fence-inside",
        "quoted-fence-inside",
        "indented-fence-inside",
        "fence-after-a-tab-inside",
        "deeper-quoted-fence-inside",
        "in-a-list-in-a-quote-with-lazy-lines",
        "in-a-list-in-a-quote-with-a-lazy-line-without-an-indentation",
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
        ("```\na  b\n   ```\nc  d", "```\na  b\n   ```\nc d"),
        ("- ```\n  a  b\n  ```\nc  d", "- ```\n  a  b\n  ```\nc d"),
        ("> ```\n> a  b\nc  d", "> ```\n> a  b\nc d"),
        ("> ```\n> a  b\n\nc  d", "> ```\n> a  b\n\nc d"),
        ("> - ```\n>   a  b\n\n  c  d", "> - ```\n>   a  b\n\n  c d"),
        ("> - ```\n  a  b\n```\nc  d\n```\ne  f", "> - ```\n  a  b\n```\nc  d\n```\ne f"),
        ("> > - ```\n> >   a  b\n>\n> c  d", "> > - ```\n> >   a  b\n>\n> c d"),
        ("> > ```\n> > a  b\n> c  d", "> > ```\n> > a  b\n> c d"),
        ("> ```\n> a  b\n```\nc  d\n```\ne  f", "> ```\n> a  b\n```\nc  d\n```\ne f"),
    ],
    ids=[
        "after-the-fence",
        "tick-in-the-info-is-no-fence",
        "after-a-lazy-line",
        "after-a-fence-closed-with-three-spaces",
        "after-a-fence-opened-on-the-marker-line",
        "after-a-quote-with-an-unclosed-fence",
        "after-a-blank-line-and-an-unclosed-fence",
        "after-a-blank-line-and-an-unclosed-fence-in-a-list",
        "after-a-fence-that-follows-an-unclosed-one-in-a-list",
        "in-the-outer-quote-after-an-unclosed-fence-in-a-list",
        "in-the-outer-quote-after-an-unclosed-fence",
        "after-a-fence-that-follows-an-unclosed-one",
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
        ("A ` b\n# `c  d`  e", "A ` b\n# `c  d` e"),
        ("# A ` b\nc `d  e`  f", "# A ` b\nc `d  e` f"),
        ("A ` b\n| `c  d` |  e", "A ` b\n| `c  d` | e"),
        ("A ` b\n1. `c  d`  e", "A ` b\n1. `c  d` e"),
        ("A `b  c\n-1  + 2`  d", "A `b  c\n-1  + 2` d"),
        ("A `b  c\n*d*  e`  f", "A `b  c\n*d*  e` f"),
        ("A `b  c\n#tag  d`  e", "A `b  c\n#tag  d` e"),
        ("A `b  c\n1.5  d`  e", "A `b  c\n1.5  d` e"),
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
        "not-into-a-heading",
        "not-out-of-a-heading",
        "not-into-a-table-row",
        "not-into-an-ordered-item",
        "over-a-line-with-a-negative-number",
        "over-a-line-with-emphasis",
        "over-a-line-with-a-tag",
        "over-a-line-with-a-fraction",
    ],
)
def test_an_inline_code_span_is_kept(content, expected):
    assert text.normalize_content(content) == expected


def _all_samples() -> list[str]:
    pieces = [
        "a  b",
        "`",
        "``",
        "```",
        "~~~",
        "\n",
        "\r\n",
        "> ",
        "- ",
        "    ",
        "\\",
        "#  ",
        "\t",
        "1. ",
        "| ",
        "$",
        "*a* ",
    ]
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


def test_plain_text_never_lengthens():
    for content in _all_samples():
        assert len(text.plain_text(content)) <= len(content), content


@pytest.mark.parametrize(
    "content",
    ["a  b_c_ *d*", "x = [a](b)  # **c**\n  $y$ &amp; <sup>"],
)
def test_plain_text_keeps_what_is_inside_a_fence(content):
    assert text.plain_text(f"```\n{content}\n```") == content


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
        ("odd * star and _under", "odd * star and _under"),
        ("`a_b_c * d*`", "a_b_c * d*"),
        ("`` `tick` ``", "`tick`"),
        ("```py\nx  = a_b_  # **c**\n```\nafter", "x  = a_b_  # **c**\nafter"),
        ("# Title\ntext", "Title\ntext"),
        ("#tag", "#tag"),
        ("> # Title\n> *text*", "Title\ntext"),
        ("- # Title", "- Title"),
        ("   # Title", "Title"),
        ("    # install deps", "# install deps"),
        ("text\n\n\t# x", "text\n\n\t# x"),
        ("text\n## *Title* `c`\n*more*", "text\nTitle c\nmore"),
        ("> quote\n> > nested\n\nafter", "quote\nnested\n\nafter"),
        ("- a\n  - *b*\n1. c", "- a\n  - b\n1. c"),
        ("[text](https://e.com/a_b_c) x", "text x"),
        ("[w](https://e.com/a_(b)) c", "w c"),
        ("![alt](i.png)", "alt"),
        ("[no] (link) [x] [a](b c d)", "[no] (link) [x] [a](b c d)"),
        ("a] b", "a] b"),
        ("https://e.com/_a_b *https://e.com/_a*", "https://e.com/_a_b https://e.com/_a"),
        ("x<sup>2</sup> H<sub>2</sub>O", "x<sup>2</sup> H<sub>2</sub>O"),
        ("vector<int> <ip> <b>x</b>", "vector<int> <ip> <b>x</b>"),
        (r"\*a\* \_b\_ \inf \[c\](d)", r"*a* _b_ \inf [c](d)"),
        ("a &lt; b &amp;lt; &#x41; &unknown;", "a < b &lt; A &unknown;"),
        ("`&lt;`", "&lt;"),
        ("&Eacute; &AMP; &#X41; &#xD7;", "É & A ×"),
        ("Https://e.com/_a_/ and HTTP://e.com/_b_", "Https://e.com/_a_/ and HTTP://e.com/_b_"),
        ("a\r\n**b**\r\n", "a\r\nb"),
        (r"$10^{-23}$ m $\mathrm{H_2O}$", r"$10^{-23}$ m $\mathrm{H_2O}$"),
        ("int *p = &x;", "int *p = &x;"),
        ("**a and *b*", "**a and b"),
        ("***a** b*", "a b"),
        ("*a **b***", "a b"),
        ("*a\n\nb*", "*a\n\nb*"),
        ("*a\r\n\r\nb*", "*a\r\n\r\nb*"),
        ("*a\nb*", "a\nb"),
        ("~~a and b", "~~a and b"),
        ("_**a**_ and **_b_**", "a and b"),
        ("f(*args, **kwargs)", "f(*args, **kwargs)"),
        ("**Горутин**ы и **канал**ом", "Горутины и каналом"),
        ("до**жир** a*b*c", "дожир a*b*c"),
        ("x**2 + y**2", "x2 + y2"),
        ("a\\\nb", "a\nb"),
        ("a\\\r\nb", "a\r\nb"),
        ("a\\\\\nb", "a\\\nb"),
        ("`a\\\nb`", "a\\\nb"),
        ("> ```\n> *a*\n*b*", "> *a*\nb"),
    ],
)
def test_plain_text_drops_the_markup(content, expected):
    assert text.plain_text(content) == expected


@pytest.mark.parametrize(
    "content",
    [
        "$x_{i}$ and $y_{j}$",
        r"$\{1, 2\}$",
        "$f^{*}(x)$ and $g^{*}(x)$",
        r"$$a \\ b\, c$$",
        "$$\n\\sum_{i} *x*\n$$",
        r"$a \$ *b*$",
        "$$\n*a* `x` *b*\n$$",
        "text\n   $$ *a* `x` $$  \nb",
    ],
)
def test_plain_text_keeps_a_formula(content):
    assert text.plain_text(content) == content


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("$5 and *b* $10", "$5 and b $10"),
        ("$ *a*$", "$ a$"),
        ("$*a* $", "$a $"),
        ("$a\n*b*$", "$a\nb$"),
        ("$a `*b*$`", "$a *b*$"),
        (r"\$*a*$", "$a$"),
        ("$$ $$ *a*", "$$ $$ a"),
        ("$$a\n\n*b*$$", "$$a\n\nb$$"),
        ("*a $x_1$ b*", "a $x_1$ b"),
        ("$a\\\n*b* c$", "$a\nb c$"),
        ("a $$*b* `x`$$", "a $$b x$$"),
    ],
    ids=[
        "prices",
        "space-after-the-opener",
        "space-before-the-closer",
        "line-break",
        "code-wins",
        "escaped-dollar",
        "empty",
        "blank-line",
        "inside-emphasis",
        "backslash-before-a-line-break",
        "tick-in-a-formula-inside-a-line",
    ],
)
def test_plain_text_next_to_dollars_is_unmarked(content, expected):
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
    "$",
    "$$",
    "$a ",
    "$$a ",
    "$$a\n",
    "\n#",
    "# `\n",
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
    "*" * (_N // 2) + "a* " * (_N // 6),
    "$$" + " " * (_N - 2),
]


@pytest.mark.parametrize("case", FORMULA_CASES, ids=lambda case: repr(case["src"]))
def test_formulas_are_found_as_on_the_frontend(case):
    found = [
        match["formula"].strip()
        for match in text._MARKUP.finditer(case["src"])
        if match["formula"]
    ]

    assert found == case["formulas"]


@pytest.mark.parametrize("content", HOSTILE, ids=range(len(HOSTILE)))
@pytest.mark.parametrize("transform", [text.normalize_content, text.plain_text])
def test_hostile_content_is_not_processed_in_quadratic_time(transform, content):
    assert len(content) <= _N

    started = time.process_time()
    transform(content)

    assert time.process_time() - started < MAX_SECONDS
