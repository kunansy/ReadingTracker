import functools
import logging
import os
import signal

from gunicorn.arbiter import Arbiter
from gunicorn.workers.base import Worker

from tracker.common import (
    database,
    settings,
    workers as tracker_workers,
)


# docker-compose.yml publishes the port on the loopback of the host alone.
bind = "0.0.0.0:8000"
# No `workers` here: SIGHUP reads this file again, and by then tracker.common.settings
# has cleared the environment. gunicorn itself reads WEB_CONCURRENCY, once.
worker_class = "asgi"
asgi_loop = "uvloop"
asgi_lifespan = "on"
http_parser = "fast"
# nginx is the only client, its address is the one of the docker gateway.
forwarded_allow_ips = "*"

accesslog = "-"
errorlog = "-"
loglevel = logging.getLevelName(settings.LOGGER_LEVEL).lower()

# Its socket lives in the home directory, which is read-only in the container.
control_socket_disable = True

# A search and its page token share the request line: a long Cyrillic one exceeds
# the default of 4094 bytes.
limit_request_line = 8190


def on_starting(server: Arbiter) -> None:  # noqa: ARG001
    """Migrate the database once in the master, before workers are forked."""
    database.migrate_db()


def post_fork(server: Arbiter, worker: Worker) -> None:  # noqa: ARG001
    """Let a worker ask the master to restart every worker, e.g. after a restore."""
    tracker_workers.set_reloader(functools.partial(os.kill, server.pid, signal.SIGHUP))
