import datetime as dt
from collections.abc import Sequence
from uuid import UUID

import sqlalchemy.sql as sa
from sqlalchemy.dialects.postgresql import insert

from tracker.common import database
from tracker.common.schemas import CustomBaseModel
from tracker.models import enums, models


UNIQUE_CONSTRAINT = "uix_achievements_kind_threshold_period"


class Achievement(CustomBaseModel):
    achievement_id: UUID
    kind: enums.AchievementKind
    threshold: int
    period: dt.date | None
    earned_at: dt.date
    seen_at: dt.datetime | None


class NewAchievement(CustomBaseModel):
    kind: enums.AchievementKind
    threshold: int
    period: dt.date | None
    earned_at: dt.date
    seen_at: dt.datetime | None


async def list_achievements() -> list[Achievement]:
    stmt = sa.select(models.Achievements).order_by(
        models.Achievements.c.earned_at,
        models.Achievements.c.threshold,
        models.Achievements.c.kind,
        models.Achievements.c.achievement_id,
    )

    async with database.session() as ses:
        return [
            Achievement.model_validate(row, from_attributes=True)
            for row in (await ses.execute(stmt)).all()
        ]


async def insert_achievements(achievements: Sequence[NewAchievement]) -> int:
    """Store the achievements not stored yet and count them."""
    if not achievements:
        return 0

    values = [achievement.model_dump() for achievement in achievements]
    # Fewer rows than values is expected: a concurrent award stores the same achievements.
    stmt = (
        insert(models.Achievements)
        .values(values)
        .on_conflict_do_nothing(constraint=UNIQUE_CONSTRAINT)
    )

    # At REPEATABLE READ a row committed by a concurrent award is a serialization error
    # instead of a skipped conflict.
    async with database.session(
        isolation_level=database.IsolationLevel.READ_COMMITTED,
    ) as ses:
        result = await ses.execute(stmt)

    return database.affected_rows(result)


async def mark_seen(*, achievement_ids: Sequence[UUID], seen_at: dt.datetime) -> None:
    stmt = (
        models.Achievements.update()
        .values(seen_at=seen_at)
        .where(models.Achievements.c.achievement_id.in_(achievement_ids))
        .where(models.Achievements.c.seen_at.is_(None))
    )

    async with database.transaction(
        isolation_level=database.IsolationLevel.READ_COMMITTED,
    ) as ses:
        result = await ses.execute(stmt)
        if database.affected_rows(result) != len(achievement_ids):
            msg = "Some achievements are missing or already seen"
            raise database.ConflictException(msg)
