# One image, three roles (same code, different command):
#   API        (default)  uvicorn mylo_api.main:app
#   worker                python -m mylo_api.worker
#   migrations            alembic upgrade head      (run once per deploy, before the API)
#
# Build from apps/api:
#   docker build -t mylo-api .
#   docker build -t mylo-api:ml --build-arg UV_EXTRAS="--extra ml" .   # + SigLIP image embeddings

ARG PYTHON_IMAGE=python:3.12-slim-trixie
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.11.32

FROM ${UV_IMAGE} AS uv

# --- build: resolve the locked dependencies into /app/.venv ----------------
FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
ARG UV_EXTRAS=""

# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml uv.lock README.md .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project ${UV_EXTRAS}

# Then the package itself, installed (not editable) into the venv.
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable ${UV_EXTRAS}

# --- runtime: no build tools, no uv, no source tree ------------------------
FROM ${PYTHON_IMAGE} AS runtime

RUN groupadd --system --gid 10001 mylo \
 && useradd --system --uid 10001 --gid mylo --home-dir /app --no-create-home mylo \
 && mkdir -p /data/storage \
 && chown mylo:mylo /data/storage

WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY alembic.ini ./
COPY alembic ./alembic
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
# COPY keeps the host's file modes; make the result readable by `mylo`
# whatever the checkout's umask was.
RUN chmod -R a+rX /app/alembic /app/alembic.ini \
 && chmod 0755 /usr/local/bin/docker-entrypoint.sh

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MYLO_ENVIRONMENT=production \
    MYLO_STORAGE_DIR=/data/storage \
    HF_HOME=/data/hf-cache

# The entrypoint starts as root only to read secret files, then drops to the
# unprivileged `mylo` user (uid 10001) before running anything.
ENTRYPOINT ["docker-entrypoint.sh"]
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

# Client IPs for login throttling come from MYLO_TRUSTED_PROXY_HOPS (see
# config.py), not uvicorn's proxy headers, which would trust whatever the
# client put in X-Forwarded-For once it passes through Next.js.
CMD ["uvicorn", "mylo_api.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--no-proxy-headers", "--no-access-log", "--timeout-graceful-shutdown", "20"]
