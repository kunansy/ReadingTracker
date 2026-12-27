import pytest

from tests.unit.helpers import patch_spec
from tests.unit.tracker_mcp.test_config import ENVIRONMENT
from tracker_mcp import __main__ as entry_point, config
from tracker_mcp.client import TrackerClient


def test_main_reports_a_bad_configuration_on_stderr(monkeypatch, capsys):
    monkeypatch.setattr(entry_point.os, "environ", {})
    serve = pytest.fail
    monkeypatch.setattr(entry_point, "serve", serve)

    assert entry_point.main() == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "tracker_mcp: TRACKER_URL is not set\n"


def test_main_serves_with_the_configuration_of_the_environment(monkeypatch, capsys):
    served = []

    async def serve(settings: config.Config) -> None:
        served.append(settings)

    monkeypatch.setattr(entry_point.os, "environ", ENVIRONMENT)
    monkeypatch.setattr(entry_point, "serve", serve)

    assert entry_point.main() == 0

    assert served == [config.from_env(ENVIRONMENT)]
    assert capsys.readouterr().out == ""


async def test_serve_runs_the_server_over_stdio_with_a_client_of_the_tracker(mocker):
    server = mocker.Mock(run_stdio_async=mocker.AsyncMock())
    build_server = patch_spec(mocker, entry_point, "build_server", return_value=server)

    await entry_point.serve(config.from_env(ENVIRONMENT))

    (api,) = build_server.call_args.args
    assert build_server.call_args.kwargs == {"is_read_only": True}
    assert isinstance(api, TrackerClient)
    assert str(api._http.base_url) == "https://tracker.test"
    assert api._http.is_closed
    server.run_stdio_async.assert_awaited_once_with()


async def test_serve_builds_a_writing_server_when_the_environment_allows_it(mocker):
    server = mocker.Mock(run_stdio_async=mocker.AsyncMock())
    build_server = patch_spec(mocker, entry_point, "build_server", return_value=server)

    await entry_point.serve(
        config.from_env({**ENVIRONMENT, "TRACKER_READ_ONLY": "false"})
    )

    assert build_server.call_args.kwargs == {"is_read_only": False}
