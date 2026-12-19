from collections.abc import AsyncGenerator

import httpx
import pytest

from tests.unit.helpers import session_cookies
from tracker.main import app


@pytest.fixture
async def lenient_client() -> AsyncGenerator[httpx.AsyncClient]:
    """A client that turns an unhandled application error into the 500 a real server sends."""
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", cookies=session_cookies()
    ) as http:
        yield http
