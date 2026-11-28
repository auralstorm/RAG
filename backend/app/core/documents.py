"""Compose document upload use cases with PostgreSQL, policy and RustFS."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from psycopg import Error

from app.adapters.object_storage import open_document_object_store
from app.adapters.postgres import postgres_transaction
from app.core.config import Settings
from app.modules.documents.application.management import DocumentService
from app.modules.documents.domain.repository import DocumentRepository, DocumentUnavailable
from app.modules.documents.infrastructure.postgres import PostgresDocumentRepository
from app.modules.iam.application.rbac import RbacService


def create_document_service(settings: Settings, rbac: RbacService | None) -> DocumentService | None:
    """Build the upload service; missing trusted policy keeps the routes unavailable."""
    if rbac is None:
        return None

    @asynccontextmanager
    async def transaction() -> AsyncGenerator[DocumentRepository]:
        try:
            async with postgres_transaction(settings) as connection:
                await connection.execute("SET LOCAL lock_timeout='5s'")
                await connection.execute("SET LOCAL statement_timeout='30s'")
                yield PostgresDocumentRepository(connection)
        except Error as error:
            raise DocumentUnavailable() from error

    def storage():
        return open_document_object_store(settings)

    return DocumentService(
        transaction,
        rbac.enforcer,
        storage,
        bucket=settings.object_storage_bucket,
        max_upload_bytes=settings.document_max_upload_bytes,
        part_size_bytes=settings.document_storage_part_size_bytes,
        pipeline_version=settings.document_pipeline_version,
        max_retries=settings.document_ingestion_max_retries,
    )
