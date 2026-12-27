import pytest

from tracker_mcp import config


ENVIRONMENT = {
    "TRACKER_URL": "https://tracker.test",
    "TRACKER_USERNAME": "claude",
    "TRACKER_PASSWORD": "a-long-test-password",
}


def test_reads_the_variables_and_is_read_only_by_default():
    settings = config.from_env(ENVIRONMENT)

    assert settings == config.Config(
        base_url="https://tracker.test",
        username="claude",
        password="a-long-test-password",
        is_read_only=True,
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [("true", True), ("", True), ("false", False)],
)
def test_reads_whether_the_server_is_read_only(value, expected):
    settings = config.from_env({**ENVIRONMENT, "TRACKER_READ_ONLY": value})

    assert settings.is_read_only is expected


@pytest.mark.parametrize("value", ["0", "no", "False", "FALSE", " false", "off", "1"])
def test_refuses_a_read_only_value_that_is_not_true_or_false(value):
    with pytest.raises(
        config.ConfigError, match=r"^TRACKER_READ_ONLY must be true or false$"
    ):
        config.from_env({**ENVIRONMENT, "TRACKER_READ_ONLY": value})


def test_drops_the_trailing_slash_of_the_url():
    settings = config.from_env({**ENVIRONMENT, "TRACKER_URL": "https://tracker.test/"})

    assert settings.base_url == "https://tracker.test"


def test_repr_hides_the_password():
    assert "a-long-test-password" not in repr(config.from_env(ENVIRONMENT))


@pytest.mark.parametrize("name", sorted(ENVIRONMENT))
@pytest.mark.parametrize("missing", ["absent", "empty"])
def test_refuses_a_missing_variable(name, missing):
    environ = {**ENVIRONMENT, name: ""}
    if missing == "absent":
        del environ[name]

    with pytest.raises(config.ConfigError, match=f"^{name} is not set$"):
        config.from_env(environ)


@pytest.mark.parametrize(
    "url",
    ["http://localhost:8000", "http://127.0.0.1:8000", "http://[::1]:8000"],
)
def test_accepts_plain_http_for_a_loopback_host(url):
    assert config.from_env({**ENVIRONMENT, "TRACKER_URL": url}).base_url == url


@pytest.mark.parametrize(
    "url",
    ["http://tracker.test", "http://localhost.evil.test", "http://10.0.0.1:8000"],
)
def test_refuses_plain_http_for_another_host(url):
    with pytest.raises(config.ConfigError, match="must use https"):
        config.from_env({**ENVIRONMENT, "TRACKER_URL": url})


@pytest.mark.parametrize(
    "url",
    [
        "tracker.test",
        "ftp://tracker.test",
        "https://",
        "http://[bad",
        "http://localhost:abc",
        "https://tracker.test:99999",
    ],
)
def test_refuses_what_is_not_an_http_url(url):
    with pytest.raises(config.ConfigError, match=r"must be an http\(s\) URL"):
        config.from_env({**ENVIRONMENT, "TRACKER_URL": url})


@pytest.mark.parametrize(
    "url",
    [
        "https://user:secret@tracker.test",
        "https://tracker.test?next=1",
        "https://tracker.test#top",
    ],
)
def test_refuses_a_url_with_credentials_query_or_fragment(url):
    with pytest.raises(config.ConfigError, match="only a scheme, a host and a path"):
        config.from_env({**ENVIRONMENT, "TRACKER_URL": url})
