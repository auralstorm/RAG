"""Public document upload and listing DTOs."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.api.schemas.common import HttpContract
from app.modules.documents.domain.contracts import Document, DocumentMimeType, DocumentVersion
from app.modules.ingestion.domain.contracts import IngestionJob
from app.modules.knowledge_base.domain.contracts import ContentHash


class DocumentAdminView(HttpContract):
    document: Document
    version: DocumentVersion
    ingestion_job: IngestionJob
    security_scan_status: Literal["NOT_CONFIGURED"]


class DocumentPageResponse(HttpContract):
    items: list[DocumentAdminView]
    total: int = Field(ge=0, strict=True)
    page: int = Field(ge=1, strict=True)
    page_size: int = Field(ge=1, le=100, strict=True)


class DocumentUploadResponse(HttpContract):
    item: DocumentAdminView
    duplicate: bool


class DocumentUploadStartRequest(HttpContract):
    title: str = Field(min_length=1, max_length=512)
    mime_type: DocumentMimeType
    file_size: int = Field(gt=0, strict=True)
    file_hash: ContentHash


class DocumentUploadPart(HttpContract):
    part_number: int = Field(ge=1, le=10_000, strict=True)
    url: str = Field(min_length=1, repr=False)
    uploaded_etag: str | None = Field(default=None, min_length=1, max_length=128)


class DocumentUploadSessionView(HttpContract):
    id: UUID
    part_size_bytes: int = Field(ge=5_242_880, strict=True)
    expires_at: datetime
    parts: list[DocumentUploadPart]


class DocumentUploadStartResponse(HttpContract):
    session: DocumentUploadSessionView | None
    item: DocumentAdminView | None
    duplicate: bool

    @model_validator(mode="after")
    def require_one_result(self) -> "DocumentUploadStartResponse":
        if self.duplicate != (self.item is not None) or self.duplicate == (self.session is not None):
            raise ValueError("Upload start must return either a duplicate item or a new session")
        return self


class DocumentUploadPartResponse(HttpContract):
    part_number: int = Field(ge=1, le=10_000, strict=True)
    url: str = Field(min_length=1, repr=False)
    expires_at: datetime


class DocumentUploadPartETag(HttpContract):
    part_number: int = Field(ge=1, le=10_000, strict=True)
    etag: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9+/=_-]+$")


class DocumentUploadCompleteRequest(HttpContract):
    parts: list[DocumentUploadPartETag] = Field(min_length=1, max_length=10_000)

    @model_validator(mode="after")
    def require_unique_parts(self) -> "DocumentUploadCompleteRequest":
        numbers = [part.part_number for part in self.parts]
        if numbers != sorted(set(numbers)):
            raise ValueError("Multipart parts must be unique and ordered")
        return self


class DocumentQuery(HttpContract):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
