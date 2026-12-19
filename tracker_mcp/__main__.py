import asyncio
import os
import sys

from tracker_mcp import config
from tracker_mcp.client import TrackerClient, build_http_client
from tracker_mcp.server import build_server


async def serve(settings: config.Config) -> None:
    async with build_http_client(settings.base_url) as http:
        api = TrackerClient(http, username=settings.username, password=settings.password)
        server = build_server(api, is_read_only=settings.is_read_only)
        await server.run_stdio_async()


def main() -> int:
    try:
        settings = config.from_env(os.environ)
    except config.ConfigError as error:
        # stdout carries the protocol, so the message goes to stderr.
        sys.stderr.write(f"tracker_mcp: {error}\n")
        return 2

    asyncio.run(serve(settings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
