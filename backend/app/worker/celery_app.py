"""Celery application. Start a worker (from backend/):

    celery -A app.worker.celery_app worker --loglevel=info
    (on Windows add: --pool=solo)
"""

from __future__ import annotations

from celery import Celery
from celery.signals import setup_logging

from app.core.config import get_settings
from app.core.logging import configure_logging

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


@setup_logging.connect
def _setup_logging(**_: object) -> None:
    """Use the API's log format in the worker too (instead of Celery's own)."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
