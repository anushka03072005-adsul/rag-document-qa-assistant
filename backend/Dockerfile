# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=10 \
    HF_HOME=/models

WORKDIR /app

# CPU-only PyTorch first (the default wheel bundles ~2 GB of CUDA libraries).
# The pip cache mount keeps finished downloads between builds, so a build that
# fails halfway on a slow network resumes instead of starting over.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --index-url https://download.pytorch.org/whl/cpu torch==2.13.0

COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app

RUN useradd --create-home --uid 1000 docmind \
 && mkdir -p /data/uploads /models \
 && chown docmind:docmind /data/uploads /models
USER docmind

EXPOSE 8000
# Default command = API (applies migrations first). The worker overrides it.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
