# syntax=docker/dockerfile:1
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)
#
# Two-stage image: build the Vite app, then install the Python package with the
# bundled UI. Model weights and runtime data stay outside the image.

FROM node:22-slim AS web

WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    VTR_HOST=0.0.0.0 \
    VTR_PORT=8765

# Pin the uv that produced uv.lock, but keep Debian package updates flowing:
# ffmpeg and its codec libraries need security patches more than byte-for-byte
# reproducibility at this layer.
# hadolint ignore=DL3008
RUN apt-get update \
    && apt-get install --no-install-recommends -y ca-certificates ffmpeg \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv==0.13.7

WORKDIR /app

COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./
COPY src ./src
COPY --from=web /web/dist ./src/video_t_research/webdist

RUN uv sync --frozen --no-dev --no-editable --extra stt --extra pdf

ENV PATH="/app/.venv/bin:${PATH}"

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/data /app/runs \
    && chown -R app:app /app

# Keep the named user so HOME and the keyring/config paths resolve inside the
# container; the image records UID 10001 for host bind mounts.
# hadolint ignore=DL3066
USER app

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=3)"]

ENTRYPOINT ["vtr"]
CMD ["serve", "--no-open"]
