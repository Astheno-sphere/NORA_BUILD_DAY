FROM python:3.12-slim
ENV PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1 NBD_CACHE_DIR=/data/cache
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends git curl && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml README.md ./
COPY src ./src
COPY problems ./problems
COPY evals ./evals
RUN pip install -e ".[all,docs]"
VOLUME /data
EXPOSE 3000
# Default: control-plane console. Override: `docker run ... nbd workflow all`, `nbd-mcp`.
CMD ["nbd", "serve", "--host", "0.0.0.0", "--port", "3000"]
