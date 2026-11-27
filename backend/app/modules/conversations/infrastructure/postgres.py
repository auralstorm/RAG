"""PostgreSQL implementation of owner-scoped conversation persistence."""

from datetime import datetime
from uuid import UUID

from app.adapters.rbac import PostgresRbacRepository
from app.modules.conversations.domain.contracts import Conversation, StoredConversation
from app.modules.conversations.domain.repository import ConversationPersistenceUnavailable


class PostgresConversationRepository(PostgresRbacRepository):
    """Persist conversation metadata with database-enforced owner and deletion filters."""

    async def create_conversation(self, record: StoredConversation) -> StoredConversation:
        cursor = await self.connection.execute(
            "INSERT INTO conversations(id,owner_subject_id,title,created_at,updated_at) "
            "VALUES(%s,%s,%s,%s,%s) "
            "RETURNING id,owner_subject_id,title,created_at,updated_at,deleted_at",
            (
                record.conversation.id,
                record.owner_subject_id,
                record.conversation.title,
                record.conversation.created_at,
                record.conversation.updated_at,
            ),
        )
        row = await cursor.fetchone()
        if row is None:
            raise ConversationPersistenceUnavailable()
        return self._stored(row)

    async def list_conversations(
        self, owner_id: UUID, *, offset: int, limit: int
    ) -> tuple[int, tuple[StoredConversation, ...]]:
        cursor = await self.connection.execute(
            "SELECT count(*) FROM conversations WHERE owner_subject_id=%s AND deleted_at IS NULL",
            (owner_id,),
        )
        count_row = await cursor.fetchone()
        if count_row is None:
            raise ConversationPersistenceUnavailable()
        cursor = await self.connection.execute(
            "SELECT id,owner_subject_id,title,created_at,updated_at,deleted_at FROM conversations "
            "WHERE owner_subject_id=%s AND deleted_at IS NULL "
            "ORDER BY updated_at DESC,id LIMIT %s OFFSET %s",
            (owner_id, limit, offset),
        )
        records = tuple(self._stored(row) for row in await cursor.fetchall())
        return int(count_row[0]), records

    async def conversation(self, conversation_id: UUID, owner_id: UUID) -> StoredConversation | None:
        cursor = await self.connection.execute(
            "SELECT id,owner_subject_id,title,created_at,updated_at,deleted_at FROM conversations "
            "WHERE id=%s AND owner_subject_id=%s AND deleted_at IS NULL",
            (conversation_id, owner_id),
        )
        row = await cursor.fetchone()
        return self._stored(row) if row is not None else None

    async def delete_conversation(self, conversation_id: UUID, owner_id: UUID, *, now: datetime) -> bool:
        cursor = await self.connection.execute(
            "UPDATE conversations SET deleted_at=%s,updated_at=%s "
            "WHERE id=%s AND owner_subject_id=%s AND deleted_at IS NULL RETURNING id",
            (now, now, conversation_id, owner_id),
        )
        return await cursor.fetchone() is not None

    @staticmethod
    def _stored(row: tuple[object, ...]) -> StoredConversation:
        conversation_id, owner_id, title, created_at, updated_at, deleted_at = row
        if not isinstance(created_at, datetime) or not isinstance(updated_at, datetime):
            raise ConversationPersistenceUnavailable()
        if deleted_at is not None and not isinstance(deleted_at, datetime):
            raise ConversationPersistenceUnavailable()
        return StoredConversation(
            conversation=Conversation(
                id=UUID(str(conversation_id)),
                title=str(title),
                created_at=created_at,
                updated_at=updated_at,
            ),
            owner_subject_id=UUID(str(owner_id)),
            deleted_at=deleted_at,
        )
