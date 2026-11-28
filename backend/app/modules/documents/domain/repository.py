"""Persistence ports for document upload and administrative listing."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from app.modules.documents.domain.contracts import Document, DocumentMimeType, DocumentVersion
from app.modules.iam.domain.rbac import RbacRepository
from app.modules.ingestion.domain.contracts import IngestionJob
from app.modules.knowledge_base.domain.contracts import KnowledgeBaseStatus


class DocumentConflict(ValueError):
    """The upload conflicts with an existing version or lifecycle state."""


class DocumentNotFound(LookupError):
    """The requested document is not visible to the current caller."""


class DocumentUnavailable(RuntimeError):
    """Document persistence or object storage could not complete safely."""


@dataclass(frozen=True)
class DocumentRecord:
    document: Document
    version: DocumentVersion
    ingestion_job: IngestionJob
    security_scan_status: Literal["NOT_CONFIGURED"]


@dataclass(frozen=True)
class DocumentPage:
    items: tuple[DocumentRecord, ...]
    total: int


type DocumentBody = AsyncIterator[bytes]


UploadSessionStatus = Literal["UPLOADING", "COMPLETING", "ABORTING", "COMPLETED", "ABORTED", "FAILED", "EXPIRED"]


@dataclass(frozen=True, slots=True)
class DocumentUploadSessionRecord:
    """Private multipart facts; storage identifiers and completion ETags never leave the backend."""

    id: UUID
    kb_id: UUID
    requester_user_id: UUID
    idempotency_key: UUID
    trace_id: str
    title: str
    mime_type: DocumentMimeType
    file_size: int
    file_hash: str
    document_id: UUID
    document_version_id: UUID
    document_version: int
    expected_current_version: int | None
    object_key: str | None
    storage_upload_id: str | None
    status: UploadSessionStatus
    part_size_bytes: int
    part_count: int
    completion_parts: tuple[tuple[int, str], ...] | None
    result_document_version_id: UUID | None
    result_duplicate: bool
    expires_at: datetime
    created_at: datetime
    updated_at: datetime


class DocumentRepository(RbacRepository, Protocol):
    async def knowledge_base_status(self, kb_id: UUID, *, lock: bool = False) -> KnowledgeBaseStatus | None: ...

    async def document_page(self, *, kb_id: UUID, page: int, page_size: int) -> DocumentPage: ...

    async def document_by_hash(self, *, kb_id: UUID, file_hash: str) -> DocumentRecord | None: ...

    async def document_by_id(self, *, kb_id: UUID, document_id: UUID, lock: bool = False) -> DocumentRecord | None: ...

    async def has_active_version_hash(self, *, kb_id: UUID, file_hash: str) -> bool: ...

    async def ingestion_job(self, *, kb_id: UUID, job_id: UUID) -> IngestionJob | None: ...

    async def upload_session(
        self, *, kb_id: UUID, session_id: UUID, lock: bool = False
    ) -> DocumentUploadSessionRecord | None: ...

    async def upload_session_by_key(
        self, *, requester_user_id: UUID, idempotency_key: UUID, lock: bool = False
    ) -> DocumentUploadSessionRecord | None: ...

    async def create_upload_session(self, session: DocumentUploadSessionRecord) -> None: ...

    async def update_upload_session(
        self,
        *,
        session_id: UUID,
        status: UploadSessionStatus,
        completion_parts: tuple[tuple[int, str], ...] | None = None,
        result_document_version_id: UUID | None = None,
        result_duplicate: bool = False,
    ) -> None: ...

    async def document_by_version_id(self, *, kb_id: UUID, version_id: UUID) -> DocumentRecord | None: ...

    async def create_upload(
        self,
        *,
        document: Document,
        version: DocumentVersion,
        original_bucket: str,
        original_object_key: str,
        ingestion_job: IngestionJob,
    ) -> DocumentRecord: ...

    async def create_document_version(
        self,
        *,
        document: Document,
        expected_current_version: int,
        version: DocumentVersion,
        original_bucket: str,
        original_object_key: str,
        ingestion_job: IngestionJob,
    ) -> DocumentRecord: ...


type DocumentTransaction = Callable[[], AbstractAsyncContextManager[DocumentRepository]]
