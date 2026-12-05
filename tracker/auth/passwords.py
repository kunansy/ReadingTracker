import asyncio
from typing import Final, Protocol

import argon2
from argon2.exceptions import InvalidHashError, VerificationError

from tracker.common.logger import logger


PARAMETERS: Final = argon2.Parameters(
    type=argon2.Type.ID,
    version=19,
    salt_len=16,
    hash_len=32,
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
)

# The hash of a random password nobody knows, checked when the user does not exist so
# that an unknown username costs the same time as a wrong password: it must stay
# hashed with PARAMETERS.
DUMMY_HASH: Final[str] = (
    "$argon2id$v=19$m=65536,t=3,p=4$YiIQ43yF+OWLByLs+LaiFg$"
    "girUGk9ctbxQ6nHOzLGmw5AEKr5pcVn9HzyiQ5dOusM"
)

# Each verification holds 64 MiB, and a worker serves every request on one event loop.
_MAX_PARALLEL_VERIFICATIONS: Final[int] = 2
# Logins are anonymous: without a cap a flood of them queues ahead of the owner's.
_MAX_WAITING_VERIFICATIONS: Final[int] = 8
MAX_PENDING_VERIFICATIONS: Final[int] = (
    _MAX_PARALLEL_VERIFICATIONS + _MAX_WAITING_VERIFICATIONS
)


class TooManyVerificationsError(Exception):
    pass


class _VerificationGate:
    def __init__(self) -> None:
        self._running = asyncio.Semaphore(_MAX_PARALLEL_VERIFICATIONS)
        self._pending = 0

    async def verify(self, hasher: Hasher, *, password_hash: str, password: str) -> bool:
        if self._pending >= MAX_PENDING_VERIFICATIONS:
            raise TooManyVerificationsError
        self._pending += 1
        try:
            await self._running.acquire()
        except BaseException:
            self._pending -= 1
            raise

        hashing = asyncio.ensure_future(
            asyncio.to_thread(hasher.verify, password_hash, password),
        )
        hashing.add_done_callback(self._release)
        # A cancelled login cannot stop its thread, so the slot stays taken until it ends.
        return await asyncio.shield(hashing)

    def _release(self, _hashing: asyncio.Future[bool]) -> None:
        self._running.release()
        self._pending -= 1


class Hasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool: ...


class Argon2Hasher:
    def __init__(self) -> None:
        self._hasher = argon2.PasswordHasher.from_parameters(PARAMETERS)

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except VerificationError:
            return False
        except InvalidHashError:
            logger.error("Stored password hash is invalid")
            return False


_gate = _VerificationGate()


async def verify(hasher: Hasher, *, password_hash: str, password: str) -> bool:
    """Raise TooManyVerificationsError instead of queueing behind a full gate."""
    return await _gate.verify(hasher, password_hash=password_hash, password=password)
