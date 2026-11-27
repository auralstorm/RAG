"""Verify Knowledge Base management against live policy and PostgreSQL constraints."""

from uuid import uuid4

import pytest
from app.adapters.postgres import postgres_conninfo
from psycopg import Connection
from psycopg.errors import ForeignKeyViolation
from tests.test_rbac_postgres import ORIGIN, RbacFixture
from tests.test_rbac_postgres import rbac as rbac

pytestmark = pytest.mark.infrastructure
pytest_plugins = ("tests.test_rbac_postgres",)
BASE = "/api/v1/admin/knowledge-bases"


def test_knowledge_base_crud_uses_current_policy_model_binding_and_soft_delete(rbac: RbacFixture) -> None:
    listed = rbac.admin.get(BASE)
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 2

    options = rbac.admin.get(f"{BASE}/embedding-models")
    assert options.status_code == 200, options.text
    assert {item["id"] for item in options.json()["items"]} == {str(rbac.embedding_model_id)}

    created = rbac.mutate(
        "POST",
        BASE,
        {
            "name": "产品资料",
            "description": "仅供授权用户检索",
            "embedding_model_id": str(rbac.embedding_model_id),
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    kb_id = body["id"]
    assert body["embedding_model_name"] == "RBAC fixture embedding"
    assert body["embedding"]["embedding_model_id"] == str(rbac.embedding_model_id)
    assert body["embedding"]["dimensions"] == 1024
    assert body["embedding"]["config_version"]
    assert "owner_subject_id" not in created.text and "credential" not in created.text

    read_only = rbac.clients["KB_ADMIN"].get(BASE)
    assert read_only.status_code == 200
    assert {item["id"] for item in read_only.json()["items"]} == {str(rbac.kb_a)}
    assert rbac.clients["KB_ADMIN"].get(f"{BASE}/{rbac.kb_a}").status_code == 200
    assert rbac.clients["KB_ADMIN"].get(f"{BASE}/{rbac.kb_b}").status_code == 403

    changed = rbac.mutate(
        "PATCH",
        f"{BASE}/{kb_id}",
        {
            "expected_updated_at": body["updated_at"],
            "description": "更新后的用途",
            "status": "DISABLED",
        },
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["description"] == "更新后的用途"
    assert changed.json()["status"] == "DISABLED"

    stale = rbac.mutate(
        "PATCH",
        f"{BASE}/{kb_id}",
        {"expected_updated_at": body["updated_at"], "name": "过期修改"},
    )
    assert stale.status_code == 409
    assert rbac.admin.get(f"{BASE}/{kb_id}").json()["name"] == "产品资料"

    deleted = rbac.mutate(
        "DELETE",
        f"{BASE}/{kb_id}",
        {"expected_updated_at": changed.json()["updated_at"]},
    )
    assert deleted.status_code == 204, deleted.text
    final = rbac.admin.get(f"{BASE}/{kb_id}")
    assert final.status_code == 200
    assert final.json()["status"] == "DELETING"
    assert final.json()["deleted_at"] is None

    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        grant = connection.execute(
            "SELECT permission FROM kb_resource_grants WHERE kb_id=%s AND purpose='admin' "
            "AND principal_type='ROLE' AND principal_id=%s",
            (kb_id, rbac.roles["SUPER_ADMIN"]),
        ).fetchone()
        assert grant == ("MANAGE",)
        with pytest.raises(ForeignKeyViolation), connection.transaction():
            connection.execute(
                "INSERT INTO kb_resource_grants(id,kb_id,purpose,principal_type,principal_id,permission) "
                "VALUES(%s,%s,'admin','ROLE',%s,'READ')",
                (uuid4(), uuid4(), rbac.roles["KB_ADMIN"]),
            )


def test_knowledge_base_write_requires_global_manage_and_csrf(rbac: RbacFixture) -> None:
    response = rbac.clients["KB_ADMIN"].post(
        BASE,
        headers={"Origin": ORIGIN, "X-CSRF-Token": rbac.csrf["KB_ADMIN"]},
        json={
            "expected_policy_version": rbac.version(),
            "confirm": True,
            "name": "未授权创建",
            "embedding_model_id": str(rbac.embedding_model_id),
        },
    )
    assert response.status_code == 403

    missing_csrf = rbac.admin.post(
        BASE,
        headers={"Origin": ORIGIN},
        json={
            "expected_policy_version": rbac.version(),
            "confirm": True,
            "name": "没有 CSRF",
            "embedding_model_id": str(rbac.embedding_model_id),
        },
    )
    assert missing_csrf.status_code == 403
