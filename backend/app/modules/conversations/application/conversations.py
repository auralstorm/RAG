"""Use cases for current Chat sessions and owner-bound conversation metadata."""

import hmac
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from app.modules.conversations.domain.contracts import Conversation, StoredConversation
from app.modules.conversations.domain.repository import ConversationRepository, ConversationTransaction


@dataclass(frozen=True)
class ChatPrincipal:
    """Current Chat identity resolved from the server-side session."""

    user_id: UUID
    csrf_token: str = field(repr=False)


class ChatSessionResolver(Protocol):
    """Resolve the current Chat principal inside the same transaction as the use case."""

    async def current(self, token: str, repository: ConversationRepository) -> ChatPrincipal: ...


@dataclass(frozen=True)
class ConversationPage:
    items: tuple[Conversation, ...]
    total: int


class ConversationService:
    """Create, list, read and soft-delete conversations for the current Chat owner."""

    def __init__(
        self,
        transactions: ConversationTransaction,
        sessions: ChatSessionResolver,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.transactions = transactions
        self.sessions = sessions
        self.clock = clock or (lambda: datetime.now(UTC))

    async def create(self, token: str, csrf_token: str, title: str) -> Conversation:
        """Create a new Chat conversation after checking the current session and CSRF token."""
        async with self.transactions() as repository:
            principal = await self.sessions.current(token, repository)
            self._require_csrf(principal, csrf_token)
            now = self.clock()
            record = StoredConversation(
                conversation=Conversation(id=uuid4(), title=title, created_at=now, updated_at=now),
                owner_subject_id=principal.user_id,
            )
            return (await repository.create_conversation(record)).conversation

    async def list(self, token: str, *, page: int, page_size: int) -> ConversationPage:
        """Return only the caller's active conversations using bounded stable pagination."""
        if page < 1 or not 1 <= page_size <= 100:
            raise ValueError("Conversation listing requires bounded pagination")
        async with self.transactions() as repository:
            principal = await self.sessions.current(token, repository)
            total, records = await repository.list_conversations(
                principal.user_id,
                offset=(page - 1) * page_size,
                limit=page_size,
            )
            return ConversationPage(tuple(record.conversation for record in records), total)

    async def get(self, token: str, conversation_id: UUID) -> Conversation:
        """Read one active conversation while concealing missing, deleted and foreign records."""
        async with self.transactions() as repository:
            principal = await self.sessions.current(token, repository)
            record = await repository.conversation(conversation_id, principal.user_id)
            if record is None:
                raise LookupError("Conversation is unavailable")
            return record.conversation

    async def delete(self, token: str, csrf_token: str, conversation_id: UUID) -> None:
        """Soft-delete only an owned active conversation after validating CSRF."""
        async with self.transactions() as repository:
            principal = await self.sessions.current(token, repository)
            self._require_csrf(principal, csrf_token)
            if not await repository.delete_conversation(conversation_id, principal.user_id, now=self.clock()):
                raise LookupError("Conversation is unavailable")

    @staticmethod
    def _require_csrf(principal: ChatPrincipal, supplied: str) -> None:
        if not supplied or not hmac.compare_digest(principal.csrf_token, supplied):
            raise PermissionError("Chat mutation requires a valid CSRF token")
