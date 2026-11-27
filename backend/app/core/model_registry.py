"""Compose the Model registry with current Admin authorization and PostgreSQL."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from psycopg import Error

from app.adapters.postgres import postgres_transaction
from app.core.config import Settings
from app.modules.iam.application.rbac import RbacService
from app.modules.model_gateway.application.models import ModelRegistryService
from app.modules.model_gateway.domain.model_registry import ModelRegistryRepository, ModelRegistryUnavailable
from app.modules.model_gateway.infrastructure.postgres_models import PostgresModelRegistryRepository


def create_model_registry(settings: Settings, rbac: RbacService | None) -> ModelRegistryService | None:
    """Disable model registry routes until current Admin authorization is available."""
    if rbac is None:
        return None

    @asynccontextmanager
    async def transaction() -> AsyncGenerator[ModelRegistryRepository]:
        try:
            async with postgres_transaction(settings) as connection:
                await connection.execute("SET LOCAL lock_timeout='5s'")
                await connection.execute("SET LOCAL statement_timeout='5s'")
                yield PostgresModelRegistryRepository(connection)
        except Error as error:
            raise ModelRegistryUnavailable() from error

    return ModelRegistryService(transaction, rbac.enforcer)
