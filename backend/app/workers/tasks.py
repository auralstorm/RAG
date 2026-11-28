"""Celery tasks use only stable IDs; PostgreSQL remains the business state authority."""

import logging
import threading
from collections.abc import Callable
from uuid import UUID

from celery import Task
from celery.exceptions import SoftTimeLimitExceeded

from app.core.config import load_settings
from app.modules.ingestion.application.processing import IngestionProcessingError, process_ingestion_job
from app.modules.ingestion.domain.contracts import IngestionFailure, IngestionJobClaim
from app.modules.ingestion.infrastructure.dispatch import IngestionDispatchRepository
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)
OUTBOX_TASK = "app.workers.tasks.execute_ingestion_job"
OUTBOX_LEASE_SECONDS = 30
OUTBOX_MAX_ATTEMPTS = 8
JOB_LEASE_SECONDS = 60
HEARTBEAT_SECONDS = 15


@celery_app.task(name="app.workers.tasks.dispatch_due_outbox", ignore_result=True)
def dispatch_due_outbox() -> int:
    """Publish a bounded batch of DB-committed task intents with RabbitMQ confirms."""
    repository = IngestionDispatchRepository(load_settings())
    messages = repository.claim_outbox(limit=100, lease_seconds=OUTBOX_LEASE_SECONDS)
    for message in messages:
        try:
            # The task message contains only a durable job ID and generation. Content,
            # identity claims and mutable business state are reloaded from PostgreSQL.
            celery_app.send_task(
                OUTBOX_TASK,
                args=[str(message.job_id), message.generation],
                queue=message.queue_name,
                task_id=str(message.id),
                retry=False,
                delivery_mode=2,
            )
        except Exception:
            logger.warning("ingestion_outbox_publish_failed")
            delay = min(300, 2 ** min(message.publish_attempts, 8))
            repository.reschedule_publish(
                message,
                error_code="BROKER_PUBLISH_FAILED",
                max_attempts=OUTBOX_MAX_ATTEMPTS,
                retry_delay_seconds=delay,
            )
        else:
            repository.mark_published(message)
    return len(messages)


def _heartbeat_until_stopped(
    repository: IngestionDispatchRepository,
    job: IngestionJobClaim,
    stop: threading.Event,
    lease_lost: threading.Event,
) -> None:
    while not stop.wait(HEARTBEAT_SECONDS):
        try:
            if not repository.heartbeat(job, lease_seconds=JOB_LEASE_SECONDS):
                lease_lost.set()
                return
        except Exception:
            # Do not log a driver message or connection string; the final token-fenced
            # update decides whether this worker still owns the job.
            logger.warning("ingestion_job_heartbeat_failed")


def _failure_from_processor(error: Exception) -> IngestionFailure:
    if isinstance(error, IngestionProcessingError):
        return error.failure
    return IngestionFailure(
        code="WORKER_OUTCOME_UNKNOWN" if isinstance(error, SoftTimeLimitExceeded) else "WORKER_UNEXPECTED_FAILURE",
        message="任务执行中断，平台无法确认处理结果。",
        retryable=False,
        outcome_unknown=True,
    )


def _run_processor(job: IngestionJobClaim, processor: Callable[[IngestionJobClaim], None]) -> None:
    repository = IngestionDispatchRepository(load_settings())
    stop = threading.Event()
    lease_lost = threading.Event()
    heartbeat = threading.Thread(
        target=_heartbeat_until_stopped,
        args=(repository, job, stop, lease_lost),
        name="ingestion-job-heartbeat",
        daemon=True,
    )
    heartbeat.start()
    failure = IngestionFailure(
        code="INGESTION_PIPELINE_NOT_CONFIGURED",
        message="文档处理流水线尚未接入，文件暂不可用于问答。",
        retryable=False,
        outcome_unknown=False,
    )
    try:
        processor(job)
    except Exception as error:
        failure = _failure_from_processor(error)
    finally:
        stop.set()
        heartbeat.join(timeout=HEARTBEAT_SECONDS + 1)

    if lease_lost.is_set():
        logger.warning("ingestion_job_lease_lost")
        return
    outcome = repository.fail_claim(job, failure)
    if outcome == "STALE":
        logger.info("ingestion_job_stale_worker_ignored")


@celery_app.task(
    bind=True,
    name=OUTBOX_TASK,
    acks_late=True,
    ignore_result=True,
    soft_time_limit=1800,
    time_limit=1860,
)
def execute_ingestion_job(_task: Task[[str, int], None], job_id: str, generation: int) -> None:
    """Run one DB-claimed generation; duplicates and stale deliveries are acknowledged."""
    parsed_id = UUID(job_id)
    repository = IngestionDispatchRepository(load_settings())
    claimed = repository.claim_job(parsed_id, generation, lease_seconds=JOB_LEASE_SECONDS)
    if claimed is None:
        return
    _run_processor(claimed, process_ingestion_job)


@celery_app.task(name="app.workers.tasks.recover_expired_jobs", ignore_result=True)
def recover_expired_jobs() -> int:
    """Requeue expired worker leases by the persisted job generation and retry budget."""
    return len(IngestionDispatchRepository(load_settings()).recover_expired_jobs(limit=100))
