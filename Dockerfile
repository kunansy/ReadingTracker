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
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-default-groups --no-cache

FROM python:3.15-slim-trixie

LABEL maintainer="<k@kunansy.ru>"
ENV PYTHONUNBUFFERED=1
ENV PYTHONOPTIMIZE=2
ENV PATH=/opt/venv/bin:$PATH

COPY entrypoint.sh /
RUN apt-get update \
    && apt-get -y install --no-install-recommends curl \
    && ./entrypoint.sh \
    && rm entrypoint.sh \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /opt/venv /opt/venv

USER tracker
WORKDIR /app

COPY /tracker ./tracker
COPY VERSION ./VERSION
COPY alembic.ini ./alembic.ini
COPY gunicorn.conf.py ./gunicorn.conf.py
COPY /migrations ./migrations
