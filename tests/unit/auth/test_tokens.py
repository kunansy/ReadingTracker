import base64
import datetime
from uuid import UUID

import orjson
import pytest

from tracker.auth import tokens


SECRET = b"a-secret-of-at-least-32-characters!"
ISSUED_AT = datetime.datetime(2026, 1, 1, 10, 0, 0, tzinfo=datetime.UTC)
EXPIRES_AT = datetime.datetime(2026, 1, 31, 10, 0, 0, tzinfo=datetime.UTC)
SESSION = tokens.Session(
    user_id=UUID("018e9dbe-1d3d-7a5a-b437-9bfa65171b42"),
    username="reader",
    session_version=7,
    issued_at=ISSUED_AT,
    expires_at=EXPIRES_AT,
)
BEFORE_EXPIRY = EXPIRES_AT - datetime.timedelta(seconds=1)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _signed(payload: object) -> str:
    """A token with a valid signature over an arbitrary payload."""
    encoded = _b64(orjson.dumps(payload))
    return f"{encoded}.{_b64(tokens._signature(encoded, secret=SECRET))}"


def _payload(**overrides: object) -> dict[str, object]:
    return {
        "v": 2,
        "uid": str(SESSION.user_id),
        "sub": "reader",
        "sv": 7,
        "iat": 1767261600,
        "exp": 1769853600,
        **overrides,
    }


def test_signed_token_verifies_to_the_same_session():
    token = tokens.sign(SESSION, secret=SECRET)

    assert tokens.verify(token, secret=SECRET, now=BEFORE_EXPIRY) == SESSION


def test_token_format_is_pinned():
    payload, signature = tokens.sign(SESSION, secret=SECRET).split(".")

    assert orjson.loads(base64.urlsafe_b64decode(payload + "==")) == {
        "v": 2,
        "uid": "018e9dbe-1d3d-7a5a-b437-9bfa65171b42",
        "sub": "reader",
        "sv": 7,
        "iat": 1767261600,
        "exp": 1769853600,
    }
    assert len(base64.urlsafe_b64decode(signature + "=")) == 32
    assert "=" not in payload + signature


def test_hand_built_token_of_the_pinned_format_is_accepted():
    assert tokens.verify(_signed(_payload()), secret=SECRET, now=BEFORE_EXPIRY) == SESSION


def test_timestamps_do_not_depend_on_the_host_time_zone(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Tokyo")

    token = tokens.sign(SESSION, secret=SECRET)

    assert tokens.verify(token, secret=SECRET, now=BEFORE_EXPIRY) == SESSION


@pytest.mark.parametrize(
    "now",
    [EXPIRES_AT, EXPIRES_AT + datetime.timedelta(days=1)],
    ids=["at-expiry", "after-expiry"],
)
def test_expired_token_is_rejected(now):
    token = tokens.sign(SESSION, secret=SECRET)

    assert tokens.verify(token, secret=SECRET, now=now) is None


def test_token_signed_with_another_secret_is_rejected():
    token = tokens.sign(SESSION, secret=b"another-secret-of-at-least-32-chars")

    assert tokens.verify(token, secret=SECRET, now=BEFORE_EXPIRY) is None


def test_tampered_payload_is_rejected():
    _, signature = tokens.sign(SESSION, secret=SECRET).split(".")
    forged = _b64(orjson.dumps(_payload(sub="admin")))

    assert (
        tokens.verify(f"{forged}.{signature}", secret=SECRET, now=BEFORE_EXPIRY) is None
    )


def test_tampered_signature_is_rejected():
    payload, signature = tokens.sign(SESSION, secret=SECRET).split(".")
    flipped = ("A" if signature[0] != "A" else "B") + signature[1:]

    assert tokens.verify(f"{payload}.{flipped}", secret=SECRET, now=BEFORE_EXPIRY) is None


@pytest.mark.parametrize(
    "token",
    [
        "",
        "no-separator",
        ".",
        "payload.",
        ".signature",
        "payload.!!!not-base64!!!",
        "payload.a",
        "пейлоад.подпись",
        "a" * 1025,
    ],
    ids=[
        "empty",
        "no-separator",
        "only-separator",
        "no-signature",
        "no-payload",
        "bad-base64",
        "bad-padding",
        "non-ascii",
        "too-long",
    ],
)
def test_malformed_token_is_rejected(token):
    assert tokens.verify(token, secret=SECRET, now=BEFORE_EXPIRY) is None


@pytest.mark.parametrize(
    "payload",
    [
        _payload(v=3),
        _payload(v=1),
        _payload(v="2"),
        {key: value for key, value in _payload().items() if key != "sv"},
        _payload(sv="seven"),
        _payload(sv="7"),
        _payload(sv=7.0),
        _payload(sv=True),
        _payload(sv=None),
        {key: value for key, value in _payload().items() if key != "exp"},
        _payload(uid="not-a-uuid"),
        _payload(uid=5),
        _payload(exp="soon"),
        _payload(exp=10**18),
        _payload(iat=None),
        ["v", 1],
        "text",
        None,
    ],
    ids=[
        "future-version",
        "previous-version",
        "version-as-text",
        "no-session-version",
        "bad-session-version",
        "session-version-as-text",
        "session-version-as-float",
        "session-version-as-bool",
        "null-session-version",
        "missing-field",
        "bad-uuid",
        "uuid-as-number",
        "bad-timestamp",
        "huge-timestamp",
        "null-timestamp",
        "list",
        "string",
        "null",
    ],
)
def test_validly_signed_token_with_a_bad_payload_is_rejected(payload):
    assert tokens.verify(_signed(payload), secret=SECRET, now=BEFORE_EXPIRY) is None


def test_validly_signed_payload_that_is_not_json_is_rejected():
    encoded = _b64(b"not json")
    token = f"{encoded}.{_b64(tokens._signature(encoded, secret=SECRET))}"

    assert tokens.verify(token, secret=SECRET, now=BEFORE_EXPIRY) is None


def test_token_of_the_maximum_length_is_still_checked():
    token = "a" * 1023 + "."

    assert len(token) == 1024
    assert tokens.verify(token, secret=SECRET, now=BEFORE_EXPIRY) is None
