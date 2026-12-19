# NORA scientific visual engine and control plane containers.
# Build one target:
#   docker build --target visual -t nora-visual:local .
#   docker build --target api -t nora-control:local .
#
# Both run as an unprivileged user, default to offline mode, and write only
# under /data. The API image still requires NORA_CONTROL_TOKEN at runtime for
# mutations when bound outside loopback.

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    NBD_OFFLINE=1 \
    NBD_OUT_DIR=/data/out \
    NBD_CACHE_DIR=/data/cache

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY problems ./problems
COPY assets ./assets
COPY docs/architecture.html ./docs/architecture.html

RUN pip install --no-cache-dir . \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin nora \
    && mkdir -p /data/out /data/cache \
    && chown -R nora:nora /data /app

USER 10001
VOLUME ["/data"]

FROM base AS visual

ENTRYPOINT ["nbd"]
CMD ["visual", "list"]

FROM base AS api

EXPOSE 3000

ENTRYPOINT ["nbd"]
CMD ["serve", "--host", "0.0.0.0", "--port", "3000"]
