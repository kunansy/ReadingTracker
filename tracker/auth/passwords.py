import asyncio
from typing import Final, Protocol

import argon2
from argon2.exceptions import InvalidHashError, VerificationError


# The hash of a random password nobody knows, checked when the user does not exist so
# that an unknown username costs the same time as a wrong password.
DUMMY_HASH: Final[str] = (
    "$argon2id$v=19$m=65536,t=3,p=4$YiIQ43yF+OWLByLs+LaiFg$"
    "girUGk9ctbxQ6nHOzLGmw5AEKr5pcVn9HzyiQ5dOusM"
)

# Each verification holds 64 MiB, and a worker serves every request on one event loop.
_MAX_PARALLEL_VERIFICATIONS: Final[int] = 2
_verifications = asyncio.Semaphore(_MAX_PARALLEL_VERIFICATIONS)


class Hasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool: ...


class Argon2Hasher:
    def __init__(self) -> None:
        self._hasher = argon2.PasswordHasher(
            time_cost=3,
            memory_cost=65536,
            parallelism=4,
            hash_len=32,
            salt_len=16,
            type=argon2.Type.ID,
        )

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except VerificationError, InvalidHashError:
            return False

    def needs_rehash(self, password_hash: str) -> bool:
        return self._hasher.check_needs_rehash(password_hash)


async def verify(hasher: Hasher, *, password_hash: str, password: str) -> bool:
    async with _verifications:
        return await asyncio.to_thread(hasher.verify, password_hash, password)
