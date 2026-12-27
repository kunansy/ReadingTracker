from hypothesis import given, strategies as st

from tracker.notes import text


# Any text, and a text of the marks the parser looks for, which chance rarely puts together.
contents = st.text() | st.lists(
    st.sampled_from(
        [
            *"aБß1.)( \t\n\r>#-+*_~`$\\[]!&;",
            "  ",
            "a   b",
            "```",
            "~~~",
            "$$",
            "**",
            "\n\n",
            "- ",
            "1. ",
            "[a](b)",
            "https://e.com",
            "&amp;",
        ],
    ),
    max_size=30,
).map("".join)


@given(contents)
def test_normalized_content_stays_as_it_is(content):
    normalized = text.normalize_content(content)

    assert text.normalize_content(normalized) == normalized


@given(contents)
def test_normalized_content_is_not_longer(content):
    assert len(text.normalize_content(content)) <= len(content)


@given(contents)
def test_any_content_has_a_plain_text(content):
    plain = text.plain_text(content)

    assert plain == plain.strip()
