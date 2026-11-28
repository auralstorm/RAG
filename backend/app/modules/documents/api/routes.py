"""Admin document upload and status routes."""

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from typing import Annotated, TypeVar
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response

from app.api.audit_context import audit_context
from app.api.errors import PublicHTTPException
from app.api.schemas.common import ApiErrorEnvelope
from app.modules.documents.api.schemas import (
    DocumentAdminView,
    DocumentPageResponse,
    DocumentQuery,
    DocumentUploadCompleteRequest,
    DocumentUploadPart,
    DocumentUploadPartResponse,
    DocumentUploadResponse,
    DocumentUploadSessionView,
    DocumentUploadStartRequest,
    DocumentUploadStartResponse,
)
from app.modules.documents.application.management import (
    DocumentService,
    DocumentUploadRejected,
    DocumentUploadStartResult,
    DocumentUploadTooLarge,
)
from app.modules.documents.domain.repository import (
    DocumentConflict,
    DocumentNotFound,
    DocumentRecord,
    DocumentUnavailable,
)
from app.modules.iam.api.security import guard_origin
from app.modules.iam.domain.rbac import AuthorizationDenied
from app.modules.iam.domain.sessions import Application, AuthenticationDenied, AuthenticationUnavailable
from app.modules.ingestion.domain.contracts import IngestionJob

ResultT = TypeVar("ResultT")
DOCUMENT_TOO_LARGE_RESPONSE = {"model": ApiErrorEnvelope, "description": "文档大小超出限制"}


def create_document_router(service: DocumentService | None, origins: Mapping[Application, list[str]]) -> APIRouter:
    """Build resource-scoped document routes without exposing storage references."""
    router = APIRouter(prefix="/api/v1/admin", tags=["documents"])

    def current_service() -> DocumentService:
        if service is None:
            raise DocumentUnavailable()
        return service

    def access_token(request: Request) -> str:
        guard_origin(request, "admin", origins)
        access = request.cookies.get("er_admin_access", "")
        if not access:
            raise HTTPException(401)
        return access

    async def invoke(operation: Callable[[], Awaitable[ResultT]], response: Response) -> ResultT:
        response.headers["Cache-Control"] = "no-store"
        try:
            return await operation()
        except AuthenticationDenied:
            raise HTTPException(401) from None
        except AuthorizationDenied:
            raise HTTPException(403) from None
        except DocumentUploadTooLarge:
            raise PublicHTTPException(413, code="PAYLOAD_TOO_LARGE", message="文档大小超出限制") from None
        except DocumentUploadRejected:
            raise HTTPException(400) from None
        except DocumentConflict:
            raise HTTPException(409) from None
        except DocumentNotFound:
            raise HTTPException(404) from None
        except (AuthenticationUnavailable, DocumentUnavailable):
            raise HTTPException(503) from None

    def view(record: DocumentRecord) -> DocumentAdminView:
        return DocumentAdminView(
            document=record.document,
            version=record.version,
            ingestion_job=record.ingestion_job,
            security_scan_status=record.security_scan_status,
        )

    def upload_start_view(result: DocumentUploadStartResult) -> DocumentUploadStartResponse:
        return DocumentUploadStartResponse(
            session=(
                DocumentUploadSessionView(
                    id=result.plan.id,
                    part_size_bytes=result.plan.part_size_bytes,
                    expires_at=result.plan.expires_at,
                    parts=[
                        DocumentUploadPart(
                            part_number=part.part_number,
                            url=part.url,
                            uploaded_etag=part.uploaded_etag,
                        )
                        for part in result.plan.parts
                    ],
                )
                if result.plan is not None
                else None
            ),
            item=view(result.item) if result.item is not None else None,
            duplicate=result.duplicate,
        )

    @router.get("/knowledge-bases/{kb_id}/documents", response_model=DocumentPageResponse)
    async def list_documents(
        kb_id: UUID,
        request: Request,
        response: Response,
        query: Annotated[DocumentQuery, Query()],
    ) -> DocumentPageResponse:
        page = await invoke(
            lambda: current_service().list_documents(
                access_token(request), kb_id, page=query.page, page_size=query.page_size
            ),
            response,
        )
        return DocumentPageResponse(
            items=[view(item) for item in page.items],
            total=page.total,
            page=query.page,
            page_size=query.page_size,
        )

    @router.get(
        "/knowledge-bases/{kb_id}/ingestion-jobs/{job_id}",
        response_model=IngestionJob,
        summary="Read an ingestion job status",
    )
    async def get_ingestion_job(
        kb_id: UUID,
        job_id: UUID,
        request: Request,
        response: Response,
    ) -> IngestionJob:
        return await invoke(
            lambda: current_service().get_ingestion_job(access_token(request), kb_id, job_id),
            response,
        )

    @router.post(
        "/knowledge-bases/{kb_id}/documents",
        response_model=DocumentUploadResponse,
        status_code=201,
        responses={
            200: {"model": DocumentUploadResponse, "description": "Existing document with identical content"},
            413: DOCUMENT_TOO_LARGE_RESPONSE,
        },
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    mime_type: {
                        "schema": {"type": "string", "format": "binary"},
                    }
                    for mime_type in (
                        "application/octet-stream",
                        "text/markdown",
                        "application/pdf",
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            },
        },
    )
    async def upload_document(
        kb_id: UUID,
        request: Request,
        response: Response,
        file_name: Annotated[str, Header(alias="X-File-Name", min_length=1, max_length=8192)],
    ) -> DocumentUploadResponse:
        guard_origin(request, "admin", origins, mutation=True)
        name = file_name
        mime_type = request.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        content_length_header = request.headers.get("Content-Length")
        try:
            content_length = int(content_length_header) if content_length_header is not None else None
        except ValueError:
            raise HTTPException(400) from None
        correlated = audit_context(request)
        body: AsyncIterator[bytes] = request.stream()
        record, duplicate = await invoke(
            lambda: current_service().upload_document(
                access_token(request),
                kb_id,
                title=name,
                mime_type=mime_type,
                content_length=content_length,
                body=body,
                request_id=correlated.request_id,
                trace_id=correlated.trace_id,
                csrf_token=request.headers.get("X-CSRF-Token", ""),
                ip_address=correlated.ip_address,
            ),
            response,
        )
        if duplicate:
            response.status_code = 200
        return DocumentUploadResponse(item=view(record), duplicate=duplicate)

    @router.post(
        "/knowledge-bases/{kb_id}/documents/{document_id}/versions",
        response_model=DocumentUploadResponse,
        status_code=201,
        responses={
            200: {"model": DocumentUploadResponse, "description": "Current document version has identical content"},
            413: DOCUMENT_TOO_LARGE_RESPONSE,
        },
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    mime_type: {"schema": {"type": "string", "format": "binary"}}
                    for mime_type in (
                        "application/octet-stream",
                        "text/markdown",
                        "application/pdf",
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            },
        },
    )
    async def upload_document_version(
        kb_id: UUID,
        document_id: UUID,
        request: Request,
        response: Response,
        file_name: Annotated[str, Header(alias="X-File-Name", min_length=1, max_length=8192)],
        expected_current_version: Annotated[int, Header(alias="X-Expected-Document-Version", ge=1)],
    ) -> DocumentUploadResponse:
        guard_origin(request, "admin", origins, mutation=True)
        mime_type = request.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        content_length_header = request.headers.get("Content-Length")
        try:
            content_length = int(content_length_header) if content_length_header is not None else None
        except ValueError:
            raise HTTPException(400) from None
        correlated = audit_context(request)
        record, duplicate = await invoke(
            lambda: current_service().upload_document_version(
                access_token(request),
                kb_id,
                document_id,
                expected_current_version=expected_current_version,
                title=file_name,
                mime_type=mime_type,
                content_length=content_length,
                body=request.stream(),
                request_id=correlated.request_id,
                trace_id=correlated.trace_id,
                csrf_token=request.headers.get("X-CSRF-Token", ""),
                ip_address=correlated.ip_address,
            ),
            response,
        )
        if duplicate:
            response.status_code = 200
        return DocumentUploadResponse(item=view(record), duplicate=duplicate)

    @router.post(
        "/knowledge-bases/{kb_id}/document-upload-sessions",
        response_model=DocumentUploadStartResponse,
        status_code=201,
        responses={
            200: {"model": DocumentUploadStartResponse, "description": "Existing content or idempotent retry"},
            413: DOCUMENT_TOO_LARGE_RESPONSE,
        },
    )
    async def start_document_upload(
        kb_id: UUID,
        payload: DocumentUploadStartRequest,
        request: Request,
        response: Response,
        idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
    ) -> DocumentUploadStartResponse:
        guard_origin(request, "admin", origins, mutation=True)
        correlated = audit_context(request)
        result = await invoke(
            lambda: current_service().start_upload_session(
                access_token(request),
                kb_id,
                idempotency_key=idempotency_key,
                title=payload.title,
                mime_type=payload.mime_type,
                file_size=payload.file_size,
                file_hash=payload.file_hash,
                request_id=correlated.request_id,
                trace_id=correlated.trace_id,
                csrf_token=request.headers.get("X-CSRF-Token", ""),
                ip_address=correlated.ip_address,
            ),
            response,
        )
        if result.duplicate:
            response.status_code = 200
        return upload_start_view(result)

    @router.post(
        "/knowledge-bases/{kb_id}/documents/{document_id}/versions/upload-sessions",
        response_model=DocumentUploadStartResponse,
        status_code=201,
        responses={
            200: {"model": DocumentUploadStartResponse, "description": "Current content or idempotent retry"},
            413: DOCUMENT_TOO_LARGE_RESPONSE,
        },
    )
    async def start_document_version_upload(
        kb_id: UUID,
        document_id: UUID,
        payload: DocumentUploadStartRequest,
        request: Request,
        response: Response,
        idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
        expected_current_version: Annotated[int, Header(alias="X-Expected-Document-Version", ge=1)],
    ) -> DocumentUploadStartResponse:
        guard_origin(request, "admin", origins, mutation=True)
        correlated = audit_context(request)
        result = await invoke(
            lambda: current_service().start_upload_session(
                access_token(request),
                kb_id,
                idempotency_key=idempotency_key,
                title=payload.title,
                mime_type=payload.mime_type,
                file_size=payload.file_size,
                file_hash=payload.file_hash,
                request_id=correlated.request_id,
                trace_id=correlated.trace_id,
                csrf_token=request.headers.get("X-CSRF-Token", ""),
                ip_address=correlated.ip_address,
                document_id=document_id,
                expected_current_version=expected_current_version,
            ),
            response,
        )
        if result.duplicate:
            response.status_code = 200
        return upload_start_view(result)

    @router.post(
        "/knowledge-bases/{kb_id}/document-upload-sessions/{session_id}/parts/{part_number}",
        response_model=DocumentUploadPartResponse,
    )
    async def presign_document_upload_part(
        kb_id: UUID,
        session_id: UUID,
        part_number: int,
        request: Request,
        response: Response,
    ) -> DocumentUploadPartResponse:
        guard_origin(request, "admin", origins, mutation=True)
        result = await invoke(
            lambda: current_service().presign_upload_part(
                access_token(request),
                kb_id,
                session_id,
                part_number,
                csrf_token=request.headers.get("X-CSRF-Token", ""),
            ),
            response,
        )
        return DocumentUploadPartResponse(
            part_number=result.part_number,
            url=result.url,
            expires_at=result.expires_at,
        )

    @router.post(
        "/knowledge-bases/{kb_id}/document-upload-sessions/{session_id}/complete",
        response_model=DocumentUploadResponse,
        status_code=201,
        responses={
            200: {"model": DocumentUploadResponse, "description": "Idempotent completion or duplicate content"},
            413: DOCUMENT_TOO_LARGE_RESPONSE,
        },
    )
    async def complete_document_upload(
        kb_id: UUID,
        session_id: UUID,
        payload: DocumentUploadCompleteRequest,
        request: Request,
        response: Response,
    ) -> DocumentUploadResponse:
        guard_origin(request, "admin", origins, mutation=True)
        correlated = audit_context(request)
        record, duplicate = await invoke(
            lambda: current_service().complete_upload_session(
                access_token(request),
                kb_id,
                session_id,
                tuple((part.part_number, part.etag) for part in payload.parts),
                request_id=correlated.request_id,
                trace_id=correlated.trace_id,
                csrf_token=request.headers.get("X-CSRF-Token", ""),
                ip_address=correlated.ip_address,
            ),
            response,
        )
        if duplicate:
            response.status_code = 200
        return DocumentUploadResponse(item=view(record), duplicate=duplicate)

    @router.delete(
        "/knowledge-bases/{kb_id}/document-upload-sessions/{session_id}",
        status_code=204,
    )
    async def abort_document_upload(
        kb_id: UUID,
        session_id: UUID,
        request: Request,
        response: Response,
    ) -> Response:
        guard_origin(request, "admin", origins, mutation=True)
        await invoke(
            lambda: current_service().abort_upload_session(
                access_token(request),
                kb_id,
                session_id,
                csrf_token=request.headers.get("X-CSRF-Token", ""),
            ),
            response,
        )
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return router
