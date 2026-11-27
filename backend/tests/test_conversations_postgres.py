"""Verify owner-scoped conversation persistence and lifecycle on real PostgreSQL."""

from uuid import UUID, uuid4

import pytest
from app.adapters.postgres import postgres_conninfo
from app.main import create_app
from fastapi.testclient import TestClient
from psycopg import Connection
from tests.test_auth_postgres import ORIGINS, AuthFixture

pytestmark = pytest.mark.infrastructure
pytest_plugins = ("tests.test_auth_postgres",)


def test_conversation_api_persists_owner_scope_and_soft_deletion(auth: AuthFixture) -> None:
    login = auth.login("chat")
    assert login.status_code == 200, login.text
    csrf = login.json()["csrf_token"]
    created = auth.client.post(
        "/api/v1/chat/conversations",
        headers={"Origin": ORIGINS["chat"], "X-CSRF-Token": csrf},
        json={"title": "仅用于授权测试的会话"},
    )
    assert created.status_code == 201, created.text
    conversation_id = UUID(created.json()["conversation"]["id"])
    assert "owner_subject_id" not in created.text

    foreign_id = uuid4()
    foreign_owner_id = uuid4()
    with Connection.connect(postgres_conninfo(auth.settings)) as connection:
        connection.execute(
            "INSERT INTO users(id,display_name,status) VALUES(%s,'另一位测试员工','ACTIVE')",
            (foreign_owner_id,),
        )
        connection.execute(
            "INSERT INTO conversations(id,owner_subject_id,title) VALUES(%s,%s,'另一个主体的会话')",
            (foreign_id, foreign_owner_id),
        )
        row = connection.execute(
            "SELECT owner_subject_id,deleted_at FROM conversations WHERE id=%s",
            (conversation_id,),
        ).fetchone()
        assert row == (auth.user_id, None)

    assert auth.client.get("/api/v1/chat/conversations").json()["total"] == 1
    assert auth.client.get(f"/api/v1/chat/conversations/{foreign_id}").status_code == 404
    deleted = auth.client.delete(
        f"/api/v1/chat/conversations/{conversation_id}",
        headers={"Origin": ORIGINS["chat"], "X-CSRF-Token": csrf},
    )
    assert deleted.status_code == 204
    assert auth.client.get(f"/api/v1/chat/conversations/{conversation_id}").status_code == 404
    with Connection.connect(postgres_conninfo(auth.settings)) as connection:
        assert connection.execute(
            "SELECT deleted_at IS NOT NULL FROM conversations WHERE id=%s",
            (conversation_id,),
        ).fetchone() == (True,)


def test_conversation_api_requires_chat_application_session(auth: AuthFixture) -> None:
    response = auth.client.post(
        "/api/v1/auth/admin/login",
        headers={"Origin": ORIGINS["admin"]},
        json={"username": "fixture", "password": "synthetic-private-password-1234"},
    )
    assert response.status_code == 200
    with TestClient(create_app(auth.settings)) as client:
        client.cookies.update(response.cookies)
        denied = client.get("/api/v1/chat/conversations")
        assert denied.status_code == 401
