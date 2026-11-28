"""The worker-facing ingestion seam; concrete parser stages arrive in P2-06/P3-01."""

from app.modules.ingestion.domain.contracts import IngestionFailure, IngestionJobClaim


class IngestionProcessingError(RuntimeError):
    """A safe, policy-approved processing failure that may be retried within the job budget."""

    def __init__(self, failure: IngestionFailure) -> None:
        self.failure = failure
        super().__init__(failure.code)


def process_ingestion_job(job: IngestionJobClaim) -> None:
    """Refuse to claim success until a versioned parser/pipeline handler is installed.

    The durable dispatch framework is usable now, but P2-06/P3-01 still own state
    transitions and real parsing. This explicit terminal error prevents a consumed
    Celery message from leaving a permanently RUNNING or falsely successful job.
    """
    del job
    raise IngestionProcessingError(
        IngestionFailure(
            code="INGESTION_PIPELINE_NOT_CONFIGURED",
            message="文档处理流水线尚未接入，文件暂不可用于问答。",
            retryable=False,
            outcome_unknown=False,
        )
    )
