"""Persistence ports for Knowledge Base management."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.modules.iam.domain.rbac import RbacRepository
from app.modules.knowledge_base.domain.contracts import KnowledgeBase, KnowledgeBaseStatus


class KnowledgeBaseConflict(ValueError):
    """A stale KB edit or incompatible model/lifecycle prevents the mutation."""


class KnowledgeBaseNotFound(LookupError):
    """The KB is unavailable to the current caller."""


class KnowledgeBaseUnavailable(RuntimeError):
    """Knowledge Base persistence could not complete safely."""


@dataclass(frozen=True)
class EmbeddingModel:
    id: UUID
    name: str
    config_version: str
    dimensions: int


@dataclass(frozen=True)
class KnowledgeBaseRecord:
    knowledge_base: KnowledgeBase
    embedding_model_name: str


@dataclass(frozen=True)
class KnowledgeBasePage:
    items: tuple[KnowledgeBaseRecord, ...]
    total: int


class KnowledgeBaseRepository(RbacRepository, Protocol):
    async def knowledge_bases(
        self,
        *,
        visible_ids: tuple[UUID, ...] | None,
        page: int,
        page_size: int,
        name: str | None,
        status: KnowledgeBaseStatus | None,
    ) -> KnowledgeBasePage: ...

    async def knowledge_base(self, kb_id: UUID, *, lock: bool = False) -> KnowledgeBaseRecord | None: ...

    async def embedding_models(self) -> tuple[EmbeddingModel, ...]: ...

    async def embedding_model(self, model_id: UUID, *, lock: bool = False) -> EmbeddingModel | None: ...

    async def create_knowledge_base(self, record: KnowledgeBaseRecord) -> None: ...

    async def update_knowledge_base(self, record: KnowledgeBaseRecord) -> None: ...


type KnowledgeBaseTransaction = Callable[[], AbstractAsyncContextManager[KnowledgeBaseRepository]]
