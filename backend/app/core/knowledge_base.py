"""Compose Knowledge Base use cases with current policy and PostgreSQL."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from psycopg import Error

from app.adapters.postgres import postgres_transaction
from app.core.config import Settings
from app.modules.iam.application.rbac import RbacService
from app.modules.knowledge_base.application.management import KnowledgeBaseService
from app.modules.knowledge_base.domain.repository import KnowledgeBaseRepository, KnowledgeBaseUnavailable
from app.modules.knowledge_base.infrastructure.postgres import PostgresKnowledgeBaseRepository


def create_knowledge_base_service(
    settings: Settings,
    rbac: RbacService | None,
) -> KnowledgeBaseService | None:
    """Leave KB routes unavailable until trusted Admin authorization is configured."""
    if rbac is None:
        return None

    @asynccontextmanager
    async def transaction() -> AsyncGenerator[KnowledgeBaseRepository]:
        try:
            async with postgres_transaction(settings) as connection:
                await connection.execute("SET LOCAL lock_timeout='5s'")
                await connection.execute("SET LOCAL statement_timeout='5s'")
                yield PostgresKnowledgeBaseRepository(connection)
        except Error as error:
            raise KnowledgeBaseUnavailable() from error

    return KnowledgeBaseService(transaction, rbac.enforcer)
