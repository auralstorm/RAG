"""PostgreSQL-backed outbox leases and idempotent ingestion-job execution facts."""

from dataclasses import dataclass
from typing import Any, Literal, cast
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import DictRow, dict_row

from app.adapters.postgres import postgres_conninfo
from app.core.config import Settings
from app.modules.ingestion.domain.contracts import IngestionFailure, IngestionJobClaim, IngestionJobType, IngestionStage

type QueueName = Literal["ingestion", "evaluation", "cleanup"]


def _connect_dict(conninfo: str) -> Connection[DictRow]:
    """Use psycopg's dict rows across its currently narrower generic connect stub."""
    return cast(Connection[DictRow], Connection.connect(conninfo, row_factory=cast(Any, dict_row)))


@dataclass(frozen=True, slots=True)
class OutboxMessage:
    """Content-free broker envelope; the worker must reload all business facts by ID."""

    id: UUID
    job_id: UUID
    generation: int
    queue_name: QueueName
    lease_token: UUID
    publish_attempts: int


class IngestionDispatchRepository:
    """Own the SQL transitions that fence duplicate messages and recover lost workers."""

    def __init__(self, settings: Settings) -> None:
        self.conninfo = postgres_conninfo(settings)

    def claim_outbox(self, *, limit: int, lease_seconds: int) -> tuple[OutboxMessage, ...]:
        """Lease due dispatch rows with SKIP LOCKED before publishing outside SQL."""
        with _connect_dict(self.conninfo) as connection, connection.transaction():
            rows = connection.execute(
                """SELECT id,job_id,generation,queue_name,publish_attempts
                   FROM ingestion_dispatch_outbox
                   WHERE (status='PENDING' AND available_at<=clock_timestamp())
                      OR (status='LEASED' AND lease_expires_at<=clock_timestamp())
                   ORDER BY available_at,created_at,id
                   LIMIT %s FOR UPDATE SKIP LOCKED""",
                (limit,),
            ).fetchall()
            claimed: list[OutboxMessage] = []
            for row in rows:
                lease_token = uuid4()
                updated = connection.execute(
                    """UPDATE ingestion_dispatch_outbox
                       SET status='LEASED',lease_token=%s,
                           lease_expires_at=clock_timestamp()+(%s * interval '1 second'),
                           publish_attempts=publish_attempts+1,updated_at=clock_timestamp()
                       WHERE id=%s
                       RETURNING publish_attempts""",
                    (lease_token, lease_seconds, row["id"]),
                ).fetchone()
                if updated is not None:
                    claimed.append(
                        OutboxMessage(
                            id=UUID(str(row["id"])),
                            job_id=UUID(str(row["job_id"])),
                            generation=int(row["generation"]),
                            queue_name=row["queue_name"],
                            lease_token=lease_token,
                            publish_attempts=int(updated["publish_attempts"]),
                        )
                    )
        return tuple(claimed)

    def mark_published(self, message: OutboxMessage) -> bool:
        """Commit publisher-confirmed delivery only while this process owns the lease."""
        with Connection.connect(self.conninfo) as connection:
            cursor = connection.execute(
                """UPDATE ingestion_dispatch_outbox
                   SET status='PUBLISHED',published_at=clock_timestamp(),updated_at=clock_timestamp(),
                       lease_token=NULL,lease_expires_at=NULL,last_error_code=NULL
                   WHERE id=%s AND status='LEASED' AND lease_token=%s""",
                (message.id, message.lease_token),
            )
            return cursor.rowcount == 1

    def reschedule_publish(
        self,
        message: OutboxMessage,
        *,
        error_code: str,
        max_attempts: int,
        retry_delay_seconds: int,
    ) -> bool:
        """Retry broker failures with bounded delay, or fail the queued job safely."""
        with _connect_dict(self.conninfo) as connection, connection.transaction():
            if message.publish_attempts < max_attempts:
                cursor = connection.execute(
                    """UPDATE ingestion_dispatch_outbox
                       SET status='PENDING',available_at=clock_timestamp()+(%s * interval '1 second'),
                           lease_token=NULL,lease_expires_at=NULL,last_error_code=%s,
                           updated_at=clock_timestamp()
                       WHERE id=%s AND status='LEASED' AND lease_token=%s""",
                    (retry_delay_seconds, error_code, message.id, message.lease_token),
                )
                return cursor.rowcount == 1

            cursor = connection.execute(
                """UPDATE ingestion_dispatch_outbox
                   SET status='DEAD',lease_token=NULL,lease_expires_at=NULL,last_error_code=%s,
                       updated_at=clock_timestamp()
                   WHERE id=%s AND status='LEASED' AND lease_token=%s""",
                (error_code, message.id, message.lease_token),
            )
            if cursor.rowcount != 1:
                return False
            failure = IngestionFailure(
                code="TASK_DISPATCH_FAILED",
                message="任务队列暂不可用，任务已保留供管理员排查。",
                retryable=False,
                outcome_unknown=False,
            )
            self._fail_queued_job(connection, message.job_id, failure)
            return True

    def claim_job(self, job_id: UUID, generation: int, *, lease_seconds: int) -> IngestionJobClaim | None:
        """Claim only the current queued generation; duplicate and stale messages are no-ops."""
        lease_token = uuid4()
        with _connect_dict(self.conninfo) as connection, connection.transaction():
            row = connection.execute(
                """UPDATE ingestion_jobs
                   SET status='RUNNING',
                       started_at=COALESCE(started_at,GREATEST(statement_timestamp(),updated_at)),
                       lease_token=%s,lease_expires_at=clock_timestamp()+(%s * interval '1 second'),
                       updated_at=GREATEST(statement_timestamp(),updated_at)
                   WHERE id=%s AND status='QUEUED' AND retry_count=%s
                   RETURNING id,retry_count,stage,job_type,pipeline_version,idempotency_key""",
                (lease_token, lease_seconds, job_id, generation),
            ).fetchone()
            if row is None:
                return None
            self._append_event(connection, job_id, str(row["stage"]), "STARTED", int(generation) + 1)
            return IngestionJobClaim(
                id=UUID(str(row["id"])),
                generation=int(row["retry_count"]),
                lease_token=lease_token,
                stage=IngestionStage(str(row["stage"])),
                job_type=IngestionJobType(str(row["job_type"])),
                pipeline_version=str(row["pipeline_version"]),
                idempotency_key=str(row["idempotency_key"]).strip(),
            )

    def heartbeat(self, job: IngestionJobClaim, *, lease_seconds: int) -> bool:
        """Extend only an active lease; expired or replaced workers cannot renew."""
        with Connection.connect(self.conninfo) as connection:
            cursor = connection.execute(
                """UPDATE ingestion_jobs SET lease_expires_at=clock_timestamp()+(%s * interval '1 second'),
                   updated_at=GREATEST(clock_timestamp(),updated_at)
                   WHERE id=%s AND status='RUNNING' AND lease_token=%s
                     AND lease_expires_at>clock_timestamp()""",
                (lease_seconds, job.id, job.lease_token),
            )
            return cursor.rowcount == 1

    def fail_claim(self, job: IngestionJobClaim, failure: IngestionFailure) -> Literal["RETRIED", "FAILED", "STALE"]:
        """Persist a failure only while the worker still owns an active lease."""
        with _connect_dict(self.conninfo) as connection, connection.transaction():
            return self._fail_claim_in_transaction(
                connection,
                job,
                failure,
                require_expired=False,
            )

    def _fail_claim_in_transaction(
        self,
        connection: Connection[DictRow],
        job: IngestionJobClaim,
        failure: IngestionFailure,
        *,
        require_expired: bool,
    ) -> Literal["RETRIED", "FAILED", "STALE"]:
        """Fence a worker failure and persist its retry or terminal transition atomically."""
        expiry_predicate = (
            "AND lease_expires_at<=clock_timestamp()" if require_expired else "AND lease_expires_at>clock_timestamp()"
        )
        row = connection.execute(
            f"""SELECT retry_count,max_retries,stage FROM ingestion_jobs
                WHERE id=%s AND lease_token=%s AND status='RUNNING' {expiry_predicate}
                FOR UPDATE""",
            (job.id, job.lease_token),
        ).fetchone()
        if row is None:
            return "STALE"
        can_retry = failure.retryable and int(row["retry_count"]) < int(row["max_retries"])
        if can_retry:
            next_generation = int(row["retry_count"]) + 1
            connection.execute(
                """UPDATE ingestion_jobs SET status='QUEUED',retry_count=%s,
                   failure_code=NULL,failure_message=NULL,failure_retryable=NULL,failure_outcome_unknown=NULL,
                   lease_token=NULL,lease_expires_at=NULL,finished_at=NULL,updated_at=clock_timestamp()
                   WHERE id=%s""",
                (next_generation, job.id),
            )
            self._append_failure_event(
                connection,
                job.id,
                str(row["stage"]),
                "RETRY_SCHEDULED",
                next_generation,
                failure,
            )
            connection.execute(
                """INSERT INTO ingestion_dispatch_outbox(id,job_id,generation,queue_name,status)
                   VALUES(%s,%s,%s,%s,'PENDING')
                   ON CONFLICT(job_id,generation) DO NOTHING""",
                (
                    uuid4(),
                    job.id,
                    next_generation,
                    "cleanup" if job.job_type is IngestionJobType.DELETE else "ingestion",
                ),
            )
            return "RETRIED"

        connection.execute(
            """UPDATE ingestion_jobs SET status='FAILED',failure_code=%s,failure_message=%s,
               failure_retryable=%s,failure_outcome_unknown=%s,lease_token=NULL,lease_expires_at=NULL,
               finished_at=GREATEST(statement_timestamp(),updated_at),
               updated_at=GREATEST(statement_timestamp(),updated_at)
               WHERE id=%s""",
            (failure.code, failure.message, failure.retryable, failure.outcome_unknown, job.id),
        )
        self._append_failure_event(
            connection, job.id, str(row["stage"]), "FAILED", int(row["retry_count"]) + 1, failure
        )
        return "FAILED"

    def recover_expired_jobs(self, *, limit: int = 100) -> tuple[UUID, ...]:
        """Atomically turn expired leases into bounded retries or explicit failures."""
        recovered: list[UUID] = []
        with _connect_dict(self.conninfo) as connection, connection.transaction():
            rows = connection.execute(
                """SELECT id,retry_count,stage,job_type,pipeline_version,idempotency_key,lease_token
                   FROM ingestion_jobs
                   WHERE status='RUNNING' AND lease_expires_at<=clock_timestamp()
                   ORDER BY lease_expires_at,id LIMIT %s FOR UPDATE SKIP LOCKED""",
                (limit,),
            ).fetchall()
            for row in rows:
                job_id = UUID(str(row["id"]))
                job = IngestionJobClaim(
                    schema_version="1.0",
                    id=job_id,
                    generation=int(row["retry_count"]),
                    lease_token=UUID(str(row["lease_token"])),
                    stage=IngestionStage(str(row["stage"])),
                    job_type=IngestionJobType(str(row["job_type"])),
                    pipeline_version=str(row["pipeline_version"]),
                    idempotency_key=str(row["idempotency_key"]).strip(),
                )
                # Candidate selection locks each row, and the transition remains in
                # this transaction. A heartbeat cannot extend the lease between scan
                # and recovery; the helper also rechecks expiry and fencing token.
                outcome = self._fail_claim_in_transaction(
                    connection,
                    job,
                    IngestionFailure(
                        code="WORKER_LEASE_EXPIRED",
                        message="处理进程意外退出，平台正在按幂等任务策略恢复。",
                        retryable=True,
                        outcome_unknown=False,
                    ),
                    require_expired=True,
                )
                if outcome in {"RETRIED", "FAILED"}:
                    recovered.append(job_id)
        return tuple(recovered)

    @staticmethod
    def _fail_queued_job(connection: Connection[DictRow], job_id: UUID, failure: IngestionFailure) -> None:
        row = connection.execute(
            """SELECT stage,retry_count,status FROM ingestion_jobs WHERE id=%s FOR UPDATE""",
            (job_id,),
        ).fetchone()
        if row is None or row["status"] != "QUEUED":
            return
        connection.execute(
            """UPDATE ingestion_jobs SET status='FAILED',failure_code=%s,failure_message=%s,
               failure_retryable=%s,failure_outcome_unknown=%s,
               finished_at=GREATEST(statement_timestamp(),updated_at),
               updated_at=GREATEST(statement_timestamp(),updated_at) WHERE id=%s""",
            (failure.code, failure.message, failure.retryable, failure.outcome_unknown, job_id),
        )
        IngestionDispatchRepository._append_failure_event(
            connection, job_id, str(row["stage"]), "FAILED", int(row["retry_count"]) + 1, failure
        )

    @staticmethod
    def _append_event(connection: Connection[DictRow], job_id: UUID, stage: str, event_type: str, attempt: int) -> None:
        sequence_row = connection.execute(
            "SELECT COALESCE(max(sequence_no),0)+1 AS sequence_no FROM ingestion_job_events WHERE job_id=%s",
            (job_id,),
        ).fetchone()
        sequence_no = int(sequence_row["sequence_no"]) if sequence_row is not None else 1
        connection.execute(
            """INSERT INTO ingestion_job_events(id,job_id,sequence_no,stage,event_type,attempt)
               VALUES(%s,%s,%s,%s,%s,%s)""",
            (uuid4(), job_id, sequence_no, stage, event_type, attempt),
        )

    @classmethod
    def _append_failure_event(
        cls,
        connection: Connection[DictRow],
        job_id: UUID,
        stage: str,
        event_type: str,
        attempt: int,
        failure: IngestionFailure,
    ) -> None:
        sequence_row = connection.execute(
            "SELECT COALESCE(max(sequence_no),0)+1 AS sequence_no FROM ingestion_job_events WHERE job_id=%s",
            (job_id,),
        ).fetchone()
        sequence_no = int(sequence_row["sequence_no"]) if sequence_row is not None else 1
        connection.execute(
            """INSERT INTO ingestion_job_events(id,job_id,sequence_no,stage,event_type,attempt,
                   failure_code,failure_message,failure_retryable,failure_outcome_unknown)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                uuid4(),
                job_id,
                sequence_no,
                stage,
                event_type,
                attempt,
                failure.code,
                failure.message,
                failure.retryable,
                failure.outcome_unknown,
            ),
        )
