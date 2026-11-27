"""Public document upload and listing DTOs."""

from typing import Literal

from pydantic import Field

from app.api.schemas.common import HttpContract
from app.modules.documents.domain.contracts import Document, DocumentVersion
from app.modules.ingestion.domain.contracts import IngestionJob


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


class DocumentQuery(HttpContract):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
