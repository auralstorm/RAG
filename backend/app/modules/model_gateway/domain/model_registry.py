"""Persistence ports for versioned ModelConfig records."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.core.contracts import UtcTimestamp
from app.modules.iam.domain.rbac import RbacRepository
from app.modules.model_gateway.domain.contracts import ModelCapability, RegistryStatus, StoredModelConfig
from app.modules.model_gateway.domain.registry import RegisteredProvider


class ModelConflict(ValueError):
    """A model key, default or viewed model configuration conflicts with current facts."""


class ModelNotFound(LookupError):
    """The requested model or its Provider does not exist in the active registry."""


class ModelRegistryUnavailable(RuntimeError):
    """Model registry persistence is unavailable."""


class RegisteredModel(StoredModelConfig):
    """Private management projection with timestamps; vendor routing key stays repr-hidden."""

    created_at: UtcTimestamp
    updated_at: UtcTimestamp


@dataclass(frozen=True)
class ModelPage:
    items: tuple[RegisteredModel, ...]
    total: int


class ModelRegistryRepository(RbacRepository, Protocol):
    async def models(
        self,
        *,
        provider_id: UUID | None,
        page: int,
        page_size: int,
        name: str | None,
        status: RegistryStatus | None,
        capability: ModelCapability | None,
    ) -> ModelPage: ...

    async def model(self, model_id: UUID, *, lock: bool = False) -> RegisteredModel | None: ...

    async def provider(self, provider_id: UUID, *, lock: bool = False) -> RegisteredProvider | None: ...

    async def has_active_default(self) -> bool: ...

    async def create_model(self, model: RegisteredModel) -> None: ...

    async def update_model(self, model: RegisteredModel) -> None: ...

    async def archive_model(self, model: RegisteredModel) -> None: ...


type ModelRegistryTransaction = Callable[[], AbstractAsyncContextManager[ModelRegistryRepository]]
