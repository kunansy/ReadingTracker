import asyncio
import logging
import threading
from collections.abc import AsyncGenerator

import argon2
import pytest

from tracker.auth import passwords
from tracker.common import settings


@pytest.fixture(scope="module")
def hasher() -> passwords.Argon2Hasher:
    return passwords.Argon2Hasher()


@pytest.fixture(scope="module")
def password_hash(hasher) -> str:
    return hasher.hash("correct horse battery staple")


def test_hash_is_argon2id_with_the_pinned_parameters(password_hash):
    assert password_hash.startswith("$argon2id$v=19$m=65536,t=3,p=4$")


def test_hash_is_salted(hasher, password_hash):
    assert hasher.hash("correct horse battery staple") != password_hash


def test_right_password_verifies(hasher, password_hash):
    assert hasher.verify(password_hash, "correct horse battery staple") is True


@pytest.mark.parametrize(
    "password",
    ["correct horse battery stapl", "correct horse battery staple ", ""],
    ids=["shorter", "trailing-space", "empty"],
)
def test_wrong_password_does_not_verify(hasher, password_hash, password):
    assert hasher.verify(password_hash, password) is False


@pytest.mark.parametrize("password_hash", ["", "not-a-hash", "$argon2id$v=19$broken"])
def test_malformed_hash_does_not_verify(hasher, password_hash):
    assert hasher.verify(password_hash, "password") is False


def test_malformed_hash_is_logged_at_error_without_the_hash(hasher, caplog):
    caplog.set_level(logging.DEBUG, logger=settings.LOGGER_NAME)

    hasher.verify("not-a-hash", "password")

    [record] = [r for r in caplog.records if r.name == settings.LOGGER_NAME]
    assert record.levelno == logging.ERROR
    assert "not-a-hash" not in record.getMessage()


def test_wrong_password_is_not_logged(hasher, password_hash, caplog):
    caplog.set_level(logging.DEBUG, logger=settings.LOGGER_NAME)

    hasher.verify(password_hash, "wrong")

    assert [r for r in caplog.records if r.name == settings.LOGGER_NAME] == []


def test_dummy_hash_is_hashed_with_the_current_parameters():
    assert argon2.extract_parameters(passwords.DUMMY_HASH) == passwords.PARAMETERS


def test_dummy_hash_is_checked_like_a_real_one(hasher, caplog):
    caplog.set_level(logging.DEBUG, logger=settings.LOGGER_NAME)

    assert hasher.verify(passwords.DUMMY_HASH, "password") is False
    assert [r for r in caplog.records if r.name == settings.LOGGER_NAME] == []


class _RecordingHasher:
    def __init__(self, *, result: bool) -> None:
        self._result = result
        self.calls: list[tuple[str, str]] = []
        self.threads: list[int] = []

    def hash(self, password: str) -> str:
        return f"hash:{password}"

    def verify(self, password_hash: str, password: str) -> bool:
        self.calls.append((password_hash, password))
        self.threads.append(threading.get_ident())
        return self._result


@pytest.mark.parametrize("result", [True, False])
async def test_verify_returns_the_hasher_verdict(result):
    hasher = _RecordingHasher(result=result)

    verdict = await passwords.verify(hasher, password_hash="hash", password="secret")

    assert verdict is result
    assert hasher.calls == [("hash", "secret")]


async def test_verify_runs_off_the_event_loop_thread():
    hasher = _RecordingHasher(result=True)

    await passwords.verify(hasher, password_hash="hash", password="secret")

    assert hasher.threads != [threading.get_ident()]


class _BlockingHasher(_RecordingHasher):
    """Keep every verification in its thread until the release."""

    def __init__(self) -> None:
        super().__init__(result=True)
        self.release = threading.Event()
        self.peak = 0
        self._running = 0
        self._lock = threading.Lock()
        self._loop = asyncio.get_running_loop()
        self._started = asyncio.Semaphore(0)

    def verify(self, password_hash: str, password: str) -> bool:
        with self._lock:
            self._running += 1
            self.peak = max(self.peak, self._running)
        self._loop.call_soon_threadsafe(self._started.release)
        self.release.wait(timeout=5)
        with self._lock:
            self._running -= 1
        return super().verify(password_hash, password)

    async def wait_started(self, count: int) -> None:
        for _ in range(count):
            await asyncio.wait_for(self._started.acquire(), timeout=5)


@pytest.fixture
async def blocking_hasher() -> AsyncGenerator[_BlockingHasher]:
    hasher = _BlockingHasher()
    yield hasher
    hasher.release.set()


@pytest.fixture
def admitted(mocker) -> list[tuple]:
    """The verifications the gate let through, known before their threads start."""
    calls: list[tuple] = []
    to_thread = asyncio.to_thread

    def record(*args):
        calls.append(args)
        return to_thread(*args)

    mocker.patch.object(passwords.asyncio, "to_thread", record)
    return calls


def _start_verifications(hasher: _BlockingHasher, count: int) -> list[asyncio.Task[bool]]:
    return [
        asyncio.create_task(passwords.verify(hasher, password_hash="h", password="p"))
        for _ in range(count)
    ]


async def test_verifications_are_bounded(blocking_hasher, admitted):
    tasks = _start_verifications(blocking_hasher, 5)
    await blocking_hasher.wait_started(2)
    admitted_at_once = len(admitted)

    blocking_hasher.release.set()
    await asyncio.gather(*tasks)

    assert admitted_at_once == 2
    assert blocking_hasher.peak == 2
    assert len(blocking_hasher.calls) == 5


async def test_verification_beyond_the_pending_limit_is_refused_without_hashing(
    blocking_hasher,
):
    pending = _start_verifications(blocking_hasher, passwords.MAX_PENDING_VERIFICATIONS)
    await blocking_hasher.wait_started(2)

    with pytest.raises(passwords.TooManyVerificationsError):
        await passwords.verify(blocking_hasher, password_hash="h", password="p")

    blocking_hasher.release.set()
    assert await asyncio.gather(*pending) == [True] * passwords.MAX_PENDING_VERIFICATIONS
    assert len(blocking_hasher.calls) == passwords.MAX_PENDING_VERIFICATIONS
    assert await passwords.verify(blocking_hasher, password_hash="h", password="p") is True


def test_pending_limit_is_pinned():
    assert passwords.MAX_PENDING_VERIFICATIONS == 10


async def test_cancelled_verification_keeps_its_slot_until_the_hashing_ends(
    blocking_hasher, admitted
):
    abandoned = _start_verifications(blocking_hasher, 2)
    await blocking_hasher.wait_started(2)
    for task in abandoned:
        task.cancel()
    await asyncio.gather(*abandoned, return_exceptions=True)

    [waiting] = _start_verifications(blocking_hasher, 1)
    # one turn of the loop: the new task reaches the gate
    await asyncio.sleep(0)
    admitted_while_both_slots_hash = len(admitted)
    blocking_hasher.release.set()

    assert await waiting is True
    # The other abandoned thread may finish after `waiting`: its slot frees only then.
    for _ in range(passwords._MAX_PARALLEL_VERIFICATIONS):
        await asyncio.wait_for(passwords._gate._running.acquire(), timeout=5)
    for _ in range(passwords._MAX_PARALLEL_VERIFICATIONS):
        passwords._gate._running.release()

    assert admitted_while_both_slots_hash == 2
    assert len(blocking_hasher.calls) == 3
    assert passwords._gate._pending == 0


async def test_verification_cancelled_in_the_queue_frees_its_place(
    blocking_hasher, admitted
):
    tasks = _start_verifications(blocking_hasher, 3)
    await blocking_hasher.wait_started(2)
    assert len(admitted) == 2

    tasks[2].cancel()
    await asyncio.gather(tasks[2], return_exceptions=True)
    blocking_hasher.release.set()
    await asyncio.gather(*tasks[:2])

    assert passwords._gate._pending == 0
