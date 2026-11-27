"""Persistence ports for owner-bound conversations."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.modules.conversations.domain.contracts import StoredConversation
from app.modules.iam.domain.rbac import RbacRepository


class ConversationPersistenceUnavailable(RuntimeError):
    """The conversation transaction could not complete safely."""


class ConversationRepository(RbacRepository, Protocol):
    """Own the conversation projection and its owner/deletion predicates."""

    async def create_conversation(self, record: StoredConversation) -> StoredConversation: ...

    async def list_conversations(
        self, owner_id: UUID, *, offset: int, limit: int
    ) -> tuple[int, tuple[StoredConversation, ...]]: ...

    async def conversation(self, conversation_id: UUID, owner_id: UUID) -> StoredConversation | None: ...

    async def delete_conversation(self, conversation_id: UUID, owner_id: UUID, *, now: datetime) -> bool: ...


type ConversationTransaction = Callable[[], AbstractAsyncContextManager[ConversationRepository]]
