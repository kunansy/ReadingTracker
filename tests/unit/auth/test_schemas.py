import pytest
from pydantic import ValidationError

from tracker.auth import schemas


def test_username_is_trimmed_and_lowercased():
    request = schemas.LoginRequest(username="  Reader.One ", password="p")

    assert request.username == "reader.one"


def test_password_keeps_surrounding_whitespace():
    request = schemas.LoginRequest(username="reader", password="  pass word \n")

    assert request.password == "  pass word \n"


@pytest.mark.parametrize(
    "username",
    ["", "   ", "re ader", "reader@home", "читатель", "a" * 65, 5, None],
    ids=["empty", "blank", "space", "at-sign", "cyrillic", "too-long", "number", "null"],
)
def test_invalid_username_is_rejected(username):
    with pytest.raises(ValidationError, match="username"):
        schemas.LoginRequest(username=username, password="p")


def test_username_of_the_maximum_length_is_accepted():
    assert schemas.LoginRequest(username="a" * 64, password="p").username == "a" * 64


@pytest.mark.parametrize(
    "password", ["", "p" * 1025, None], ids=["empty", "long", "null"]
)
def test_invalid_password_is_rejected(password):
    with pytest.raises(ValidationError, match="password"):
        schemas.LoginRequest(username="reader", password=password)


def test_password_of_the_maximum_length_is_accepted():
    schemas.LoginRequest(username="reader", password="p" * 1024)


def test_unknown_field_is_rejected():
    with pytest.raises(ValidationError, match="remember"):
        schemas.LoginRequest(username="reader", password="p", remember=True)
