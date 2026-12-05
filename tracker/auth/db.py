import datetime
from dataclasses import dataclass
from uuid import UUID

import sqlalchemy.sql as sa

from tracker.common import database
from tracker.common.logger import logger
from tracker.models import models


@dataclass(frozen=True, slots=True)
class User:
    user_id: UUID
    username: str
    password_hash: str


async def find_user(*, username: str) -> User | None:
    stmt = sa.select(
        models.Users.c.user_id,
        models.Users.c.username,
        models.Users.c.password_hash,
    ).where(models.Users.c.username == username)

    async with database.session() as ses:
        row = (await ses.execute(stmt)).one_or_none()

    if row is None:
        return None
    return User(
        user_id=UUID(str(row.user_id)),
        username=row.username,
        password_hash=row.password_hash,
    )


async def add_user(
    *,
    username: str,
    password_hash: str,
    created_at: datetime.datetime,
) -> UUID:
    user_id = models.generate_id()
    stmt = models.Users.insert().values(
        user_id=user_id,
        username=username,
        password_hash=password_hash,
        created_at=created_at,
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_inserted_one(result, entity="User")

    logger.info("User %r added", username)
    return UUID(user_id)


async def set_password(*, username: str, password_hash: str) -> None:
    stmt = (
        models.Users.update()
        .where(models.Users.c.username == username)
        .values(password_hash=password_hash)
    )

    async with database.session() as ses:
        result = await ses.execute(stmt)

    database.check_updated_one(result, entity="User", entity_id=username)

    logger.info("Password of user %r changed", username)
