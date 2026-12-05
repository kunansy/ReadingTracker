import datetime

import pytest
from fastapi import Response

from tracker.auth import cookies


TTL = datetime.timedelta(days=30)


def _set_cookie(response: Response) -> str:
    [header] = response.headers.getlist("set-cookie")
    return header


@pytest.mark.parametrize(
    ("is_secure", "name"),
    [(True, "__Host-tracker_session"), (False, "tracker_session")],
)
def test_cookie_name_carries_the_host_prefix_only_when_secure(is_secure, name):
    assert cookies.session_cookie_name(is_secure=is_secure) == name


def test_secure_session_cookie_attributes():
    response = Response()

    cookies.set_session_cookie(response, token="tok", ttl=TTL, is_secure=True)

    assert _set_cookie(response) == (
        "__Host-tracker_session=tok; HttpOnly; Max-Age=2592000; Path=/; "
        "SameSite=strict; Secure"
    )


def test_insecure_session_cookie_has_no_secure_attribute():
    response = Response()

    cookies.set_session_cookie(response, token="tok", ttl=TTL, is_secure=False)

    assert _set_cookie(response) == (
        "tracker_session=tok; HttpOnly; Max-Age=2592000; Path=/; SameSite=strict"
    )


def test_cleared_cookie_repeats_the_attributes_of_the_set_one():
    response = Response()

    cookies.clear_session_cookie(response, is_secure=True)

    assert _set_cookie(response) == (
        '__Host-tracker_session=""; HttpOnly; Max-Age=0; Path=/; SameSite=strict; Secure'
    )
