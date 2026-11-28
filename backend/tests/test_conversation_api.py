"""Verify the Chat conversation API at the use-case and ASGI boundaries."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import pytest
from app.api.errors import install_error_handlers
from app.api.middleware.request_context import RequestContextMiddleware
from app.modules.conversations.api.routes import create_conversation_router
from app.modules.conversations.application.conversations import (
    ChatPrincipal,
    ConversationService,
)
from app.modules.conversations.domain.contracts import Conversation, StoredConversation
from app.modules.conversations.domain.repository import ConversationRepository
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.types import ASGIApp

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
OWNER = UUID(int=101)
CONVERSATION_ID = UUID(int=102)


class FakeRepository:
    def __init__(self) -> None:
        self.records: dict[UUID, StoredConversation] = {}

    async def create_conversation(self, record: StoredConversation) -> StoredConversation:
        self.records[record.conversation.id] = record
        return record

    async def list_conversations(
        self, owner_id: UUID, *, offset: int, limit: int
    ) -> tuple[int, tuple[StoredConversation, ...]]:
        records = tuple(
            sorted(
                (
                    item
                    for item in self.records.values()
                    if item.owner_subject_id == owner_id and item.deleted_at is None
                ),
                key=lambda item: item.conversation.updated_at,
                reverse=True,
            )
        )
        return len(records), records[offset : offset + limit]

    async def conversation(self, conversation_id: UUID, owner_id: UUID) -> StoredConversation | None:
        record = self.records.get(conversation_id)
        if record is None or record.owner_subject_id != owner_id or record.deleted_at is not None:
            return None
        return record

    async def delete_conversation(self, conversation_id: UUID, owner_id: UUID, *, now: datetime) -> bool:
        record = await self.conversation(conversation_id, owner_id)
        if record is None:
            return False
        self.records[conversation_id] = StoredConversation.model_validate(
            {
                **record.model_dump(),
                "deleted_at": now,
                "conversation": {**record.conversation.model_dump(), "updated_at": now},
            }
        )
        return True


@dataclass
class FakeTransaction:
    repository: FakeRepository

    @asynccontextmanager
    async def __call__(self) -> AsyncGenerator[ConversationRepository]:
        yield self.repository  # type: ignore[misc]


class FakeChatSessions:
    def __init__(self, *, owner_id: UUID = OWNER, csrf_token: str = "csrf-secret") -> None:
        self.owner_id = owner_id
        self.csrf_token = csrf_token

    async def current(self, token: str, repository: ConversationRepository) -> ChatPrincipal:
        assert token == "chat-access-token"
        assert repository is not None
        return ChatPrincipal(user_id=self.owner_id, csrf_token=self.csrf_token)


@pytest.mark.anyio
async def test_conversation_service_creates_lists_and_conceals_other_owners() -> None:
    repository = FakeRepository()
    service = ConversationService(FakeTransaction(repository), FakeChatSessions(), clock=lambda: NOW)
    created = await service.create("chat-access-token", "csrf-secret", "产品问答")
    assert created.title == "产品问答"
    assert (await service.list("chat-access-token", page=1, page_size=20)).total == 1

    with pytest.raises(LookupError, match="Conversation is unavailable"):
        await service.get("chat-access-token", UUID(int=999))


@pytest.mark.anyio
async def test_conversation_service_requires_csrf_and_soft_deletes_only_owned_record() -> None:
    repository = FakeRepository()
    service = ConversationService(FakeTransaction(repository), FakeChatSessions(), clock=lambda: NOW)
    created = await service.create("chat-access-token", "csrf-secret", "产品问答")

    with pytest.raises(PermissionError, match="CSRF"):
        await service.delete("chat-access-token", "wrong-token", created.id)
    assert (await service.get("chat-access-token", created.id)) == created

    await service.delete("chat-access-token", "csrf-secret", created.id)
    with pytest.raises(LookupError, match="Conversation is unavailable"):
        await service.get("chat-access-token", created.id)


def asgi_app(service: ConversationService) -> ASGIApp:
    application = FastAPI()
    application.include_router(
        create_conversation_router(service, {"chat": ["https://chat.example.test"], "admin": []})
    )
    install_error_handlers(application)
    application.add_middleware(RequestContextMiddleware)
    return application


def test_chat_conversation_api_requires_origin_cookie_and_csrf_for_mutations() -> None:
    service = ConversationService(FakeTransaction(FakeRepository()), FakeChatSessions(), clock=lambda: NOW)
    with TestClient(asgi_app(service)) as client:
        missing_origin = client.post(
            "/api/v1/chat/conversations",
            json={"title": "产品问答"},
        )
        assert missing_origin.status_code == 403

        valid_origin = {"Origin": "https://chat.example.test"}
        client.cookies.set("er_chat_access", "chat-access-token")
        missing_csrf = client.post(
            "/api/v1/chat/conversations",
            json={"title": "产品问答"},
            headers=valid_origin,
        )
        assert missing_csrf.status_code == 403

        created = client.post(
            "/api/v1/chat/conversations",
            json={"title": "产品问答"},
            headers={"Origin": "https://chat.example.test", "X-CSRF-Token": "csrf-secret"},
        )
        assert created.status_code == 201
        assert created.json()["conversation"]["title"] == "产品问答"
        assert created.headers["cache-control"] == "no-store"

        conversation_id = created.json()["conversation"]["id"]
        deleted = client.delete(
            f"/api/v1/chat/conversations/{conversation_id}",
            headers={"Origin": "https://chat.example.test", "X-CSRF-Token": "csrf-secret"},
        )
        assert deleted.status_code == 204


def test_chat_conversation_api_hides_foreign_conversation_as_not_found() -> None:
    repository = FakeRepository()
    record = StoredConversation(
        conversation=Conversation(
            id=CONVERSATION_ID,
            title="private conversation",
            created_at=NOW,
            updated_at=NOW,
        ),
        owner_subject_id=UUID(int=999),
    )
    repository.records[CONVERSATION_ID] = record
    service = ConversationService(FakeTransaction(repository), FakeChatSessions(), clock=lambda: NOW)
    with TestClient(asgi_app(service)) as client:
        client.cookies.set("er_chat_access", "chat-access-token")
        response = client.get(
            f"/api/v1/chat/conversations/{CONVERSATION_ID}",
            headers={"Origin": "https://chat.example.test"},
        )
    assert response.status_code == 404
    assert "private conversation" not in response.text
