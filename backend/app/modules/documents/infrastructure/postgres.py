"""PostgreSQL persistence for document metadata and queued ingestion intents."""

from collections.abc import Mapping
from datetime import datetime
from typing import cast
from uuid import UUID, uuid4

from app.adapters.rbac import PostgresRbacRepository
from app.modules.documents.domain.contracts import Document, DocumentMimeType, DocumentVersion
from app.modules.documents.domain.repository import (
    DocumentConflict,
    DocumentPage,
    DocumentRecord,
    DocumentUploadSessionRecord,
    UploadSessionStatus,
)
from app.modules.ingestion.domain.contracts import IngestionJob
from app.modules.knowledge_base.domain.contracts import KnowledgeBaseStatus
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

DOCUMENT_JSON = """
jsonb_build_object(
    'schema_version','1.0','id',d.id,'kb_id',d.kb_id,'title',d.title,
    'source_type',d.source_type,'current_version',d.current_version,'status',d.status,
    'acl_policy_id',d.acl_policy_id,'created_by',d.created_by,
    'created_at',d.created_at,'updated_at',d.updated_at,'deleted_at',d.deleted_at
)
"""

VERSION_JSON = """
jsonb_build_object(
    'schema_version','1.0','document_version_id',v.id,'document_id',v.document_id,
    'kb_id',v.kb_id,'document_version',v.version,'status',v.status,
    'mime_type',v.mime_type,'file_size',v.file_size,'file_hash',v.file_hash,
    'pipeline_version',v.pipeline_version,'parser_name',v.parser_name,
    'parser_version',v.parser_version,'chunking_config_version',v.chunking_config_version,
    'created_at',v.created_at,'updated_at',v.updated_at,'published_at',v.published_at
)
"""

JOB_JSON = """
jsonb_build_object(
    'schema_version','1.0','document_version_id',j.document_version_id,'document_id',j.document_id,
    'kb_id',j.kb_id,'document_version',j.document_version,'id',j.id,'job_type',j.job_type,
    'pipeline_version',j.pipeline_version,'terminal_stage',j.terminal_stage,'status',j.status,
    'stage',j.stage,'idempotency_key',j.idempotency_key,'requester_subject_id',j.requester_subject_id,
    'trace_id',j.trace_id,'retry_count',j.retry_count,'max_retries',j.max_retries,
    'progress',jsonb_build_object('schema_version','1.0','completed_units',j.progress_completed_units,
        'total_units',j.progress_total_units),
    'failure',CASE WHEN j.failure_code IS NULL THEN NULL ELSE jsonb_build_object(
        'schema_version','1.0','code',j.failure_code,'message',j.failure_message,
        'retryable',j.failure_retryable,'outcome_unknown',j.failure_outcome_unknown) END,
    'created_at',j.created_at,'updated_at',j.updated_at,'started_at',j.started_at,'finished_at',j.finished_at
)
"""


class PostgresDocumentRepository(PostgresRbacRepository):
    """Keep document visibility, version selection and duplicate checks in PostgreSQL."""

    async def knowledge_base_status(self, kb_id: UUID, *, lock: bool = False) -> KnowledgeBaseStatus | None:
        cursor = await self.connection.execute(
            "SELECT status FROM knowledge_bases WHERE id=%s" + (" FOR UPDATE" if lock else ""),
            (kb_id,),
        )
        row = await cursor.fetchone()
        return KnowledgeBaseStatus(str(row[0])) if row is not None else None

    async def document_page(self, *, kb_id: UUID, page: int, page_size: int) -> DocumentPage:
        cursor = await self.connection.execute(
            f"""WITH filtered AS MATERIALIZED (
                    SELECT {DOCUMENT_JSON} AS document,{VERSION_JSON} AS version,
                           {JOB_JSON} AS ingestion_job,d.updated_at
                    FROM documents d
                    JOIN document_versions v ON v.document_id=d.id AND v.version=d.current_version
                    JOIN ingestion_jobs j ON j.document_version_id=v.id AND j.job_type='INGEST'
                    WHERE d.kb_id=%s AND d.deleted_at IS NULL
                    ORDER BY d.updated_at DESC,d.id
                ), page AS (
                    SELECT * FROM filtered LIMIT %s OFFSET %s
                )
                SELECT (SELECT count(*) FROM filtered),
                       COALESCE((SELECT jsonb_agg(jsonb_build_object(
                           'document',document,'version',version,'ingestion_job',ingestion_job,
                           'security_scan_status','NOT_CONFIGURED') ORDER BY updated_at DESC) FROM page),'[]'::jsonb)
            """,
            (kb_id, page_size, (page - 1) * page_size),
        )
        row = await cursor.fetchone()
        if row is None:
            raise RuntimeError("Document page query returned no row")
        return self._page(row)

    async def document_by_hash(self, *, kb_id: UUID, file_hash: str) -> DocumentRecord | None:
        cursor = await self.connection.execute(
            f"""SELECT {DOCUMENT_JSON},{VERSION_JSON},{JOB_JSON}
                FROM documents d
                JOIN document_versions v ON v.document_id=d.id AND v.version=d.current_version
                JOIN ingestion_jobs j ON j.document_version_id=v.id AND j.job_type='INGEST'
                WHERE d.kb_id=%s AND v.file_hash=%s AND v.status <> 'DELETED' AND d.deleted_at IS NULL
                LIMIT 1""",
            (kb_id, file_hash),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        return DocumentRecord(
            document=Document.model_validate(row[0]),
            version=DocumentVersion.model_validate(row[1]),
            ingestion_job=IngestionJob.model_validate(row[2]),
            security_scan_status="NOT_CONFIGURED",
        )

    async def document_by_id(self, *, kb_id: UUID, document_id: UUID, lock: bool = False) -> DocumentRecord | None:
        """Load the latest version and optionally serialize a new-version commit."""
        cursor = await self.connection.execute(
            f"""SELECT {DOCUMENT_JSON},{VERSION_JSON},{JOB_JSON}
                FROM documents d
                JOIN document_versions v ON v.document_id=d.id AND v.version=d.current_version
                JOIN ingestion_jobs j ON j.document_version_id=v.id AND j.job_type='INGEST'
                WHERE d.id=%s AND d.kb_id=%s AND d.deleted_at IS NULL"""
            + (" FOR UPDATE OF d" if lock else ""),
            (document_id, kb_id),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        return DocumentRecord(
            document=Document.model_validate(row[0]),
            version=DocumentVersion.model_validate(row[1]),
            ingestion_job=IngestionJob.model_validate(row[2]),
            security_scan_status="NOT_CONFIGURED",
        )

    async def has_active_version_hash(self, *, kb_id: UUID, file_hash: str) -> bool:
        cursor = await self.connection.execute(
            "SELECT EXISTS(SELECT 1 FROM document_versions WHERE kb_id=%s AND file_hash=%s AND status<>'DELETED')",
            (kb_id, file_hash),
        )
        row = await cursor.fetchone()
        return bool(row[0]) if row is not None else False

    async def ingestion_job(self, *, kb_id: UUID, job_id: UUID) -> IngestionJob | None:
        """Return a task snapshot only through its owning knowledge-base scope."""
        cursor = await self.connection.execute(
            f"""SELECT {JOB_JSON} FROM ingestion_jobs j
                WHERE j.id=%s AND j.kb_id=%s""",
            (job_id, kb_id),
        )
        row = await cursor.fetchone()
        return IngestionJob.model_validate(row[0]) if row is not None else None

    async def upload_session(
        self, *, kb_id: UUID, session_id: UUID, lock: bool = False
    ) -> DocumentUploadSessionRecord | None:
        """Load a session within its KB scope and optionally serialize state changes."""
        cursor = await self.connection.execute(
            "SELECT id,kb_id,requester_user_id,idempotency_key,trace_id,title,mime_type,file_size,file_hash,"
            "document_id,document_version_id,document_version,expected_current_version,object_key,storage_upload_id,status,part_size_bytes,"
            "part_count,completion_parts,result_document_version_id,result_duplicate,expires_at,created_at,updated_at "
            "FROM document_upload_sessions WHERE id=%s AND kb_id=%s" + (" FOR UPDATE" if lock else ""),
            (session_id, kb_id),
        )
        row = await cursor.fetchone()
        return self._upload_session(row) if row is not None else None

    async def upload_session_by_key(
        self, *, requester_user_id: UUID, idempotency_key: UUID, lock: bool = False
    ) -> DocumentUploadSessionRecord | None:
        """Find a retried browser request without exposing another user's session."""
        cursor = await self.connection.execute(
            "SELECT id,kb_id,requester_user_id,idempotency_key,trace_id,title,mime_type,file_size,file_hash,"
            "document_id,document_version_id,document_version,expected_current_version,object_key,storage_upload_id,status,part_size_bytes,"
            "part_count,completion_parts,result_document_version_id,result_duplicate,expires_at,created_at,updated_at "
            "FROM document_upload_sessions WHERE requester_user_id=%s AND idempotency_key=%s"
            + (" FOR UPDATE" if lock else ""),
            (requester_user_id, idempotency_key),
        )
        row = await cursor.fetchone()
        return self._upload_session(row) if row is not None else None

    async def create_upload_session(self, session: DocumentUploadSessionRecord) -> None:
        """Insert immutable upload intent and private S3 multipart references."""
        try:
            await self.connection.execute(
                "INSERT INTO document_upload_sessions(id,kb_id,requester_user_id,idempotency_key,trace_id,title,mime_type,"
                "file_size,file_hash,document_id,document_version_id,document_version,expected_current_version,"
                "object_key,storage_upload_id,status,"
                "part_size_bytes,part_count,completion_parts,result_document_version_id,expires_at,created_at,updated_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    session.id,
                    session.kb_id,
                    session.requester_user_id,
                    session.idempotency_key,
                    session.trace_id,
                    session.title,
                    session.mime_type,
                    session.file_size,
                    session.file_hash,
                    session.document_id,
                    session.document_version_id,
                    session.document_version,
                    session.expected_current_version,
                    session.object_key,
                    session.storage_upload_id,
                    session.status,
                    session.part_size_bytes,
                    session.part_count,
                    None,
                    None,
                    session.expires_at,
                    session.created_at,
                    session.updated_at,
                ),
            )
        except UniqueViolation as error:
            raise DocumentConflict() from error

    async def update_upload_session(
        self,
        *,
        session_id: UUID,
        status: UploadSessionStatus,
        completion_parts: tuple[tuple[int, str], ...] | None = None,
        result_document_version_id: UUID | None = None,
        result_duplicate: bool = False,
    ) -> None:
        """Persist an idempotent transition while the caller owns the row lock."""
        parts_json = (
            Jsonb([{"part_number": number, "etag": etag} for number, etag in completion_parts])
            if completion_parts is not None
            else None
        )
        active = status in {"UPLOADING", "COMPLETING", "ABORTING"}
        cursor = await self.connection.execute(
            "UPDATE document_upload_sessions SET status=%s,completion_parts=%s,result_document_version_id=%s,result_duplicate=%s,"
            "object_key=CASE WHEN %s THEN object_key ELSE NULL END,"
            "storage_upload_id=CASE WHEN %s THEN storage_upload_id ELSE NULL END,updated_at=clock_timestamp() "
            "WHERE id=%s",
            (status, parts_json, result_document_version_id, result_duplicate, active, active, session_id),
        )
        if cursor.rowcount != 1:
            raise DocumentConflict()

    async def document_by_version_id(self, *, kb_id: UUID, version_id: UUID) -> DocumentRecord | None:
        """Reload the exact result for an idempotent multipart completion."""
        cursor = await self.connection.execute(
            f"""SELECT {DOCUMENT_JSON},{VERSION_JSON},{JOB_JSON}
                FROM document_versions v
                JOIN documents d ON d.id=v.document_id
                JOIN ingestion_jobs j ON j.document_version_id=v.id AND j.job_type='INGEST'
                WHERE v.id=%s AND v.kb_id=%s AND d.deleted_at IS NULL""",
            (version_id, kb_id),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        return DocumentRecord(
            document=Document.model_validate(row[0]),
            version=DocumentVersion.model_validate(row[1]),
            ingestion_job=IngestionJob.model_validate(row[2]),
            security_scan_status="NOT_CONFIGURED",
        )

    async def create_upload(
        self,
        *,
        document: Document,
        version: DocumentVersion,
        original_bucket: str,
        original_object_key: str,
        ingestion_job: IngestionJob,
    ) -> DocumentRecord:
        try:
            await self.connection.execute(
                "INSERT INTO documents(id,kb_id,title,source_type,current_version,status,acl_policy_id,created_by,created_at,updated_at,deleted_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    document.id,
                    document.kb_id,
                    document.title,
                    document.source_type.value,
                    document.current_version,
                    document.status.value,
                    document.acl_policy_id,
                    document.created_by,
                    document.created_at,
                    document.updated_at,
                    document.deleted_at,
                ),
            )
            await self.connection.execute(
                "INSERT INTO document_versions(id,document_id,kb_id,version,status,mime_type,file_size,file_hash,pipeline_version,"
                "parser_name,parser_version,chunking_config_version,original_bucket,original_object_key,created_at,updated_at,published_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    version.document_version_id,
                    version.document_id,
                    version.kb_id,
                    version.document_version,
                    version.status.value,
                    version.mime_type,
                    version.file_size,
                    version.file_hash,
                    version.pipeline_version,
                    version.parser_name,
                    version.parser_version,
                    version.chunking_config_version,
                    original_bucket,
                    original_object_key,
                    version.created_at,
                    version.updated_at,
                    version.published_at,
                ),
            )
            await self.connection.execute(
                "INSERT INTO ingestion_jobs(id,document_version_id,document_id,kb_id,document_version,job_type,pipeline_version,"
                "terminal_stage,status,stage,idempotency_key,requester_subject_id,trace_id,retry_count,max_retries,"
                "progress_completed_units,progress_total_units,created_at,updated_at,started_at,finished_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    ingestion_job.id,
                    ingestion_job.document_version_id,
                    ingestion_job.document_id,
                    ingestion_job.kb_id,
                    ingestion_job.document_version,
                    ingestion_job.job_type.value,
                    ingestion_job.pipeline_version,
                    ingestion_job.terminal_stage.value,
                    ingestion_job.status.value,
                    ingestion_job.stage.value,
                    ingestion_job.idempotency_key,
                    ingestion_job.requester_subject_id,
                    ingestion_job.trace_id,
                    ingestion_job.retry_count,
                    ingestion_job.max_retries,
                    ingestion_job.progress.completed_units,
                    ingestion_job.progress.total_units,
                    ingestion_job.created_at,
                    ingestion_job.updated_at,
                    ingestion_job.started_at,
                    ingestion_job.finished_at,
                ),
            )
            # The outbox row shares this transaction, so a committed upload can
            # always be redispatched even if RabbitMQ is temporarily unavailable.
            await self.connection.execute(
                "INSERT INTO ingestion_dispatch_outbox(id,job_id,generation,queue_name,status) "
                "VALUES(%s,%s,0,%s,'PENDING')",
                (
                    uuid4(),
                    ingestion_job.id,
                    "cleanup" if ingestion_job.job_type.value == "DELETE" else "ingestion",
                ),
            )
        except UniqueViolation as error:
            raise DocumentConflict() from error
        return DocumentRecord(document, version, ingestion_job, "NOT_CONFIGURED")

    async def create_document_version(
        self,
        *,
        document: Document,
        expected_current_version: int,
        version: DocumentVersion,
        original_bucket: str,
        original_object_key: str,
        ingestion_job: IngestionJob,
    ) -> DocumentRecord:
        """Append one immutable source version and its dispatch intent atomically."""
        current = await self.document_by_id(kb_id=document.kb_id, document_id=document.id, lock=True)
        if (
            current is None
            or current.document.current_version != expected_current_version
            or version.document_version != expected_current_version + 1
            or version.document_id != document.id
            or version.kb_id != document.kb_id
            or document.current_version != version.document_version
            or current.document.status.value != "ACTIVE"
        ):
            raise DocumentConflict()
        await self.connection.execute(
            "UPDATE documents SET title=%s,current_version=%s,updated_at=%s WHERE id=%s",
            (document.title, document.current_version, document.updated_at, document.id),
        )
        try:
            await self.connection.execute(
                "INSERT INTO document_versions(id,document_id,kb_id,version,status,mime_type,file_size,file_hash,pipeline_version,"
                "parser_name,parser_version,chunking_config_version,original_bucket,original_object_key,created_at,updated_at,published_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    version.document_version_id,
                    version.document_id,
                    version.kb_id,
                    version.document_version,
                    version.status.value,
                    version.mime_type,
                    version.file_size,
                    version.file_hash,
                    version.pipeline_version,
                    version.parser_name,
                    version.parser_version,
                    version.chunking_config_version,
                    original_bucket,
                    original_object_key,
                    version.created_at,
                    version.updated_at,
                    version.published_at,
                ),
            )
        except UniqueViolation as error:
            raise DocumentConflict() from error
        await self.connection.execute(
            "INSERT INTO ingestion_jobs(id,document_version_id,document_id,kb_id,document_version,job_type,pipeline_version,"
            "terminal_stage,status,stage,idempotency_key,requester_subject_id,trace_id,retry_count,max_retries,"
            "progress_completed_units,progress_total_units,created_at,updated_at,started_at,finished_at) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                ingestion_job.id,
                ingestion_job.document_version_id,
                ingestion_job.document_id,
                ingestion_job.kb_id,
                ingestion_job.document_version,
                ingestion_job.job_type.value,
                ingestion_job.pipeline_version,
                ingestion_job.terminal_stage.value,
                ingestion_job.status.value,
                ingestion_job.stage.value,
                ingestion_job.idempotency_key,
                ingestion_job.requester_subject_id,
                ingestion_job.trace_id,
                ingestion_job.retry_count,
                ingestion_job.max_retries,
                ingestion_job.progress.completed_units,
                ingestion_job.progress.total_units,
                ingestion_job.created_at,
                ingestion_job.updated_at,
                ingestion_job.started_at,
                ingestion_job.finished_at,
            ),
        )
        await self.connection.execute(
            "INSERT INTO ingestion_dispatch_outbox(id,job_id,generation,queue_name,status) "
            "VALUES(%s,%s,0,'ingestion','PENDING')",
            (uuid4(), ingestion_job.id),
        )
        return DocumentRecord(document, version, ingestion_job, "NOT_CONFIGURED")

    @staticmethod
    def _page(row: tuple[object, object]) -> DocumentPage:
        total = cast(int, row[0])
        rows = cast(list[Mapping[str, object]], row[1])
        items = tuple(
            DocumentRecord(
                document=Document.model_validate(item["document"]),
                version=DocumentVersion.model_validate(item["version"]),
                ingestion_job=IngestionJob.model_validate(item["ingestion_job"]),
                security_scan_status="NOT_CONFIGURED",
            )
            for item in rows
        )
        return DocumentPage(items=items, total=total)

    @staticmethod
    def _upload_session(row: tuple[object, ...]) -> DocumentUploadSessionRecord:
        raw_parts = cast(list[Mapping[str, object]] | None, row[18])
        return DocumentUploadSessionRecord(
            id=cast(UUID, row[0]),
            kb_id=cast(UUID, row[1]),
            requester_user_id=cast(UUID, row[2]),
            idempotency_key=cast(UUID, row[3]),
            trace_id=str(row[4]).strip(),
            title=cast(str, row[5]),
            mime_type=cast(DocumentMimeType, row[6]),
            file_size=cast(int, row[7]),
            file_hash=str(row[8]).strip(),
            document_id=cast(UUID, row[9]),
            document_version_id=cast(UUID, row[10]),
            document_version=cast(int, row[11]),
            expected_current_version=cast(int | None, row[12]),
            object_key=cast(str | None, row[13]),
            storage_upload_id=cast(str | None, row[14]),
            status=cast(UploadSessionStatus, row[15]),
            part_size_bytes=cast(int, row[16]),
            part_count=cast(int, row[17]),
            completion_parts=(
                tuple((cast(int, part["part_number"]), cast(str, part["etag"])) for part in raw_parts)
                if raw_parts is not None
                else None
            ),
            result_document_version_id=cast(UUID | None, row[19]),
            result_duplicate=cast(bool, row[20]),
            expires_at=cast(datetime, row[21]),
            created_at=cast(datetime, row[22]),
            updated_at=cast(datetime, row[23]),
        )
