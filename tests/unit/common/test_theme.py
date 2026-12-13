import pytest

from tracker.common.theme import Theme


def test_themes_are_pinned():
    assert [(theme.name, theme.value) for theme in Theme] == [
        ("light", "light"),
        ("dark", "dark"),
    ]


@pytest.mark.parametrize(
    ("value", "theme"), [("light", Theme.light), ("dark", Theme.dark)]
)
def test_theme_is_built_from_its_value(value, theme):
    assert Theme(value) is theme
    assert theme == value


@pytest.mark.parametrize("value", ["sepia", "Dark", "", "auto"])
def test_unknown_theme_is_rejected(value):
    with pytest.raises(ValueError, match="is not a valid Theme"):
        Theme(value)
