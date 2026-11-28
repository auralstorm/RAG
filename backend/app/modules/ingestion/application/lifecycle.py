"""Validate stage ordering, terminal states and bounded retries without writing external state."""

from datetime import UTC, datetime

from app.modules.ingestion.domain.contracts import IngestionFailure, IngestionJob, IngestionJobStatus, IngestionStage
from app.modules.ingestion.domain.lifecycle import (
    DeletionTarget,
    VerifiedDeletionCleanup,
    advance_document_version,
)

__all__ = [
    "DeletionTarget",
    "VerifiedDeletionCleanup",
    "advance_document_version",
    "advance_ingestion_job",
    "retry_ingestion_job",
]


def _time(now: datetime, previous: datetime) -> datetime:
    if now.tzinfo is None or now.utcoffset() is None or now < previous:
        raise ValueError("Lifecycle changes require a nondecreasing timezone-aware server clock")
    return now.astimezone(UTC)


def advance_ingestion_job(
    job: IngestionJob,
    target: IngestionJobStatus,
    *,
    now: datetime,
    stage: IngestionStage | None = None,
    failure: IngestionFailure | None = None,
) -> IngestionJob:
    """Record a valid job update; stage success does not claim that a version is published."""
    allowed = {
        IngestionJobStatus.QUEUED: {IngestionJobStatus.RUNNING, IngestionJobStatus.CANCELLED},
        IngestionJobStatus.RUNNING: {
            IngestionJobStatus.RUNNING,
            IngestionJobStatus.SUCCEEDED,
            IngestionJobStatus.FAILED,
            IngestionJobStatus.CANCELLED,
            IngestionJobStatus.TIMED_OUT,
        },
    }
    if target not in allowed.get(job.status, set()):
        raise ValueError("Illegal ingestion-job state transition")
    at = _time(now, job.updated_at)
    next_stage = stage or job.stage
    if list(IngestionStage).index(next_stage) < list(IngestionStage).index(job.stage):
        raise ValueError("Running stages cannot move backwards")
    data = {**job.model_dump(), "status": target, "stage": next_stage, "updated_at": at, "failure": failure}
    if target is IngestionJobStatus.RUNNING:
        data["started_at"] = job.started_at or at
    else:
        data["finished_at"] = at
    return IngestionJob.model_validate(data)


def retry_ingestion_job(job: IngestionJob, *, now: datetime) -> IngestionJob:
    """Retry the same intent at its recorded stage, preserving ID, key, owner and budget."""
    if job.status is not IngestionJobStatus.FAILED or job.failure is None or not job.failure.retryable:
        raise ValueError("Only explicitly retryable failed jobs can be queued again")
    if job.retry_count >= job.max_retries:
        raise ValueError("Ingestion retry budget is exhausted")
    at = _time(now, job.updated_at)
    return IngestionJob.model_validate(
        {
            **job.model_dump(),
            "status": IngestionJobStatus.QUEUED,
            "retry_count": job.retry_count + 1,
            "failure": None,
            "finished_at": None,
            "updated_at": at,
        }
    )
