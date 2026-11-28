"""Public conversation metadata DTOs; owner and deletion facts remain server-only."""

from uuid import UUID

from pydantic import Field

from app.api.schemas.common import HttpContract
from app.modules.conversations.domain.contracts import Conversation


class CreateConversation(HttpContract):
    title: str = Field(min_length=1, max_length=256, pattern=r"\S")


class ConversationPageResponse(HttpContract):
    items: list[Conversation]
    total: int = Field(ge=0, strict=True)
    page: int = Field(ge=1, strict=True)
    page_size: int = Field(ge=1, le=100, strict=True)


class ConversationResponse(HttpContract):
    conversation: Conversation


class ConversationPath(HttpContract):
    conversation_id: UUID
