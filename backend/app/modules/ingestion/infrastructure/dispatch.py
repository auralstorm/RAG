"""PostgreSQL-backed outbox leases and idempotent ingestion-job execution facts."""

from dataclasses import dataclass
from typing import Any, Literal, cast
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import DictRow, dict_row

from app.adapters.postgres import postgres_conninfo
from app.core.config import Settings
from app.modules.documents.domain.contracts import DocumentVersion, DocumentVersionStatus
from app.modules.ingestion.domain.contracts import (
    IngestionEventType,
    IngestionFailure,
    IngestionJobClaim,
    IngestionJobType,
    IngestionProgress,
    IngestionStage,
)
from app.modules.ingestion.domain.lifecycle import VERSION_TRANSITIONS, advance_document_version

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


@dataclass(frozen=True, slots=True)
class IngestionStageAdvance:
    """Result of completing one fenced stage; absent claim means the job succeeded."""

    next_claim: IngestionJobClaim | None
    succeeded: bool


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
        """Claim one current generation and move its version into parsing atomically."""
        lease_token = uuid4()
        with _connect_dict(self.conninfo) as connection, connection.transaction():
            candidate = connection.execute(
                """SELECT job_type,stage,document_version_id FROM ingestion_jobs
                   WHERE id=%s AND status='QUEUED' AND retry_count=%s FOR UPDATE""",
                (job_id, generation),
            ).fetchone()
            if candidate is None:
                return None
            if candidate["job_type"] in {IngestionJobType.INGEST.value, IngestionJobType.REPROCESS.value} and (
                candidate["stage"] == IngestionStage.PARSING.value
            ):
                version = self._read_document_version(connection, UUID(str(candidate["document_version_id"])))
                if version.status in {DocumentVersionStatus.UPLOADED, DocumentVersionStatus.FAILED}:
                    self._transition_document_version(connection, version, DocumentVersionStatus.PARSING)
                elif version.status is not DocumentVersionStatus.PARSING:
                    self._fail_queued_job(
                        connection,
                        job_id,
                        IngestionFailure(
                            code="DOCUMENT_VERSION_STATE_CONFLICT",
                            message="文档版本状态与入库任务不一致，任务已停止以避免覆盖有效内容。",
                            retryable=False,
                            outcome_unknown=False,
                        ),
                        mark_version_failed=False,
                    )
                    return None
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
            self._append_event(
                connection,
                job_id,
                IngestionStage(str(row["stage"])),
                IngestionEventType.STARTED,
                int(generation) + 1,
            )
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

    def record_progress(self, job: IngestionJobClaim, progress: IngestionProgress) -> bool:
        """Persist measured progress only while this generation owns an active lease."""
        with _connect_dict(self.conninfo) as connection, connection.transaction():
            row = connection.execute(
                """SELECT stage,retry_count,progress_completed_units,progress_total_units
                   FROM ingestion_jobs
                   WHERE id=%s AND status='RUNNING' AND retry_count=%s
                     AND lease_token=%s AND lease_expires_at>clock_timestamp()
                   FOR UPDATE""",
                (job.id, job.generation, job.lease_token),
            ).fetchone()
            if row is None:
                return False

            previous_completed = int(row["progress_completed_units"])
            previous_total = row["progress_total_units"]
            if progress.completed_units < previous_completed:
                raise ValueError("Ingestion progress cannot move backwards within an attempt")
            if previous_total is not None and progress.total_units is None:
                raise ValueError("Known ingestion progress totals cannot become unknown")
            if progress.completed_units == previous_completed and progress.total_units == previous_total:
                return True

            connection.execute(
                """UPDATE ingestion_jobs
                   SET progress_completed_units=%s,progress_total_units=%s,
                       updated_at=GREATEST(clock_timestamp(),updated_at)
                   WHERE id=%s""",
                (progress.completed_units, progress.total_units, job.id),
            )
            self._append_event(
                connection,
                job.id,
                IngestionStage(str(row["stage"])),
                IngestionEventType.PROGRESS,
                int(row["retry_count"]) + 1,
                progress=progress,
            )
            return True

    def advance_stage(
        self,
        job: IngestionJobClaim,
        *,
        parser_name: str | None = None,
        parser_version: str | None = None,
        chunking_config_version: str | None = None,
    ) -> IngestionStageAdvance | None:
        """Complete the claimed stage, advance its version/job facts and append events atomically.

        Only active non-delete stages through VALIDATING are handled here. Publishing
        and deletion require their own external confirmation facts before completion.
        A stale generation returns None without changing state.
        """
        with _connect_dict(self.conninfo) as connection, connection.transaction():
            row = connection.execute(
                """SELECT retry_count,stage,terminal_stage,job_type,document_version_id,
                          pipeline_version,idempotency_key,progress_completed_units,progress_total_units
                   FROM ingestion_jobs
                   WHERE id=%s AND status='RUNNING' AND retry_count=%s
                     AND lease_token=%s AND lease_expires_at>clock_timestamp()
                   FOR UPDATE""",
                (job.id, job.generation, job.lease_token),
            ).fetchone()
            if row is None:
                return None

            current_stage = IngestionStage(str(row["stage"]))
            terminal_stage = IngestionStage(str(row["terminal_stage"]))
            job_type = IngestionJobType(str(row["job_type"]))
            if (
                current_stage is not job.stage
                or job_type is not job.job_type
                or str(row["pipeline_version"]) != job.pipeline_version
                or str(row["idempotency_key"]).strip() != job.idempotency_key
            ):
                return None
            if job_type is IngestionJobType.DELETE or current_stage in {
                IngestionStage.PUBLISHING,
                IngestionStage.DELETING,
            }:
                raise ValueError("Publishing and deletion require their own confirmation workflow")
            if (parser_name is None) != (parser_version is None):
                raise ValueError("Parser name and version must be supplied together")
            if current_stage is IngestionStage.PARSING and (parser_name is None or parser_version is None):
                raise ValueError("Completing parsing requires the parser binding")
            if current_stage is not IngestionStage.PARSING and (parser_name is not None or parser_version is not None):
                raise ValueError("Parser binding can only be recorded when parsing completes")

            next_stage = None
            if current_stage is not terminal_stage:
                stages = tuple(IngestionStage)
                next_stage = stages[stages.index(current_stage) + 1]
                if next_stage is IngestionStage.PUBLISHING:
                    raise ValueError("Publishing requires the publication confirmation workflow")
                if next_stage is IngestionStage.DELETING:
                    raise ValueError("Deletion requires verified cleanup evidence")
            if next_stage is IngestionStage.CHUNKING:
                if chunking_config_version is None:
                    raise ValueError("Chunking requires its pinned configuration version")
            elif chunking_config_version is not None:
                raise ValueError("Chunking configuration can only be recorded before chunking")

            version = self._read_document_version(connection, UUID(str(row["document_version_id"])))
            target_status = self._version_status_after_stage(current_stage, next_stage)
            self._transition_document_version(
                connection,
                version,
                target_status,
                parser_name=parser_name,
                parser_version=parser_version,
                chunking_config_version=chunking_config_version,
            )

            attempt = int(row["retry_count"]) + 1
            progress = IngestionProgress(
                completed_units=int(row["progress_completed_units"]),
                total_units=row["progress_total_units"],
            )
            self._append_event(
                connection,
                job.id,
                current_stage,
                IngestionEventType.STAGE_SUCCEEDED,
                attempt,
                progress=progress,
            )
            succeeded = next_stage is None
            persisted_stage = current_stage if succeeded else next_stage
            connection.execute(
                """UPDATE ingestion_jobs
                   SET stage=%s,status=%s,
                       lease_token=CASE WHEN %s THEN NULL ELSE lease_token END,
                       lease_expires_at=CASE WHEN %s THEN NULL ELSE lease_expires_at END,
                       finished_at=CASE WHEN %s THEN GREATEST(statement_timestamp(),updated_at) ELSE NULL END,
                       updated_at=GREATEST(statement_timestamp(),updated_at)
                   WHERE id=%s""",
                (
                    persisted_stage.value,
                    "SUCCEEDED" if succeeded else "RUNNING",
                    succeeded,
                    succeeded,
                    succeeded,
                    job.id,
                ),
            )
            if succeeded:
                self._append_event(
                    connection,
                    job.id,
                    current_stage,
                    IngestionEventType.SUCCEEDED,
                    attempt,
                    progress=progress,
                )
                return IngestionStageAdvance(next_claim=None, succeeded=True)

            next_claim = IngestionJobClaim(
                schema_version="1.0",
                id=job.id,
                generation=job.generation,
                lease_token=job.lease_token,
                stage=next_stage,
                job_type=job_type,
                pipeline_version=str(row["pipeline_version"]),
                idempotency_key=str(row["idempotency_key"]).strip(),
            )
            return IngestionStageAdvance(next_claim=next_claim, succeeded=False)

    @staticmethod
    def _version_status_after_stage(
        completed_stage: IngestionStage,
        next_stage: IngestionStage | None,
    ) -> DocumentVersionStatus:
        """Translate worker stage progress into the coarser document-version lifecycle."""
        if completed_stage is IngestionStage.PARSING:
            return DocumentVersionStatus.PARSED
        if next_stage is not None:
            next_status = {
                IngestionStage.NORMALIZING: DocumentVersionStatus.PARSED,
                IngestionStage.CHUNKING: DocumentVersionStatus.CHUNKING,
                IngestionStage.EMBEDDING: DocumentVersionStatus.EMBEDDING,
                IngestionStage.INDEXING: DocumentVersionStatus.INDEXING,
                IngestionStage.VALIDATING: DocumentVersionStatus.INDEXED,
            }
            return next_status[next_stage]
        terminal_status = {
            IngestionStage.NORMALIZING: DocumentVersionStatus.PARSED,
            IngestionStage.CHUNKING: DocumentVersionStatus.CHUNKING,
            IngestionStage.EMBEDDING: DocumentVersionStatus.EMBEDDING,
            IngestionStage.INDEXING: DocumentVersionStatus.INDEXED,
            IngestionStage.VALIDATING: DocumentVersionStatus.INDEXED,
        }
        return terminal_status[completed_stage]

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

        self._mark_version_failed(connection, job.id)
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

    @classmethod
    def _fail_queued_job(
        cls,
        connection: Connection[DictRow],
        job_id: UUID,
        failure: IngestionFailure,
        *,
        mark_version_failed: bool = True,
    ) -> None:
        row = connection.execute(
            """SELECT stage,retry_count,status FROM ingestion_jobs WHERE id=%s FOR UPDATE""",
            (job_id,),
        ).fetchone()
        if row is None or row["status"] != "QUEUED":
            return
        if mark_version_failed:
            cls._mark_version_failed(connection, job_id)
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
    def _read_document_version(connection: Connection[DictRow], version_id: UUID) -> DocumentVersion:
        """Load only public version facts; object keys and payloads stay in storage."""
        row = connection.execute(
            """SELECT '1.0' AS schema_version,id AS document_version_id,document_id,kb_id,
                      version AS document_version,status,mime_type,file_size,file_hash,pipeline_version,
                      parser_name,parser_version,chunking_config_version,created_at,updated_at,published_at
               FROM document_versions WHERE id=%s FOR UPDATE""",
            (version_id,),
        ).fetchone()
        if row is None:
            raise RuntimeError("Ingestion job references a missing document version")
        data = {key: row[key] for key in DocumentVersion.model_fields}
        return DocumentVersion.model_validate(data)

    @classmethod
    def _transition_document_version(
        cls,
        connection: Connection[DictRow],
        version: DocumentVersion,
        target: DocumentVersionStatus,
        *,
        parser_name: str | None = None,
        parser_version: str | None = None,
        chunking_config_version: str | None = None,
    ) -> DocumentVersion:
        """Apply the shared domain transition with a compare-and-set SQL write."""
        if version.status is target:
            return version
        transition_time = connection.execute("SELECT clock_timestamp() AS transition_at").fetchone()
        if transition_time is None:
            raise RuntimeError("Database transition clock is unavailable")
        advanced = advance_document_version(
            version,
            target,
            now=transition_time["transition_at"],
            parser_name=parser_name,
            parser_version=parser_version,
            chunking_config_version=chunking_config_version,
        )
        cursor = connection.execute(
            """UPDATE document_versions
               SET status=%s,parser_name=%s,parser_version=%s,chunking_config_version=%s,updated_at=%s
               WHERE id=%s AND status=%s""",
            (
                advanced.status.value,
                advanced.parser_name,
                advanced.parser_version,
                advanced.chunking_config_version,
                advanced.updated_at,
                advanced.document_version_id,
                version.status.value,
            ),
        )
        if cursor.rowcount != 1:
            raise RuntimeError("Document version changed during its locked lifecycle transition")
        return advanced

    @classmethod
    def _mark_version_failed(cls, connection: Connection[DictRow], job_id: UUID) -> None:
        """Keep a terminal ingestion failure visible without changing published history."""
        row = connection.execute(
            "SELECT document_version_id,job_type FROM ingestion_jobs WHERE id=%s",
            (job_id,),
        ).fetchone()
        if row is None or row["job_type"] == IngestionJobType.DELETE.value:
            return
        version = cls._read_document_version(connection, UUID(str(row["document_version_id"])))
        if version.status is DocumentVersionStatus.FAILED:
            return
        if DocumentVersionStatus.FAILED in VERSION_TRANSITIONS[version.status]:
            cls._transition_document_version(connection, version, DocumentVersionStatus.FAILED)

    @staticmethod
    def _append_event(
        connection: Connection[DictRow],
        job_id: UUID,
        stage: IngestionStage,
        event_type: IngestionEventType,
        attempt: int,
        *,
        progress: IngestionProgress | None = None,
    ) -> None:
        sequence_row = connection.execute(
            "SELECT COALESCE(max(sequence_no),0)+1 AS sequence_no FROM ingestion_job_events WHERE job_id=%s",
            (job_id,),
        ).fetchone()
        sequence_no = int(sequence_row["sequence_no"]) if sequence_row is not None else 1
        connection.execute(
            """INSERT INTO ingestion_job_events(id,job_id,sequence_no,stage,event_type,attempt,
                   progress_completed_units,progress_total_units)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                uuid4(),
                job_id,
                sequence_no,
                stage.value,
                event_type.value,
                attempt,
                progress.completed_units if progress is not None else None,
                progress.total_units if progress is not None else None,
            ),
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
