from enum import StrEnum, auto


class Theme(StrEnum):
    """The colour theme a client asks server-rendered graphics in."""

    light = auto()
    dark = auto()


DEFAULT_THEME = Theme.light
