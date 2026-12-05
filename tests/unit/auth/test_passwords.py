import asyncio
import threading

import pytest

from tracker.auth import passwords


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


def test_dummy_hash_matches_the_current_parameters(hasher):
    assert hasher.needs_rehash(passwords.DUMMY_HASH) is False


def test_dummy_hash_is_checked_like_a_real_one(hasher):
    assert hasher.verify(passwords.DUMMY_HASH, "password") is False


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


async def test_verifications_are_bounded():
    running = 0
    peak = 0
    lock = threading.Lock()
    release = threading.Event()

    class _BlockingHasher(_RecordingHasher):
        def verify(self, password_hash: str, password: str) -> bool:
            nonlocal running, peak
            with lock:
                running += 1
                peak = max(peak, running)
            release.wait(timeout=5)
            with lock:
                running -= 1
            return True

    hasher = _BlockingHasher(result=True)
    tasks = [
        asyncio.create_task(passwords.verify(hasher, password_hash="h", password="p"))
        for _ in range(5)
    ]
    await asyncio.sleep(0.05)
    release.set()
    await asyncio.gather(*tasks)

    assert peak == 2
