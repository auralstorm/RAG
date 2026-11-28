"""Persistence ports for document upload and administrative listing."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import UUID

from app.modules.documents.domain.contracts import Document, DocumentVersion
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


class DocumentRepository(RbacRepository, Protocol):
    async def knowledge_base_status(self, kb_id: UUID, *, lock: bool = False) -> KnowledgeBaseStatus | None: ...

    async def document_page(self, *, kb_id: UUID, page: int, page_size: int) -> DocumentPage: ...

    async def document_by_hash(self, *, kb_id: UUID, file_hash: str) -> DocumentRecord | None: ...

    async def document_by_id(self, *, kb_id: UUID, document_id: UUID, lock: bool = False) -> DocumentRecord | None: ...

    async def has_active_version_hash(self, *, kb_id: UUID, file_hash: str) -> bool: ...

    async def ingestion_job(self, *, kb_id: UUID, job_id: UUID) -> IngestionJob | None: ...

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
