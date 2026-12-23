# Copyright (C) 2026 Talk-Less Contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This file is part of Talk-Less.
#
# Talk-Less is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Talk-Less is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with Talk-Less. If not, see <https://www.gnu.org/licenses/>.

"""
Celery Application and Beat Schedule for Talk-Less

Configures Celery worker execution and periodic pipeline scheduling via
Celery Beat. Broker and backend URLs are read from CELERY_BROKER_URL /
CELERY_RESULT_BACKEND / REDIS_URL environment variables, and the pipeline
cadence is controlled via PIPELINE_INTERVAL_MINUTES (default: 30).
"""

import logging
import os
from datetime import timedelta
from typing import Any, Dict

from celery import Celery

logger = logging.getLogger(__name__)

DEFAULT_REDIS_URL = "redis://localhost:6379/0"
DEFAULT_PIPELINE_INTERVAL_MINUTES = 30
PIPELINE_TASK_NAME = "backend.celery_app.run_pipeline_task"
PIPELINE_SCHEDULE_NAME = "run-talkless-pipeline"


def get_broker_url() -> str:
    """Resolve the Celery broker URL from environment variables."""
    return os.getenv("CELERY_BROKER_URL") or os.getenv("REDIS_URL") or DEFAULT_REDIS_URL


def get_result_backend() -> str:
    """Resolve the Celery result backend URL from environment variables."""
    return (
        os.getenv("CELERY_RESULT_BACKEND")
        or os.getenv("REDIS_URL")
        or os.getenv("CELERY_BROKER_URL")
        or DEFAULT_REDIS_URL
    )


def get_pipeline_interval_minutes(
    default: int = DEFAULT_PIPELINE_INTERVAL_MINUTES,
) -> float:
    """Return the configured pipeline interval in minutes (positive float)."""
    raw_value = os.getenv("PIPELINE_INTERVAL_MINUTES", "").strip()
    if not raw_value:
        return float(default)
    try:
        interval = float(raw_value)
    except ValueError:
        logger.warning(
            "Invalid PIPELINE_INTERVAL_MINUTES=%r; defaulting to %s minutes",
            raw_value,
            default,
        )
        return float(default)
    if interval <= 0:
        logger.warning(
            "Non-positive PIPELINE_INTERVAL_MINUTES=%r; defaulting to %s minutes",
            raw_value,
            default,
        )
        return float(default)
    return interval


def create_celery_app() -> Celery:
    """Create and configure the Talk-Less Celery application."""
    interval_minutes = get_pipeline_interval_minutes()
    interval_seconds = interval_minutes * 60.0

    application = Celery(
        "talkless",
        broker=get_broker_url(),
        backend=get_result_backend(),
    )
    application.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        broker_connection_retry_on_startup=True,
        beat_schedule={
            PIPELINE_SCHEDULE_NAME: {
                "task": PIPELINE_TASK_NAME,
                "schedule": timedelta(minutes=interval_minutes),
                "options": {"expires": max(60.0, interval_seconds - 10.0)},
            }
        },
    )
    return application


celery_app = create_celery_app()


@celery_app.task(name=PIPELINE_TASK_NAME)
def run_pipeline_task() -> Dict[str, Any]:
    """Run the Talk-Less news processing pipeline as a Celery task."""
    from backend.pipeline.run import run_pipeline

    logger.info("Starting scheduled Talk-Less pipeline task")
    result = run_pipeline()
    logger.info(
        "Completed scheduled Talk-Less pipeline task with status=%s",
        result.get("status"),
    )
    return result
