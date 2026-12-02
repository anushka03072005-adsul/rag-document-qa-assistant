"""Celery application. Start a worker (from backend/):

    celery -A app.worker.celery_app worker --loglevel=info
    (on Windows add: --pool=solo)
"""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings

celery_app = Celery("docmind", broker=get_settings().redis_url, include=["app.worker.tasks"])
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,  # status lives in the documents table, not a result backend
    task_acks_late=True,  # a task is only removed from the queue once it finished
    task_reject_on_worker_lost=True,  # ...so a crashed worker's task is redelivered
    worker_prefetch_multiplier=1,  # long tasks: don't let one worker hoard the queue
    broker_connection_retry_on_startup=True,
)
