FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.15-slim-trixie AS builder

ENV PYTHONOPTIMIZE=2
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
ENV UV_PYTHON_DOWNLOADS=never

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /build
# gunicorn_h1c has no wheels
RUN apt-get update && apt-get -y install --no-install-recommends gcc libc6-dev
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-default-groups

FROM python:3.15-slim-trixie

LABEL maintainer="<k@kunansy.ru>"
ENV PYTHONUNBUFFERED=1
ENV PYTHONOPTIMIZE=2
ENV PATH=/opt/venv/bin:$PATH

# Not the default 1000: that is the administrator of the VM, whom an escaped process would become.
RUN groupadd --gid 10001 tracker \
    && useradd --uid 10001 --gid tracker --create-home --shell /bin/bash tracker

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app

COPY VERSION alembic.ini gunicorn.conf.py ./
COPY migrations ./migrations
COPY tracker ./tracker

# The settings create data/ when it is missing, which a read-only container cannot.
RUN python3 -m compileall -q tracker migrations \
    && install --directory --owner=tracker --group=tracker data

USER tracker
