"""Compose the Chat conversation use case with current IAM policy and PostgreSQL."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from psycopg import Error

from app.adapters.postgres import postgres_transaction
from app.core.config import Settings
from app.modules.conversations.application.conversations import ChatPrincipal, ConversationService
from app.modules.conversations.domain.repository import ConversationRepository
from app.modules.conversations.infrastructure.postgres import PostgresConversationRepository
from app.modules.iam.application.rbac import RbacService
from app.modules.iam.domain.sessions import AuthenticationUnavailable
from app.modules.policy.application.enforcement import PolicyEnforcer


class PolicyChatSessionResolver:
    """Convert the current, purpose-bound Chat authority into an owner/CSRF view."""

    def __init__(self, enforcer: PolicyEnforcer) -> None:
        self.enforcer = enforcer

    async def current(self, token: str, repository: ConversationRepository) -> ChatPrincipal:
        version = await repository.policy_version(write=False)
        authority = await self.enforcer.load(repository, "chat", token, version)
        return ChatPrincipal(user_id=authority.session.user.id, csrf_token=authority.session.csrf_token)


def create_conversation_service(settings: Settings, rbac: RbacService | None) -> ConversationService | None:
    """Keep Chat conversation APIs unavailable until the current IAM policy is configured."""
    if rbac is None:
        return None

    @asynccontextmanager
    async def transaction() -> AsyncGenerator[ConversationRepository]:
        try:
            async with postgres_transaction(settings) as connection:
                await connection.execute("SET LOCAL lock_timeout='5s'")
                await connection.execute("SET LOCAL statement_timeout='5s'")
                yield PostgresConversationRepository(connection)
        except Error as error:
            raise AuthenticationUnavailable() from error

    return ConversationService(transaction, PolicyChatSessionResolver(rbac.enforcer))
