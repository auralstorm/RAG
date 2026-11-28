"""Authorized document upload and listing use cases."""

import asyncio
import hashlib
import hmac
import tempfile
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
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


type ObjectStoreFactory = Callable[[], AbstractContextManager[ObjectStore]]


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
        if content_length is not None and not 0 < content_length <= self.max_upload_bytes:
            raise DocumentUploadRejected("File size is outside the allowed range")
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
                    raise DocumentUploadRejected("File size is outside the allowed range")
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
