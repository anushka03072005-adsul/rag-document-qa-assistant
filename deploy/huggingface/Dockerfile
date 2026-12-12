# syntax=docker/dockerfile:1
# DocMind as ONE container for a Hugging Face Docker Space (free CPU tier).
#
# Copy this file into the Space as `Dockerfile`. It downloads the code from
# GitHub, so the Space itself only holds this file and its README.
#
# Inside the container, supervisord runs: nginx (port 7860: React app + /api
# proxy), the FastAPI API, the Celery worker and a local Redis. The database is
# external (Neon Postgres), so data survives Space restarts.

ARG REPO=https://github.com/anushka03072005-adsul/rag-document-qa-assistant.git
ARG REF=main

# ---- 1. source code ----------------------------------------------------------
FROM alpine/git AS src
ARG REPO
ARG REF
RUN git clone --depth 1 --branch "$REF" "$REPO" /src

# ---- 2. build the React app ------------------------------------------------------
FROM node:22-alpine AS web
COPY --from=src /src/frontend /web
WORKDIR /web
RUN npm ci && npm run build

# ---- 3. runtime ------------------------------------------------------------------
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/models

RUN apt-get update \
 && apt-get install -y --no-install-recommends nginx redis-server supervisor \
 && rm -rf /var/lib/apt/lists/*

# CPU-only PyTorch (the default wheel bundles ~2 GB of CUDA libraries).
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.13.0
COPY --from=src /src/backend/requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt

COPY --from=src /src/backend /app
COPY --from=web /web/dist /srv/web
COPY --from=src /src/deploy/huggingface/nginx.conf /etc/docmind/nginx.conf
COPY --from=src /src/deploy/huggingface/supervisord.conf /etc/docmind/supervisord.conf

# Download both models at build time, so starting the Space needs no downloads.
RUN python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; \
SentenceTransformer('all-MiniLM-L6-v2', device='cpu'); \
CrossEncoder('cross-encoder/ms-marco-MiniLM-L6-v2', device='cpu')" \
 && chmod -R a+rX /opt/models

# Hugging Face runs Spaces as user id 1000.
RUN useradd --create-home --uid 1000 user
USER user

ENV HF_HUB_OFFLINE=1 \
    REDIS_URL=redis://127.0.0.1:6379/0 \
    UPLOAD_DIR=/tmp/uploads \
    FORWARDED_ALLOW_IPS=* \
    ENVIRONMENT=production \
    LOG_FORMAT=json

WORKDIR /app
EXPOSE 7860
CMD ["supervisord", "-c", "/etc/docmind/supervisord.conf"]
