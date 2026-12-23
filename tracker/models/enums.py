from decimal import Decimal
from enum import StrEnum, auto


class MaterialTypesEnum(StrEnum):
    book = auto()
    article = auto()
    course = auto()
    lecture = auto()
    audiobook = auto()


class TitleMatch(StrEnum):
    """How the titles answer a search: with every word of it, or only alike."""

    words = auto()
    similar = auto()


type MEANS = dict[MaterialTypesEnum, Decimal]


class AchievementKind(StrEnum):
    pages_total = auto()
    materials_completed = auto()
    notes_total = auto()
    repeats_total = auto()
    outlines_total = auto()
    reading_streak = auto()
    notes_streak = auto()
    repeat_streak = auto()
    best_day_pages = auto()
    best_day_notes = auto()
    week_reading_days = auto()
    week_pages = auto()
    week_notes = auto()
    week_repeats = auto()
    month_pages = auto()
    month_notes = auto()
    month_completed = auto()
    month_reading_days = auto()
