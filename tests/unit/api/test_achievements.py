import datetime
import uuid

import pytest

from tracker.achievements import db, service
from tracker.common import database
from tracker.models.enums import AchievementKind as K


BASE = "/api/v1/system/achievements"
TODAY = datetime.date(2024, 3, 15)
NOW = datetime.datetime(2024, 3, 15, 12, 30)
MONDAY = datetime.date(2024, 3, 11)
ACHIEVEMENT_ID = uuid.UUID("018e0000-0000-7000-8000-000000000001")
OTHER_ID = uuid.UUID("018e0000-0000-7000-8000-000000000002")

STATE = service.Achievements(
    ladders=[
        service.LadderState(
            kind=K.notes_total,
            value=7,
            level=2,
            last_threshold=5,
            last_earned_at=TODAY,
            next_threshold=10,
        ),
        service.LadderState(
            kind=K.best_day_pages,
            value=0,
            level=0,
            last_threshold=None,
            last_earned_at=None,
            next_threshold=1,
        ),
    ],
    periods=[
        service.PeriodState(
            kind=K.week_notes,
            period=MONDAY,
            value=2,
            thresholds=[
                service.PeriodThreshold(threshold=1, earned_at=MONDAY),
                service.PeriodThreshold(threshold=3, earned_at=None),
            ],
        ),
    ],
    unseen=[
        db.Achievement(
            achievement_id=ACHIEVEMENT_ID,
            kind=K.notes_total,
            threshold=5,
            period=None,
            earned_at=TODAY,
            seen_at=None,
        ),
    ],
)
STATE_JSON = {
    "ladders": [
        {
            "kind": "notes_total",
            "value": 7,
            "level": 2,
            "last_threshold": 5,
            "last_earned_at": "2024-03-15",
            "next_threshold": 10,
        },
        {
            "kind": "best_day_pages",
            "value": 0,
            "level": 0,
            "last_threshold": None,
            "last_earned_at": None,
            "next_threshold": 1,
        },
    ],
    "periods": [
        {
            "kind": "week_notes",
            "period": "2024-03-11",
            "value": 2,
            "thresholds": [
                {"threshold": 1, "earned_at": "2024-03-11"},
                {"threshold": 3, "earned_at": None},
            ],
        },
    ],
    "unseen": [
        {
            "achievement_id": str(ACHIEVEMENT_ID),
            "kind": "notes_total",
            "threshold": 5,
            "period": None,
            "earned_at": "2024-03-15",
        },
    ],
}


@pytest.fixture
def layer(mocker):
    return {
        "get_achievements": mocker.patch.object(
            service, "get_achievements", mocker.AsyncMock(return_value=STATE)
        ),
        "award": mocker.patch.object(
            service, "award", mocker.AsyncMock(return_value=STATE)
        ),
        "mark_seen": mocker.patch.object(db, "mark_seen", mocker.AsyncMock()),
    }


@pytest.fixture
def now(dependency_overrides):
    dependency_overrides[database.utcnow] = lambda: NOW
    return NOW


async def test_achievements_are_read_for_today(client, layer, frozen_now):
    response = await client.get(BASE)

    assert response.status_code == 200
    assert response.json() == STATE_JSON
    layer["get_achievements"].assert_awaited_once_with(today=frozen_now.date())
    layer["award"].assert_not_awaited()


async def test_award_stores_and_reports_the_achievements(client, layer, now):
    response = await client.post(f"{BASE}/award")

    assert response.status_code == 200
    assert response.json() == STATE_JSON
    layer["award"].assert_awaited_once_with(now=now)
    layer["get_achievements"].assert_not_awaited()


async def test_seen_marks_the_given_achievements_once_each(client, layer, now):
    ids = [str(OTHER_ID), str(ACHIEVEMENT_ID), str(OTHER_ID)]

    response = await client.post(f"{BASE}/seen", json={"achievement_ids": ids})

    assert response.status_code == 200
    assert response.json() == {"seen": 2}
    layer["mark_seen"].assert_awaited_once_with(
        achievement_ids=[ACHIEVEMENT_ID, OTHER_ID],
        seen_at=now,
    )


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"achievement_ids": []},
        {"achievement_ids": ["not-a-uuid"]},
        {"achievement_ids": [str(uuid.uuid4()) for _ in range(101)]},
    ],
    ids=["missing", "empty", "not-uuid", "too-many"],
)
async def test_seen_rejects_a_wrong_list(client, layer, body):
    response = await client.post(f"{BASE}/seen", json=body)

    assert response.status_code == 422
    layer["mark_seen"].assert_not_awaited()


async def test_seen_accepts_the_longest_list(client, layer):
    ids = [str(uuid.uuid4()) for _ in range(100)]

    response = await client.post(f"{BASE}/seen", json={"achievement_ids": ids})

    assert response.json() == {"seen": 100}


async def test_seen_of_a_missing_achievement_is_a_conflict(client, layer):
    layer["mark_seen"].side_effect = database.ConflictException(
        "Some achievements are missing or already seen"
    )

    response = await client.post(
        f"{BASE}/seen", json={"achievement_ids": [str(ACHIEVEMENT_ID)]}
    )

    assert response.status_code == 409
