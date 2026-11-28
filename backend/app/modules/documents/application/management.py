"""Authorized document upload and listing use cases."""

import asyncio
import hashlib
import hmac
import tempfile
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from ipaddress import IPv4Address, IPv6Address
from pathlib import Path
from typing import BinaryIO, Protocol, cast
from urllib.parse import unquote
from uuid import UUID, uuid4

from app.modules.audit.application.recording import security_event
from app.modules.audit.domain.contracts import AuditAction, AuditResult, AuditSnapshot
from app.modules.audit.domain.recording import AuditContext
from app.modules.documents.domain.contracts import (
    Document,
    DocumentMimeType,
    DocumentSourceType,
    DocumentStatus,
    DocumentVersion,
    DocumentVersionRef,
    DocumentVersionStatus,
)
from app.modules.documents.domain.repository import (
    DocumentBody,
    DocumentConflict,
    DocumentNotFound,
    DocumentPage,
    DocumentRecord,
    DocumentRepository,
    DocumentTransaction,
    DocumentUnavailable,
    DocumentUploadSessionRecord,
)
from app.modules.iam.domain.rbac import AuthorizationDenied
from app.modules.ingestion.domain.contracts import (
    IngestionJob,
    IngestionJobStatus,
    IngestionJobType,
    IngestionProgress,
    IngestionStage,
    ingestion_job_key,
)
from app.modules.knowledge_base.domain.contracts import KnowledgeBaseStatus
from app.modules.policy.application.enforcement import Authority, PolicyEnforcer


class DocumentUploadRejected(ValueError):
    """The upload does not satisfy the bounded file contract."""


class DocumentUploadTooLarge(DocumentUploadRejected):
    """The document exceeds the configured upload size limit."""


class MultipartPartsIncomplete(DocumentUploadRejected):
    """The selected part manifest does not match the parts currently stored by S3."""


class ObjectStore(Protocol):
    def put_object(
        self,
        bucket_name: str,
        object_name: str,
        data: BinaryIO,
        length: int,
        *,
        content_type: str,
        part_size: int,
    ) -> object: ...

    def stat_object(self, bucket_name: str, object_name: str) -> object: ...

    def remove_object(self, bucket_name: str, object_name: str) -> None: ...

    def create_multipart_upload(self, bucket_name: str, object_name: str, content_type: str) -> str: ...

    def presign_upload_part(
        self,
        bucket_name: str,
        object_name: str,
        upload_id: str,
        part_number: int,
        *,
        expires_seconds: int,
    ) -> str: ...

    def list_uploaded_parts(
        self, bucket_name: str, object_name: str, upload_id: str
    ) -> tuple[tuple[int, str, int], ...]: ...

    def complete_multipart_upload(
        self, bucket_name: str, object_name: str, upload_id: str, parts: list[tuple[int, str]]
    ) -> None: ...

    def abort_multipart_upload(self, bucket_name: str, object_name: str, upload_id: str) -> None: ...

    def stat_object_if_exists(self, bucket_name: str, object_name: str) -> object | None: ...

    def read_object_chunks(self, bucket_name: str, object_name: str, *, chunk_size: int) -> Iterator[bytes]: ...


type ObjectStoreFactory = Callable[[], AbstractContextManager[ObjectStore]]


@dataclass(frozen=True, slots=True)
class PresignedUploadPart:
    part_number: int
    url: str = field(repr=False)
    expires_at: datetime
    uploaded_etag: str | None = None


@dataclass(frozen=True, slots=True)
class DocumentUploadPlan:
    id: UUID
    part_size_bytes: int
    expires_at: datetime
    parts: tuple[PresignedUploadPart, ...]


@dataclass(frozen=True, slots=True)
class DocumentUploadStartResult:
    item: DocumentRecord | None
    plan: DocumentUploadPlan | None
    duplicate: bool


class DocumentService:
    """Coordinate policy, durable upload facts and server-side multipart storage."""

    _MIME_BY_SUFFIX = {
        ".md": "text/markdown",
        ".markdown": "text/markdown",
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }

    def __init__(
        self,
        transactions: DocumentTransaction,
        enforcer: PolicyEnforcer,
        storage: ObjectStoreFactory,
        *,
        bucket: str,
        max_upload_bytes: int,
        part_size_bytes: int,
        pipeline_version: str,
        max_retries: int,
    ) -> None:
        self.transactions = transactions
        self.enforcer = enforcer
        self.storage = storage
        self.bucket = bucket
        self.max_upload_bytes = max_upload_bytes
        self.part_size_bytes = part_size_bytes
        self.pipeline_version = pipeline_version
        self.max_retries = max_retries

    async def start_upload_session(
        self,
        token: str,
        kb_id: UUID,
        *,
        idempotency_key: UUID,
        title: str,
        mime_type: str,
        file_size: int,
        file_hash: str,
        request_id: UUID,
        trace_id: str,
        csrf_token: str,
        ip_address: IPv4Address | IPv6Address | None,
        document_id: UUID | None = None,
        expected_current_version: int | None = None,
    ) -> DocumentUploadStartResult:
        """Authorize, deduplicate, and persist a version-bound multipart intent."""
        normalized_title = self._normalize_title(title)
        normalized_mime_type = self._validate_metadata(normalized_title, mime_type, file_size)
        if len(file_hash) != 64 or any(char not in "0123456789abcdef" for char in file_hash):
            raise DocumentUploadRejected("File hash is invalid")
        if (document_id is None) != (expected_current_version is None):
            raise DocumentUploadRejected("Version uploads require the current document version")

        now = datetime.now(UTC)
        async with self.transactions() as repository:
            authority = await self._authority(repository, token)
            self._require_write(authority, kb_id, csrf_token)
            await self._require_uploadable_knowledge_base(repository, kb_id)
            existing = await repository.upload_session_by_key(
                requester_user_id=authority.session.user.id,
                idempotency_key=idempotency_key,
                lock=True,
            )
            if existing is not None:
                self._require_matching_upload_intent(
                    existing,
                    kb_id=kb_id,
                    title=normalized_title,
                    mime_type=normalized_mime_type,
                    file_size=file_size,
                    file_hash=file_hash,
                    document_id=document_id,
                    expected_current_version=expected_current_version,
                )
                if existing.status == "COMPLETED":
                    if existing.result_document_version_id is None:
                        raise DocumentUnavailable("Completed upload has no document version result")
                    result = await repository.document_by_version_id(
                        kb_id=kb_id,
                        version_id=existing.result_document_version_id,
                    )
                    if result is None:
                        raise DocumentNotFound()
                    return DocumentUploadStartResult(
                        item=result,
                        plan=None,
                        duplicate=existing.result_duplicate,
                    )
                if existing.status in {"UPLOADING", "COMPLETING"} and now < existing.expires_at:
                    return DocumentUploadStartResult(
                        item=None,
                        plan=await self._upload_plan(existing),
                        duplicate=False,
                    )
                raise DocumentConflict()

            duplicate = await self._find_duplicate_upload(
                repository,
                kb_id=kb_id,
                file_hash=file_hash,
                document_id=document_id,
                expected_current_version=expected_current_version,
            )
            if duplicate is not None:
                return DocumentUploadStartResult(item=duplicate, plan=None, duplicate=True)

        document_id = document_id or uuid4()
        document_version = (expected_current_version + 1) if expected_current_version is not None else 1
        version_id = uuid4()
        session_id = uuid4()
        object_key = f"documents/{kb_id}/{document_id}/{document_version}/{session_id.hex}"
        try:
            storage_upload_id = await asyncio.to_thread(
                self._create_multipart_upload,
                object_key,
                normalized_mime_type,
            )
        except Exception as error:
            raise DocumentUnavailable("Document multipart storage is unavailable") from error

        part_count = (file_size + self.part_size_bytes - 1) // self.part_size_bytes
        if part_count > 10_000:
            await self._abort_multipart(object_key, storage_upload_id)
            raise DocumentUploadRejected("File requires too many upload parts")
        expires_at = now + timedelta(hours=24)
        session = DocumentUploadSessionRecord(
            id=session_id,
            kb_id=kb_id,
            requester_user_id=authority.session.user.id,
            idempotency_key=idempotency_key,
            trace_id=trace_id,
            title=normalized_title,
            mime_type=normalized_mime_type,
            file_size=file_size,
            file_hash=file_hash,
            document_id=document_id,
            document_version_id=version_id,
            document_version=document_version,
            expected_current_version=expected_current_version,
            object_key=object_key,
            storage_upload_id=storage_upload_id,
            status="UPLOADING",
            part_size_bytes=self.part_size_bytes,
            part_count=part_count,
            completion_parts=None,
            result_document_version_id=None,
            result_duplicate=False,
            expires_at=expires_at,
            created_at=now,
            updated_at=now,
        )
        try:
            async with self.transactions() as repository:
                authority = await self._authority(repository, token)
                self._require_write(authority, kb_id, csrf_token)
                await self._require_uploadable_knowledge_base(repository, kb_id)
                await self._validate_upload_target(
                    repository,
                    kb_id=kb_id,
                    file_hash=file_hash,
                    document_id=document_id if expected_current_version is not None else None,
                    expected_current_version=expected_current_version,
                )
                await repository.create_upload_session(session)
                await repository.audit(
                    security_event(
                        AuditContext(request_id, trace_id, ip_address),
                        AuditAction.LIFECYCLE_CHANGE,
                        AuditResult.SUCCEEDED,
                        actor_user_id=authority.session.user.id,
                        roles=tuple(item.role for item in authority.roles),
                        object_id=session_id,
                        before=AuditSnapshot(enabled=False),
                        after=AuditSnapshot(enabled=True),
                    )
                )
        except DocumentUnavailable:
            # A lost database acknowledgement cannot prove that the session was rolled back.
            raise
        except Exception:
            await self._abort_multipart(object_key, storage_upload_id)
            raise
        return DocumentUploadStartResult(item=None, plan=await self._upload_plan(session), duplicate=False)

    async def presign_upload_part(
        self,
        token: str,
        kb_id: UUID,
        session_id: UUID,
        part_number: int,
        *,
        csrf_token: str,
    ) -> PresignedUploadPart:
        """Reissue one short-lived URL so a failed or expired part can be retried alone."""
        if part_number < 1:
            raise DocumentUploadRejected("Upload part number is invalid")
        async with self.transactions() as repository:
            authority = await self._authority(repository, token)
            self._require_write(authority, kb_id, csrf_token)
            await self._require_uploadable_knowledge_base(repository, kb_id)
            session = await repository.upload_session(kb_id=kb_id, session_id=session_id)
            self._require_upload_session_owner(session, authority.session.user.id)
            if (
                session is None
                or session.status != "UPLOADING"
                or datetime.now(UTC) >= session.expires_at
                or part_number > session.part_count
                or session.object_key is None
                or session.storage_upload_id is None
            ):
                raise DocumentConflict()
        return await self._presigned_part(session, part_number)

    async def abort_upload_session(
        self,
        token: str,
        kb_id: UUID,
        session_id: UUID,
        *,
        csrf_token: str,
    ) -> None:
        """Fence completion before aborting the private S3 multipart upload."""
        async with self.transactions() as repository:
            authority = await self._authority(repository, token)
            self._require_write(authority, kb_id, csrf_token)
            await self._require_uploadable_knowledge_base(repository, kb_id)
            session = await repository.upload_session(kb_id=kb_id, session_id=session_id, lock=True)
            self._require_upload_session_owner(session, authority.session.user.id)
            if session is None:
                raise DocumentNotFound()
            if session.status in {"ABORTED", "EXPIRED"}:
                return
            if session.status != "UPLOADING" or session.object_key is None or session.storage_upload_id is None:
                raise DocumentConflict()
            await repository.update_upload_session(session_id=session.id, status="ABORTING")

        try:
            await asyncio.to_thread(self._abort_multipart_sync, session.object_key, session.storage_upload_id)
        except Exception as error:
            raise DocumentUnavailable("Document multipart storage is unavailable") from error
        async with self.transactions() as repository:
            await repository.update_upload_session(session_id=session.id, status="ABORTED")

    async def complete_upload_session(
        self,
        token: str,
        kb_id: UUID,
        session_id: UUID,
        parts: tuple[tuple[int, str], ...],
        *,
        request_id: UUID,
        trace_id: str,
        csrf_token: str,
        ip_address: IPv4Address | IPv6Address | None,
    ) -> tuple[DocumentRecord, bool]:
        """Verify uploaded bytes before atomically creating their version and ingestion intent."""
        async with self.transactions() as repository:
            authority = await self._authority(repository, token)
            self._require_write(authority, kb_id, csrf_token)
            await self._require_uploadable_knowledge_base(repository, kb_id)
            session = await repository.upload_session(kb_id=kb_id, session_id=session_id, lock=True)
            self._require_upload_session_owner(session, authority.session.user.id)
            if session is None:
                raise DocumentNotFound()
            if session.status == "COMPLETED":
                if session.result_document_version_id is None:
                    raise DocumentUnavailable("Completed upload has no document version result")
                record = await repository.document_by_version_id(
                    kb_id=kb_id,
                    version_id=session.result_document_version_id,
                )
                if record is None:
                    raise DocumentNotFound()
                return record, session.result_duplicate
            if session.status == "UPLOADING":
                if datetime.now(UTC) >= session.expires_at:
                    raise DocumentConflict()
                parts = self._validate_part_manifest(session, parts)
                await repository.update_upload_session(
                    session_id=session.id,
                    status="COMPLETING",
                    completion_parts=parts,
                )
            elif session.status == "COMPLETING":
                if session.completion_parts != parts:
                    raise DocumentConflict()
            else:
                raise DocumentConflict()

        try:
            actual_hash, actual_size = await asyncio.to_thread(self._complete_and_hash_object, session, parts)
        except MultipartPartsIncomplete:
            async with self.transactions() as repository:
                current = await repository.upload_session(kb_id=kb_id, session_id=session.id, lock=True)
                if current is not None and current.status == "COMPLETING":
                    await repository.update_upload_session(session_id=session.id, status="UPLOADING")
            raise
        except DocumentUploadRejected:
            await self._fail_upload_session(session)
            await self._remove_object(session.object_key)
            raise
        except Exception as error:
            raise DocumentUnavailable("Document multipart completion could not be verified") from error

        if actual_size != session.file_size or not hmac.compare_digest(actual_hash, session.file_hash):
            await self._fail_upload_session(session)
            await self._remove_object(session.object_key)
            raise DocumentUploadRejected("Uploaded content does not match its declared size and hash")

        duplicate_record: DocumentRecord | None = None
        record: DocumentRecord | None = None
        try:
            async with self.transactions() as repository:
                authority = await self._authority(repository, token)
                self._require_write(authority, kb_id, csrf_token)
                await self._require_uploadable_knowledge_base(repository, kb_id)
                current_session = await repository.upload_session(kb_id=kb_id, session_id=session.id, lock=True)
                self._require_upload_session_owner(current_session, authority.session.user.id)
                if current_session is None:
                    raise DocumentNotFound()
                if current_session.status == "COMPLETED":
                    if current_session.result_document_version_id is None:
                        raise DocumentUnavailable("Completed upload has no document version result")
                    record = await repository.document_by_version_id(
                        kb_id=kb_id,
                        version_id=current_session.result_document_version_id,
                    )
                    if record is None:
                        raise DocumentNotFound()
                    return record, current_session.result_duplicate
                if current_session.status != "COMPLETING":
                    raise DocumentConflict()

                if session.expected_current_version is None:
                    duplicate_record = await repository.document_by_hash(kb_id=kb_id, file_hash=session.file_hash)
                    if duplicate_record is None:
                        now = datetime.now(UTC)
                        document = Document(
                            id=session.document_id,
                            kb_id=kb_id,
                            title=session.title,
                            source_type=DocumentSourceType.UPLOAD,
                            current_version=1,
                            status=DocumentStatus.ACTIVE,
                            acl_policy_id=None,
                            created_by=authority.session.user.id,
                            created_at=session.created_at,
                            updated_at=now,
                        )
                        version, job = self._new_version_and_job(session, now)
                        record = await repository.create_upload(
                            document=document,
                            version=version,
                            original_bucket=self.bucket,
                            original_object_key=session.object_key or "",
                            ingestion_job=job,
                        )
                else:
                    current = await repository.document_by_id(
                        kb_id=kb_id,
                        document_id=session.document_id,
                        lock=True,
                    )
                    if current is None:
                        raise DocumentNotFound()
                    if current.document.current_version != session.expected_current_version:
                        raise DocumentConflict()
                    if current.version.file_hash == session.file_hash:
                        duplicate_record = current
                    elif await repository.has_active_version_hash(kb_id=kb_id, file_hash=session.file_hash):
                        raise DocumentConflict()
                    else:
                        now = datetime.now(UTC)
                        document = current.document.model_copy(
                            update={
                                "title": session.title,
                                "current_version": session.document_version,
                                "updated_at": now,
                            }
                        )
                        version, job = self._new_version_and_job(session, now)
                        record = await repository.create_document_version(
                            document=document,
                            expected_current_version=session.expected_current_version,
                            version=version,
                            original_bucket=self.bucket,
                            original_object_key=session.object_key or "",
                            ingestion_job=job,
                        )

                if duplicate_record is not None:
                    record = duplicate_record
                if record is None:
                    raise DocumentUnavailable("Verified upload did not create a document version")
                await repository.audit(
                    security_event(
                        AuditContext(request_id, trace_id, ip_address),
                        AuditAction.LIFECYCLE_CHANGE,
                        AuditResult.SUCCEEDED,
                        actor_user_id=authority.session.user.id,
                        roles=tuple(item.role for item in authority.roles),
                        object_id=record.document.id,
                        before=AuditSnapshot(enabled=duplicate_record is not None),
                        after=AuditSnapshot(enabled=True),
                    )
                )
                await repository.update_upload_session(
                    session_id=session.id,
                    status="COMPLETED",
                    result_document_version_id=record.version.document_version_id,
                    result_duplicate=duplicate_record is not None,
                )
        except DocumentConflict:
            if await self._fail_upload_session(session):
                await self._remove_object(session.object_key)
            raise

        duplicate = duplicate_record is not None
        if duplicate:
            await self._remove_object(session.object_key)
        return record, duplicate

    async def list_documents(self, token: str, kb_id: UUID, *, page: int, page_size: int) -> DocumentPage:
        if page < 1 or not 1 <= page_size <= 100:
            raise DocumentUploadRejected("Document listing requires bounded pagination")
        async with self.transactions() as repository:
            authority = await self._authority(repository, token)
            self.enforcer.require(authority, "document.read")
            self.enforcer.require(authority, "kb.read", kb_id=kb_id)
            return await repository.document_page(kb_id=kb_id, page=page, page_size=page_size)

    async def get_ingestion_job(self, token: str, kb_id: UUID, job_id: UUID) -> IngestionJob:
        """Recheck current Admin and KB read permissions before exposing task state."""
        async with self.transactions() as repository:
            authority = await self._authority(repository, token)
            self.enforcer.require(authority, "document.read")
            self.enforcer.require(authority, "kb.read", kb_id=kb_id)
            job = await repository.ingestion_job(kb_id=kb_id, job_id=job_id)
            if job is None:
                raise DocumentNotFound()
            return job

    async def upload_document(
        self,
        token: str,
        kb_id: UUID,
        *,
        title: str,
        mime_type: str,
        content_length: int | None,
        body: DocumentBody,
        request_id: UUID,
        trace_id: str,
        csrf_token: str,
        ip_address: IPv4Address | IPv6Address | None,
    ) -> tuple[DocumentRecord, bool]:
        """Store a verified original and enqueue only the PARSING intent.

        The request body is first written to a private temporary file so the hash and
        exact byte count are known before RustFS or PostgreSQL records are committed.
        MinIO's ``put_object`` uses S3 multipart upload for the configured part size.
        """
        # Browser clients percent-encode the name to keep Unicode out of raw headers.
        try:
            normalized_title = unquote(title, errors="strict")
        except UnicodeError as error:
            raise DocumentUploadRejected("File name encoding is invalid") from error
        normalized_mime_type = self._validate_metadata(normalized_title, mime_type, content_length)
        async with self.transactions() as repository:
            authority = await self._authority(repository, token)
            self._require_write(authority, kb_id, csrf_token)
            await self._require_uploadable_knowledge_base(repository, kb_id)

        temporary_path, file_hash, file_size = await self._stage_body(body, content_length)
        object_key: str | None = None
        try:
            async with self.transactions() as repository:
                authority = await self._authority(repository, token)
                self._require_write(authority, kb_id, csrf_token)
                await self._require_uploadable_knowledge_base(repository, kb_id)
                duplicate = await repository.document_by_hash(kb_id=kb_id, file_hash=file_hash)
                if duplicate is not None:
                    return duplicate, True

            document_id = uuid4()
            version_id = uuid4()
            now = datetime.now(UTC)
            object_key = f"documents/{kb_id}/{document_id}/1/{uuid4().hex}"
            try:
                await self._store_object(temporary_path, object_key, normalized_mime_type, file_size)
            except Exception:
                await self._remove_object(object_key)
                raise

            document = Document(
                id=document_id,
                kb_id=kb_id,
                title=normalized_title,
                source_type=DocumentSourceType.UPLOAD,
                current_version=1,
                status=DocumentStatus.ACTIVE,
                acl_policy_id=None,
                created_by=authority.session.user.id,
                created_at=now,
                updated_at=now,
            )
            version = DocumentVersion(
                document_version_id=version_id,
                document_id=document_id,
                kb_id=kb_id,
                document_version=1,
                status=DocumentVersionStatus.UPLOADED,
                mime_type=normalized_mime_type,
                file_size=file_size,
                file_hash=file_hash,
                pipeline_version=self.pipeline_version,
                created_at=now,
                updated_at=now,
            )
            job = IngestionJob(
                document_version_id=version_id,
                document_id=document_id,
                kb_id=kb_id,
                document_version=1,
                id=uuid4(),
                job_type=IngestionJobType.INGEST,
                pipeline_version=self.pipeline_version,
                terminal_stage=IngestionStage.PARSING,
                status=IngestionJobStatus.QUEUED,
                stage=IngestionStage.PARSING,
                idempotency_key=ingestion_job_key(
                    DocumentVersionRef.model_validate(version.model_dump(include=set(DocumentVersionRef.model_fields))),
                    self.pipeline_version,
                    IngestionJobType.INGEST,
                    IngestionStage.PARSING,
                ),
                requester_subject_id=authority.session.user.id,
                trace_id=trace_id,
                retry_count=0,
                max_retries=self.max_retries,
                progress=IngestionProgress(completed_units=0, total_units=None),
                failure=None,
                created_at=now,
                updated_at=now,
                started_at=None,
                finished_at=None,
            )
            record: DocumentRecord | None = None
            try:
                async with self.transactions() as repository:
                    authority = await self._authority(repository, token)
                    self._require_write(authority, kb_id, csrf_token)
                    await self._require_uploadable_knowledge_base(repository, kb_id)
                    duplicate = await repository.document_by_hash(kb_id=kb_id, file_hash=file_hash)
                    if duplicate is None:
                        record = await repository.create_upload(
                            document=document,
                            version=version,
                            original_bucket=self.bucket,
                            original_object_key=object_key,
                            ingestion_job=job,
                        )
                        await repository.audit(
                            security_event(
                                AuditContext(request_id, trace_id, ip_address),
                                AuditAction.LIFECYCLE_CHANGE,
                                AuditResult.SUCCEEDED,
                                actor_user_id=authority.session.user.id,
                                roles=tuple(item.role for item in authority.roles),
                                object_id=document_id,
                                before=AuditSnapshot(enabled=False),
                                after=AuditSnapshot(enabled=True),
                            )
                        )
                # Keep storage IO outside the transaction and its lifecycle lock.
                if duplicate is not None:
                    await self._remove_object(object_key)
                    return duplicate, True
                if record is None:
                    raise DocumentUnavailable("Upload transaction returned no record")
                return record, False
            except DocumentUnavailable:
                # A lost commit acknowledgement is not proof of rollback. Preserve
                # the object until durable metadata can be checked by reconciliation.
                raise
            except Exception:
                await self._remove_object(object_key)
                raise
        finally:
            temporary_path.unlink(missing_ok=True)

    async def upload_document_version(
        self,
        token: str,
        kb_id: UUID,
        document_id: UUID,
        *,
        expected_current_version: int,
        title: str,
        mime_type: str,
        content_length: int | None,
        body: DocumentBody,
        request_id: UUID,
        trace_id: str,
        csrf_token: str,
        ip_address: IPv4Address | IPv6Address | None,
    ) -> tuple[DocumentRecord, bool]:
        """Append uploaded bytes as a new immutable version of an existing document."""
        if expected_current_version < 1:
            raise DocumentUploadRejected("Expected document version must be positive")
        try:
            normalized_title = unquote(title, errors="strict")
        except UnicodeError as error:
            raise DocumentUploadRejected("File name encoding is invalid") from error
        normalized_mime_type = self._validate_metadata(normalized_title, mime_type, content_length)
        async with self.transactions() as repository:
            authority = await self._authority(repository, token)
            self._require_write(authority, kb_id, csrf_token)
            await self._require_uploadable_knowledge_base(repository, kb_id)
            current = await repository.document_by_id(kb_id=kb_id, document_id=document_id)
            if current is None:
                raise DocumentNotFound()
            if current.document.current_version != expected_current_version:
                raise DocumentConflict()

        temporary_path, file_hash, file_size = await self._stage_body(body, content_length)
        next_version = expected_current_version + 1
        object_key = f"documents/{kb_id}/{document_id}/{next_version}/{uuid4().hex}"
        try:
            await self._store_object(temporary_path, object_key, normalized_mime_type, file_size)
            duplicate_record: DocumentRecord | None = None
            record: DocumentRecord | None = None
            try:
                async with self.transactions() as repository:
                    authority = await self._authority(repository, token)
                    self._require_write(authority, kb_id, csrf_token)
                    await self._require_uploadable_knowledge_base(repository, kb_id)
                    current = await repository.document_by_id(kb_id=kb_id, document_id=document_id, lock=True)
                    if current is None:
                        raise DocumentNotFound()
                    if current.document.current_version != expected_current_version:
                        raise DocumentConflict()
                    if await repository.has_active_version_hash(kb_id=kb_id, file_hash=file_hash):
                        if current.version.file_hash == file_hash:
                            duplicate_record = current
                        else:
                            raise DocumentConflict()
                    else:
                        now = datetime.now(UTC)
                        document = current.document.model_copy(
                            update={"title": normalized_title, "current_version": next_version, "updated_at": now}
                        )
                        version = DocumentVersion(
                            document_version_id=uuid4(),
                            document_id=document_id,
                            kb_id=kb_id,
                            document_version=next_version,
                            status=DocumentVersionStatus.UPLOADED,
                            mime_type=normalized_mime_type,
                            file_size=file_size,
                            file_hash=file_hash,
                            pipeline_version=self.pipeline_version,
                            created_at=now,
                            updated_at=now,
                        )
                        job = IngestionJob(
                            document_version_id=version.document_version_id,
                            document_id=document_id,
                            kb_id=kb_id,
                            document_version=next_version,
                            id=uuid4(),
                            job_type=IngestionJobType.INGEST,
                            pipeline_version=self.pipeline_version,
                            terminal_stage=IngestionStage.PARSING,
                            status=IngestionJobStatus.QUEUED,
                            stage=IngestionStage.PARSING,
                            idempotency_key=ingestion_job_key(
                                DocumentVersionRef.model_validate(
                                    version.model_dump(include=set(DocumentVersionRef.model_fields))
                                ),
                                self.pipeline_version,
                                IngestionJobType.INGEST,
                                IngestionStage.PARSING,
                            ),
                            requester_subject_id=authority.session.user.id,
                            trace_id=trace_id,
                            retry_count=0,
                            max_retries=self.max_retries,
                            progress=IngestionProgress(completed_units=0, total_units=None),
                            failure=None,
                            created_at=now,
                            updated_at=now,
                            started_at=None,
                            finished_at=None,
                        )
                        record = await repository.create_document_version(
                            document=document,
                            expected_current_version=expected_current_version,
                            version=version,
                            original_bucket=self.bucket,
                            original_object_key=object_key,
                            ingestion_job=job,
                        )
                        await repository.audit(
                            security_event(
                                AuditContext(request_id, trace_id, ip_address),
                                AuditAction.LIFECYCLE_CHANGE,
                                AuditResult.SUCCEEDED,
                                actor_user_id=authority.session.user.id,
                                roles=tuple(item.role for item in authority.roles),
                                object_id=document_id,
                                before=AuditSnapshot(enabled=True),
                                after=AuditSnapshot(enabled=True),
                            )
                        )
                if duplicate_record is not None:
                    await self._remove_object(object_key)
                    return duplicate_record, True
                if record is None:
                    raise DocumentUnavailable("Version upload transaction returned no record")
                return record, False
            except DocumentUnavailable:
                raise
            except Exception:
                await self._remove_object(object_key)
                raise
        finally:
            temporary_path.unlink(missing_ok=True)

    @staticmethod
    def _normalize_title(title: str) -> str:
        try:
            return unquote(title, errors="strict")
        except UnicodeError as error:
            raise DocumentUploadRejected("File name encoding is invalid") from error

    @staticmethod
    def _require_matching_upload_intent(
        session: DocumentUploadSessionRecord,
        *,
        kb_id: UUID,
        title: str,
        mime_type: str,
        file_size: int,
        file_hash: str,
        document_id: UUID | None,
        expected_current_version: int | None,
    ) -> None:
        if (
            session.kb_id != kb_id
            or session.title != title
            or session.mime_type != mime_type
            or session.file_size != file_size
            or session.file_hash != file_hash
            or session.expected_current_version != expected_current_version
            or (document_id is not None and session.document_id != document_id)
        ):
            raise DocumentConflict()

    @staticmethod
    def _require_upload_session_owner(
        session: DocumentUploadSessionRecord | None,
        requester_user_id: UUID,
    ) -> None:
        if session is None or session.requester_user_id != requester_user_id:
            raise DocumentNotFound()

    @staticmethod
    def _validate_part_manifest(
        session: DocumentUploadSessionRecord,
        parts: tuple[tuple[int, str], ...],
    ) -> tuple[tuple[int, str], ...]:
        expected_numbers = tuple(range(1, session.part_count + 1))
        if tuple(number for number, _etag in parts) != expected_numbers:
            raise MultipartPartsIncomplete("All upload parts are required before completion")
        normalized: list[tuple[int, str]] = []
        for number, etag in parts:
            clean_etag = etag.strip().strip('"')
            if not clean_etag or any(ord(char) < 33 or ord(char) > 126 for char in clean_etag):
                raise DocumentUploadRejected("Upload part ETag is invalid")
            normalized.append((number, clean_etag))
        return tuple(normalized)

    async def _find_duplicate_upload(
        self,
        repository: DocumentRepository,
        *,
        kb_id: UUID,
        file_hash: str,
        document_id: UUID | None,
        expected_current_version: int | None,
    ) -> DocumentRecord | None:
        if document_id is None:
            return await repository.document_by_hash(kb_id=kb_id, file_hash=file_hash)
        current = await repository.document_by_id(kb_id=kb_id, document_id=document_id)
        if current is None:
            raise DocumentNotFound()
        if current.document.current_version != expected_current_version:
            raise DocumentConflict()
        if current.version.file_hash == file_hash:
            return current
        if await repository.has_active_version_hash(kb_id=kb_id, file_hash=file_hash):
            raise DocumentConflict()
        return None

    async def _validate_upload_target(
        self,
        repository: DocumentRepository,
        *,
        kb_id: UUID,
        file_hash: str,
        document_id: UUID | None,
        expected_current_version: int | None,
    ) -> None:
        if document_id is None:
            if await repository.document_by_hash(kb_id=kb_id, file_hash=file_hash) is not None:
                raise DocumentConflict()
            return
        current = await repository.document_by_id(kb_id=kb_id, document_id=document_id, lock=True)
        if current is None:
            raise DocumentNotFound()
        if current.document.current_version != expected_current_version:
            raise DocumentConflict()
        if current.version.file_hash != file_hash and await repository.has_active_version_hash(
            kb_id=kb_id, file_hash=file_hash
        ):
            raise DocumentConflict()

    async def _upload_plan(self, session: DocumentUploadSessionRecord) -> DocumentUploadPlan:
        now = datetime.now(UTC)
        remaining_seconds = int((session.expires_at - now).total_seconds())
        if remaining_seconds < 1 or session.object_key is None or session.storage_upload_id is None:
            raise DocumentConflict()
        object_key = session.object_key
        storage_upload_id = session.storage_upload_id
        expires_seconds = min(3600, remaining_seconds)

        def sign_parts() -> tuple[PresignedUploadPart, ...]:
            with self.storage() as client:
                uploaded_parts = {
                    part_number: (etag, size)
                    for part_number, etag, size in client.list_uploaded_parts(
                        self.bucket,
                        object_key,
                        storage_upload_id,
                    )
                }
                return tuple(
                    PresignedUploadPart(
                        part_number,
                        client.presign_upload_part(
                            self.bucket,
                            object_key,
                            storage_upload_id,
                            part_number,
                            expires_seconds=expires_seconds,
                        ),
                        now + timedelta(seconds=expires_seconds),
                        (
                            uploaded_parts[part_number][0]
                            if part_number in uploaded_parts
                            and uploaded_parts[part_number][1]
                            == min(
                                session.part_size_bytes,
                                session.file_size - (part_number - 1) * session.part_size_bytes,
                            )
                            else None
                        ),
                    )
                    for part_number in range(1, session.part_count + 1)
                )

        try:
            parts = await asyncio.to_thread(sign_parts)
        except Exception as error:
            raise DocumentUnavailable("Document multipart storage is unavailable") from error
        return DocumentUploadPlan(session.id, session.part_size_bytes, session.expires_at, parts)

    async def _presigned_part(self, session: DocumentUploadSessionRecord, part_number: int) -> PresignedUploadPart:
        plan = await self._upload_plan(session)
        try:
            return plan.parts[part_number - 1]
        except IndexError as error:
            raise DocumentUploadRejected("Upload part number is invalid") from error

    def _create_multipart_upload(self, object_key: str, mime_type: str) -> str:
        with self.storage() as client:
            return client.create_multipart_upload(self.bucket, object_key, mime_type)

    async def _abort_multipart(self, object_key: str | None, upload_id: str | None) -> None:
        if object_key is None or upload_id is None:
            return
        try:
            await asyncio.to_thread(self._abort_multipart_sync, object_key, upload_id)
        except Exception:
            return

    def _abort_multipart_sync(self, object_key: str, upload_id: str) -> None:
        with self.storage() as client:
            client.abort_multipart_upload(self.bucket, object_key, upload_id)

    def _complete_and_hash_object(
        self,
        session: DocumentUploadSessionRecord,
        parts: tuple[tuple[int, str], ...],
    ) -> tuple[str, int]:
        if session.object_key is None or session.storage_upload_id is None:
            raise DocumentConflict()
        with self.storage() as client:
            stored = client.stat_object_if_exists(self.bucket, session.object_key)
            if stored is None:
                uploaded = client.list_uploaded_parts(self.bucket, session.object_key, session.storage_upload_id)
                expected_sizes = tuple(
                    min(session.part_size_bytes, session.file_size - (number - 1) * session.part_size_bytes)
                    for number in range(1, session.part_count + 1)
                )
                expected_uploaded = tuple(
                    (number, etag, size) for (number, etag), size in zip(parts, expected_sizes, strict=True)
                )
                normalized_uploaded = tuple(
                    (part_number, etag.strip().strip('"'), size) for part_number, etag, size in uploaded
                )
                if normalized_uploaded != expected_uploaded:
                    raise MultipartPartsIncomplete("Uploaded parts do not match the completion manifest")
                try:
                    client.complete_multipart_upload(
                        self.bucket,
                        session.object_key,
                        session.storage_upload_id,
                        list(parts),
                    )
                except Exception as error:
                    # A lost response is resolved by checking the durable object before retrying completion.
                    stored = client.stat_object_if_exists(self.bucket, session.object_key)
                    if stored is None:
                        raise DocumentUnavailable("Multipart completion outcome is unknown") from error
                if stored is None:
                    stored = client.stat_object_if_exists(self.bucket, session.object_key)
            if stored is None:
                raise DocumentUnavailable("Completed multipart object is missing")
            stored_size = getattr(stored, "size", None)
            if stored_size != session.file_size:
                raise DocumentUploadRejected("Uploaded object size does not match its declared size")
            digest = hashlib.sha256()
            size = 0
            for chunk in client.read_object_chunks(self.bucket, session.object_key, chunk_size=1_048_576):
                size += len(chunk)
                if size > self.max_upload_bytes:
                    raise DocumentUploadTooLarge("File size is outside the allowed range")
                digest.update(chunk)
            return digest.hexdigest(), size

    async def _fail_upload_session(self, session: DocumentUploadSessionRecord) -> bool:
        async with self.transactions() as repository:
            current = await repository.upload_session(kb_id=session.kb_id, session_id=session.id, lock=True)
            if current is None or current.status != "COMPLETING":
                return False
            await repository.update_upload_session(session_id=session.id, status="FAILED")
            return True

    def _new_version_and_job(
        self,
        session: DocumentUploadSessionRecord,
        now: datetime,
    ) -> tuple[DocumentVersion, IngestionJob]:
        version = DocumentVersion(
            document_version_id=session.document_version_id,
            document_id=session.document_id,
            kb_id=session.kb_id,
            document_version=session.document_version,
            status=DocumentVersionStatus.UPLOADED,
            mime_type=session.mime_type,
            file_size=session.file_size,
            file_hash=session.file_hash,
            pipeline_version=self.pipeline_version,
            created_at=now,
            updated_at=now,
        )
        reference = DocumentVersionRef.model_validate(version.model_dump(include=set(DocumentVersionRef.model_fields)))
        job = IngestionJob(
            document_version_id=version.document_version_id,
            document_id=version.document_id,
            kb_id=version.kb_id,
            document_version=version.document_version,
            id=uuid4(),
            job_type=IngestionJobType.INGEST,
            pipeline_version=self.pipeline_version,
            terminal_stage=IngestionStage.PARSING,
            status=IngestionJobStatus.QUEUED,
            stage=IngestionStage.PARSING,
            idempotency_key=ingestion_job_key(
                reference,
                self.pipeline_version,
                IngestionJobType.INGEST,
                IngestionStage.PARSING,
            ),
            requester_subject_id=session.requester_user_id,
            trace_id=session.trace_id,
            retry_count=0,
            max_retries=self.max_retries,
            progress=IngestionProgress(completed_units=0, total_units=None),
            failure=None,
            created_at=now,
            updated_at=now,
            started_at=None,
            finished_at=None,
        )
        return version, job

    async def _authority(self, repository: DocumentRepository, token: str) -> Authority:
        return await self.enforcer.load(repository, "admin", token, await repository.policy_version(write=False))

    def _require_write(self, authority: Authority, kb_id: UUID, csrf_token: str) -> None:
        self.enforcer.require(authority, "document.manage")
        self.enforcer.require(authority, "kb.manage", kb_id=kb_id)
        if not hmac.compare_digest(authority.session.csrf_token, csrf_token):
            raise AuthorizationDenied()

    @staticmethod
    async def _require_uploadable_knowledge_base(repository: DocumentRepository, kb_id: UUID) -> None:
        """Serialize upload commit against KB deletion and reject terminal lifecycle states."""
        status = await repository.knowledge_base_status(kb_id, lock=True)
        if status in {None, KnowledgeBaseStatus.DELETING, KnowledgeBaseStatus.DELETED}:
            raise DocumentConflict()

    def _validate_metadata(self, title: str, mime_type: str, content_length: int | None) -> DocumentMimeType:
        if not title.strip() or len(title) > 512 or "/" in title or "\\" in title:
            raise DocumentUploadRejected("File name is invalid")
        if any(ord(char) < 32 or ord(char) == 127 for char in title):
            raise DocumentUploadRejected("File name contains control characters")
        suffix = Path(title).suffix.lower()
        expected = self._MIME_BY_SUFFIX.get(suffix)
        if expected is None or mime_type not in {expected, "application/octet-stream"}:
            raise DocumentUploadRejected("File type is not allowed")
        if content_length is not None and content_length <= 0:
            raise DocumentUploadRejected("File size is outside the allowed range")
        if content_length is not None and content_length > self.max_upload_bytes:
            raise DocumentUploadTooLarge("File size is outside the allowed range")
        return cast(DocumentMimeType, expected)

    async def _stage_body(self, body: AsyncIterator[bytes], content_length: int | None) -> tuple[Path, str, int]:
        digest = hashlib.sha256()
        size = 0
        temporary = tempfile.NamedTemporaryFile(prefix="enterprise-rag-upload-", delete=False)
        path = Path(temporary.name)
        try:
            async for chunk in body:
                if not chunk:
                    continue
                size += len(chunk)
                if size > self.max_upload_bytes:
                    raise DocumentUploadTooLarge("File size is outside the allowed range")
                digest.update(chunk)
                await asyncio.to_thread(temporary.write, chunk)
            await asyncio.to_thread(temporary.flush)
            if size == 0 or (content_length is not None and size != content_length):
                raise DocumentUploadRejected("File content length is invalid")
            return path, digest.hexdigest(), size
        except BaseException:
            # Cancellation must remove the private staging file too.
            path.unlink(missing_ok=True)
            raise
        finally:
            temporary.close()

    async def _store_object(self, path: Path, object_key: str, mime_type: str, size: int) -> None:
        def store() -> None:
            with self.storage() as client, path.open("rb") as source:
                client.put_object(
                    self.bucket,
                    object_key,
                    source,
                    size,
                    content_type=mime_type,
                    part_size=self.part_size_bytes,
                )
                stored = client.stat_object(self.bucket, object_key)
                if getattr(stored, "size", None) != size:
                    client.remove_object(self.bucket, object_key)
                    raise RuntimeError("Stored object size does not match upload")

        try:
            await asyncio.to_thread(store)
        except DocumentUploadRejected:
            raise
        except Exception as error:
            raise DocumentUnavailable("Document object storage is unavailable") from error

    async def _remove_object(self, object_key: str | None) -> None:
        if object_key is None:
            return
        try:
            await asyncio.to_thread(self._remove_object_sync, object_key)
        except Exception:
            # The database transaction has not claimed success. Cleanup is best effort;
            # the object key remains opaque and can be reconciled by the lifecycle worker.
            return

    def _remove_object_sync(self, object_key: str) -> None:
        with self.storage() as client:
            client.remove_object(self.bucket, object_key)
