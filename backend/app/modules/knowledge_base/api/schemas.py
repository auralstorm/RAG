"""Admin DTOs for Knowledge Base metadata and eligible Embedding models."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from app.api.schemas.common import HttpContract
from app.modules.knowledge_base.domain.contracts import KnowledgeBase, KnowledgeBaseStatus
from app.modules.policy.domain.contracts import PolicyVersion


class KnowledgeBaseAdminView(KnowledgeBase):
    embedding_model_name: str = Field(min_length=1, max_length=128)


class KnowledgeBasePageResponse(HttpContract):
    items: list[KnowledgeBaseAdminView]
    total: int = Field(ge=0, strict=True)
    page: int = Field(ge=1, strict=True)
    page_size: int = Field(ge=1, le=100, strict=True)


class EmbeddingModelOption(HttpContract):
    id: UUID
    display_name: str = Field(min_length=1, max_length=128)
    dimensions: int = Field(ge=1, strict=True)


class EmbeddingModelOptionsResponse(HttpContract):
    items: list[EmbeddingModelOption]


class CreateKnowledgeBase(HttpContract):
    expected_policy_version: PolicyVersion
    confirm: Literal[True]
    name: str = Field(min_length=1, max_length=200, pattern=r"\S")
    description: str = Field(default="", max_length=4000)
    embedding_model_id: UUID


class UpdateKnowledgeBase(HttpContract):
    expected_policy_version: PolicyVersion
    expected_updated_at: datetime
    confirm: Literal[True]
    name: str | None = Field(default=None, min_length=1, max_length=200, pattern=r"\S")
    description: str | None = Field(default=None, max_length=4000)
    status: Literal["ACTIVE", "DISABLED"] | None = None
    embedding_model_id: UUID | None = None

    @model_validator(mode="after")
    def require_a_change(self) -> Self:
        changed = self.model_fields_set - {"expected_policy_version", "expected_updated_at", "confirm"}
        if not changed or any(getattr(self, field) is None for field in changed):
            raise ValueError("Knowledge Base update must contain non-null changes")
        return self


class DeleteKnowledgeBase(HttpContract):
    expected_policy_version: PolicyVersion
    expected_updated_at: datetime
    confirm: Literal[True]


class KnowledgeBaseQuery(HttpContract):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: KnowledgeBaseStatus | None = None
