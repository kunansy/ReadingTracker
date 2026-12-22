import datetime as dt
from typing import Annotated
from uuid import UUID

from pydantic import Field, NonNegativeInt, PositiveInt

from tracker.common.schemas import CustomBaseModel
from tracker.models import enums


MAX_SEEN_ACHIEVEMENTS = 100


class LadderItem(CustomBaseModel):
    kind: enums.AchievementKind
    value: NonNegativeInt
    level: NonNegativeInt
    last_threshold: PositiveInt | None
    last_earned_at: dt.date | None
    next_threshold: PositiveInt


class PeriodThresholdItem(CustomBaseModel):
    threshold: PositiveInt
    earned_at: dt.date | None


class PeriodItem(CustomBaseModel):
    kind: enums.AchievementKind
    period: dt.date
    value: NonNegativeInt
    thresholds: list[PeriodThresholdItem]


class UnseenItem(CustomBaseModel):
    achievement_id: UUID
    kind: enums.AchievementKind
    threshold: PositiveInt
    period: dt.date | None
    earned_at: dt.date


class GetAchievementsResponse(CustomBaseModel):
    ladders: list[LadderItem]
    periods: list[PeriodItem]
    unseen: list[UnseenItem]


class MarkAchievementsSeenRequest(CustomBaseModel):
    achievement_ids: Annotated[
        list[UUID],
        Field(min_length=1, max_length=MAX_SEEN_ACHIEVEMENTS),
    ]


class MarkAchievementsSeenResponse(CustomBaseModel):
    seen: PositiveInt
