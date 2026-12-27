import base64
import datetime
from decimal import Decimal
from types import SimpleNamespace

import orjson
import pytest

from tests.unit.helpers import compile_sql, make_material, uid
from tests.unit.materials.helpers import fake_session_factory
from tracker.common import database, pagination
from tracker.materials import db
from tracker.models import enums


TODAY = datetime.date(2024, 3, 10)
BOOK = enums.MaterialTypesEnum.book
ARTICLE = enums.MaterialTypesEnum.article
NO_FILTERS = {"material_type": "", "tags": "", "title_query": "", "author": ""}


def _decode(token: str) -> dict:
    return orjson.loads(base64.urlsafe_b64decode(token.partition(".")[0]))


def _queue_item(material, **expectations) -> db.QueueItem:
    item = db.QueueItem.model_validate(material, from_attributes=True)
    return item.model_copy(update=expectations)


def _row(material, *, cursor="cursor") -> SimpleNamespace:
    return SimpleNamespace(**material.model_dump(), cursor=cursor)


class _QueueSession:
    """Answers the statement of the page with `rows` and the count with `total`."""

    def __init__(self) -> None:
        self.rows: list[SimpleNamespace] = []
        self.total = 0
        self.executed: list[str] = []

    async def execute(self, stmt):
        self.executed.append(compile_sql(stmt))
        return SimpleNamespace(all=lambda: self.rows)

    async def scalar(self, _stmt):
        return self.total


@pytest.fixture
def queue(mocker):
    session = _QueueSession()
    mocker.patch.object(database, "session", fake_session_factory(session))
    return session


@pytest.fixture
def means(mocker):
    return mocker.patch.object(
        db,
        "get_means",
        mocker.AsyncMock(return_value={BOOK: Decimal(20)}),
    )


async def test_every_material_is_expected_as_if_started_today(queue, means):
    means.return_value = {BOOK: Decimal(20), ARTICLE: Decimal("2.5")}
    book = make_material(material_id=uid(1), pages=100, material_type=BOOK)
    article = make_material(material_id=uid(2), pages=10, material_type=ARTICLE)
    queue.rows, queue.total = [_row(book), _row(article)], 2

    page = await db.get_queue_page(today=TODAY, params=pagination.PageParams())

    assert page == db.MaterialsPage(
        items=[
            _queue_item(
                book,
                expected_mean=20,
                expected_duration=5,
                expected_completion_date=datetime.date(2024, 3, 14),
            ),
            _queue_item(
                article,
                # 2.5 a day rounds to 2
                expected_mean=2,
                expected_duration=5,
                expected_completion_date=datetime.date(2024, 3, 14),
            ),
        ],
        next_token=None,
        total_count=2,
        title_match=None,
    )


async def test_queue_is_read_in_sort_key_order_by_default_desc(queue, means):
    await db.get_queue_page(today=TODAY, params=pagination.PageParams(page_size=7))

    [sql] = queue.executed
    assert sql.endswith(
        "FROM materials WHERE materials.started_at IS NULL "
        'ORDER BY materials.sort_key COLLATE "C" DESC LIMIT 8',
    )


async def test_empty_queue_gives_empty_page_without_token(queue, means):
    page = await db.get_queue_page(today=TODAY, params=pagination.PageParams())

    assert page == db.MaterialsPage(items=[], next_token=None, total_count=0)


@pytest.mark.parametrize(
    ("pages", "mean", "expected_mean", "expected_end", "expected_duration"),
    [
        (0, Decimal(20), 20, TODAY, 1),
        (1, Decimal(20), 20, TODAY, 1),
        (20, Decimal(20), 20, TODAY, 1),
        (21, Decimal(20), 20, datetime.date(2024, 3, 11), 2),
        (40, Decimal(20), 20, datetime.date(2024, 3, 11), 2),
        (105, Decimal(39), 39, datetime.date(2024, 3, 12), 3),
        (100, Decimal("33.33"), 33, datetime.date(2024, 3, 13), 4),
        (78, Decimal("38.6"), 39, datetime.date(2024, 3, 11), 2),
        (79, Decimal("39.4"), 39, datetime.date(2024, 3, 12), 3),
        (410, Decimal("40.4"), 40, datetime.date(2024, 3, 20), 11),
        (366, Decimal(1), 1, datetime.date(2025, 3, 10), 366),
    ],
    ids=[
        "zero-pages",
        "one-page",
        "exactly-one-day",
        "a-page-over-one-day",
        "exactly-two-days",
        "a-part-of-the-last-day",
        "fractional-mean",
        "mean-rounds-up",
        "mean-rounds-down",
        "rounded-up-mean-would-take-a-day-less",
        "crosses-year",
    ],
)
def test_expected_duration_is_the_fewest_days_with_the_start_day(
    pages,
    mean,
    expected_mean,
    expected_end,
    expected_duration,
):
    item = db._to_queue_item(make_material(pages=pages), mean=mean, today=TODAY)

    assert item.expected_mean == expected_mean
    assert item.expected_duration == expected_duration
    assert item.expected_completion_date == expected_end


@pytest.mark.parametrize("mean", [None, Decimal(0), Decimal("0.00"), Decimal("0.4")])
def test_nothing_is_expected_without_a_whole_amount_a_day(mean):
    material = make_material(pages=100)

    item = db._to_queue_item(material, mean=mean, today=TODAY)

    assert item == _queue_item(material)
    assert (item.expected_mean, item.expected_duration) == (None, None)
    assert item.expected_completion_date is None


async def test_material_of_a_type_never_read_has_no_expectations(queue, means):
    queue.rows, queue.total = [_row(make_material(material_type=ARTICLE))], 1

    page = await db.get_queue_page(today=TODAY, params=pagination.PageParams())

    [item] = page.items
    assert item.expected_mean is None


async def test_next_token_carries_only_the_cursor(queue, means):
    material = make_material(pages=100)
    queue.rows = [_row(material), _row(material, cursor="next-cursor")]
    queue.total = 5

    page = await db.get_queue_page(today=TODAY, params=pagination.PageParams(page_size=1))

    assert page.total_count == 5
    assert _decode(page.next_token) == {
        "v": 1,
        "params": {"order": "desc", "max_items": "1", **NO_FILTERS},
        "continue_from": {"cursor": "next-cursor"},
    }


async def test_next_page_continues_from_the_cursor_of_the_token(queue, means):
    token = pagination.encode_next_token(
        {"order": "desc", "max_items": "20", **NO_FILTERS},
        {"cursor": "next-cursor"},
    )

    await db.get_queue_page(today=TODAY, params=pagination.PageParams(next_token=token))

    [sql] = queue.executed
    assert """(materials.sort_key COLLATE "C") <= 'next-cursor'""" in sql


@pytest.mark.parametrize(
    "token_params",
    [
        {"order": "desc", "max_items": "21", **NO_FILTERS},
        # the listing with the chained dates issued such tokens
        {"order": "desc", "max_items": "20", "start_date": ""},
    ],
    ids=["another-page-size", "former-listing"],
)
async def test_token_of_another_request_is_rejected(queue, means, token_params):
    token = pagination.encode_next_token(token_params, {"cursor": "c"})

    with pytest.raises(database.InvalidNextTokenException, match=r"^Invalid nextToken$"):
        await db.get_queue_page(
            today=TODAY, params=pagination.PageParams(next_token=token)
        )

    assert queue.executed == []
