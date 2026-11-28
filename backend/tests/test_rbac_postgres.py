"""Exercise live role/ACL enforcement through HTTP and the unified authorization service."""

import asyncio
import json
import secrets
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest
from app.adapters.postgres import postgres_conninfo
from app.core.authentication import create_iam_services
from app.main import create_app
from app.modules.iam.domain.identity_providers import PLATFORM_ISSUER, PLATFORM_PROVIDER_KEY
from app.modules.iam.domain.rbac import PERMISSION_CODES, SYSTEM_ROLE_PERMISSIONS, AuthorizationDenied, RbacConflict
from app.modules.iam.infrastructure.local_identity import LOCAL_ISSUER, password_hash, read_private_config
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from psycopg import Connection
from psycopg.errors import CheckViolation, ForeignKeyViolation
from tests.test_auth_postgres import ORIGINS, AuthFixture
from tests.test_auth_postgres import auth as auth
from tests.test_auth_postgres import postgres_settings as postgres_settings

from scripts.bootstrap_rbac import appoint_first_admin

pytestmark = pytest.mark.infrastructure
ORIGIN = "http://127.0.0.1:5174"
PASSWORD = "synthetic-rbac-password-1234"


@dataclass
class RbacFixture:
    auth: AuthFixture
    clients: dict[str, TestClient]
    users: dict[str, UUID]
    roles: dict[str, UUID]
    csrf: dict[str, str]
    kb_a: UUID
    kb_b: UUID
    embedding_model_id: UUID

    @property
    def admin(self) -> TestClient:
        return self.clients["SUPER_ADMIN"]

    def version(self) -> str:
        return self.admin.get("/api/v1/authorization/admin/me").json()["policy_version"]

    def mutate(
        self,
        method: str,
        path: str,
        payload: Mapping[str, object],
        *,
        actor: str = "SUPER_ADMIN",
        version: str | None = None,
    ):
        return self.clients[actor].request(
            method,
            path,
            headers={"Origin": ORIGIN, "X-CSRF-Token": self.csrf[actor]},
            json={"expected_policy_version": version or self.version(), "confirm": True, **payload},
        )


@pytest.fixture
def rbac(auth: AuthFixture) -> Iterator[RbacFixture]:
    path = auth.settings.local_identity_config_ref
    assert path is not None
    configuration = read_private_config(path)
    assert configuration.signing_key is not None
    accounts = [item.model_dump() for item in configuration.accounts]
    users = {"SUPER_ADMIN": auth.user_id}
    identities: dict[str, UUID] = {}
    kb_a, kb_b = uuid4(), uuid4()
    provider_id, embedding_model_id = uuid4(), uuid4()
    embedding_config_version = str(uuid4())
    with Connection.connect(postgres_conninfo(auth.settings)) as connection:
        roles = {
            str(code): UUID(str(role_id))
            for code, role_id in connection.execute("SELECT code,id FROM roles").fetchall()
        }
        connection.execute(
            "INSERT INTO user_roles(user_id,role_id) VALUES(%s,%s)", (auth.user_id, roles["SUPER_ADMIN"])
        )
        connection.execute(
            "INSERT INTO providers(id,name,provider_type,base_url,timeout_seconds,status,config_version) "
            "VALUES(%s,'RBAC fixture provider','openai_compatible','https://example.test/v1',30,'ACTIVE',%s)",
            (provider_id, str(uuid4())),
        )
        connection.execute(
            "INSERT INTO models(id,provider_id,vendor_model_key,display_name,status,capabilities,tokenizer_version,"
            "max_input_tokens,embedding_dimension,max_batch_size,is_default,weight,config_version) "
            "VALUES(%s,%s,'rbac-embedding','RBAC fixture embedding','ACTIVE',ARRAY['embedding'],NULL,32000,1024,32,false,1,%s)",
            (embedding_model_id, provider_id, embedding_config_version),
        )
        for code in ("KB_ADMIN", "AUDIT_READONLY", "EMPLOYEE"):
            user_id, identity_id = uuid4(), uuid4()
            users[code] = user_id
            identities[code] = identity_id
            salt = secrets.token_hex(16)
            accounts.append(
                {
                    "username": code,
                    "subject": str(identity_id),
                    "salt": salt,
                    "password_hash": password_hash(PASSWORD, salt),
                }
            )
            connection.execute("INSERT INTO users(id,display_name,status) VALUES(%s,%s,'ACTIVE')", (user_id, code))
            connection.execute(
                "INSERT INTO identities(id,user_id,provider_key,issuer,subject,status) VALUES(%s,%s,'local',%s,%s,'ACTIVE')",
                (identity_id, user_id, LOCAL_ISSUER, str(identity_id)),
            )
            for purpose in ("chat", "admin"):
                connection.execute(
                    "INSERT INTO identity_applications(identity_id,application) VALUES(%s,%s)", (identity_id, purpose)
                )
            if code != "EMPLOYEE":
                connection.execute("INSERT INTO user_roles(user_id,role_id) VALUES(%s,%s)", (user_id, roles[code]))
        for kb_id, kb_name in ((kb_a, "KB A"), (kb_b, "KB B")):
            connection.execute(
                "INSERT INTO knowledge_bases(id,name,status,embedding_model_id,embedding_config_version,"
                "embedding_dimensions,created_by) VALUES(%s,%s,'ACTIVE',%s,%s,1024,%s)",
                (kb_id, kb_name, embedding_model_id, embedding_config_version, auth.user_id),
            )
            for role, permission in (("AUDIT_READONLY", "READ"),):
                connection.execute(
                    "INSERT INTO kb_resource_grants(id,kb_id,purpose,principal_type,principal_id,permission) VALUES(%s,%s,'admin','ROLE',%s,%s)",
                    (uuid4(), kb_id, roles[role], permission),
                )
        for purpose, user_id in (("admin", users["KB_ADMIN"]), ("chat", users["EMPLOYEE"])):
            connection.execute(
                "INSERT INTO kb_resource_grants(id,kb_id,purpose,principal_type,principal_id,permission) VALUES(%s,%s,%s,'USER',%s,'READ')",
                (uuid4(), kb_a, purpose, user_id),
            )
    path.write_text(
        json.dumps(
            {
                "signing_key": configuration.signing_key.get_secret_value(),
                "pseudonymization_key": configuration.pseudonymization_key.get_secret_value()
                if configuration.pseudonymization_key
                else secrets.token_hex(48),
                "accounts": accounts,
            }
        )
    )
    clients = {"SUPER_ADMIN": auth.client}
    csrf: dict[str, str] = {}
    try:
        result = auth.login("admin")
        assert result.status_code == 200, result.text
        csrf["SUPER_ADMIN"] = result.json()["csrf_token"]
        for code in ("KB_ADMIN", "AUDIT_READONLY", "EMPLOYEE"):
            client = TestClient(create_app(auth.settings), client=(code, 50000))
            client.__enter__()
            clients[code] = client
            result = client.post(
                "/api/v1/auth/admin/login", headers={"Origin": ORIGIN}, json={"username": code, "password": PASSWORD}
            )
            assert result.status_code == 200, result.text
            csrf[code] = result.json()["csrf_token"]
        yield RbacFixture(auth, clients, users, roles, csrf, kb_a, kb_b, embedding_model_id)
    finally:
        for code, client in clients.items():
            if code != "SUPER_ADMIN":
                client.__exit__(None, None, None)


def test_current_fixed_matrix_and_negative_management_api(rbac: RbacFixture) -> None:
    for code in SYSTEM_ROLE_PERMISSIONS:
        client = rbac.clients[code]
        response = client.get("/api/v1/authorization/admin/me")
        assert response.status_code == 200, response.text
        assert response.json()["subject_id"] == str(rbac.users[code])
        assert frozenset(response.json()["permission_codes"]) == SYSTEM_ROLE_PERMISSIONS[code]
        assert "issuer" not in response.text and "actor_" not in response.text
        assert client.get("/api/v1/admin/roles").status_code == (403 if code == "KB_ADMIN" else 200)
    for code in ("KB_ADMIN", "AUDIT_READONLY", "EMPLOYEE"):
        denied = rbac.mutate(
            "POST",
            "/api/v1/admin/roles",
            {"code": "FORGED", "name": "secret-role-name", "permission_codes": ["role.manage"]},
            actor=code,
        )
        assert denied.status_code == 403, denied.text
        assert "secret-role-name" not in denied.text


def test_directory_admin_workflow_persists_chat_only_users_and_department_tree(rbac: RbacFixture) -> None:
    department_response = rbac.mutate(
        "POST",
        "/api/v1/admin/departments",
        {"name": "人力资源部", "description": "员工服务", "status": "ACTIVE"},
    )
    assert department_response.status_code == 201, department_response.text
    department = department_response.json()
    assert department["name"] == "人力资源部"
    assert department["children"] == []

    create_response = rbac.mutate(
        "POST",
        "/api/v1/admin/users",
        {
            "username": "new.employee",
            "display_name": "新员工",
            "gender": "undisclosed",
            "status": "ACTIVE",
            "department_ids": [department["id"]],
        },
    )
    assert create_response.status_code == 201, create_response.text
    assert create_response.headers["cache-control"] == "no-store"
    created = create_response.json()
    initial_password = created["initial_password"]
    user_id = created["user"]["id"]
    assert len(initial_password) >= 20
    assert created["user"]["applications"] == ["chat"]
    assert created["user"]["role_ids"] == []
    assert created["user"]["gender"] == "undisclosed"
    assert created["user"]["departments"] == [{"schema_version": "1.0", "id": department["id"], "name": "人力资源部"}]

    listed = rbac.admin.get("/api/v1/admin/users?page=1&page_size=20&search=new.employee")
    assert listed.status_code == 200, listed.text
    assert listed.headers["cache-control"] == "no-store"
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == user_id
    assert "initial_password" not in listed.text

    role_assignment = rbac.mutate(
        "PUT",
        f"/api/v1/admin/users/{user_id}/roles",
        {"role_ids": [str(rbac.roles["KB_ADMIN"])]},
    )
    assert role_assignment.status_code == 204, role_assignment.text
    role_only = rbac.admin.get("/api/v1/admin/users?page=1&page_size=20&search=new.employee").json()["items"][0]
    assert role_only["role_names"] == ["知识库管理员"]
    assert role_only["applications"] == ["chat"]

    local_config_path = rbac.auth.settings.local_identity_config_ref
    assert local_config_path is not None
    local_config = read_private_config(local_config_path)
    assert local_config.signing_key is not None
    assert local_config.pseudonymization_key is not None
    platform_config_path = local_config_path.with_name("platform-directory-test.json")
    platform_config_path.write_text(
        json.dumps(
            {
                "signing_key": local_config.signing_key.get_secret_value(),
                "pseudonymization_key": local_config.pseudonymization_key.get_secret_value(),
            }
        )
    )
    platform_config_path.chmod(0o600)
    platform_settings = rbac.auth.settings.model_copy(
        update={"local_identity_config_ref": None, "auth_platform_config_ref": platform_config_path}
    )
    platform_admin_identity = uuid4()
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        connection.execute(
            "INSERT INTO identities(id,user_id,provider_key,issuer,subject,status) VALUES(%s,%s,%s,%s,%s,'ACTIVE')",
            (platform_admin_identity, rbac.auth.user_id, PLATFORM_PROVIDER_KEY, PLATFORM_ISSUER, str(uuid4())),
        )
        connection.execute(
            "INSERT INTO platform_password_credentials(identity_id,username,password_hash) VALUES(%s,'fixture',%s)",
            (platform_admin_identity, PasswordHasher().hash(PASSWORD)),
        )
        connection.execute(
            "INSERT INTO identity_applications(identity_id,application) VALUES(%s,'admin'),(%s,'chat')",
            (platform_admin_identity, platform_admin_identity),
        )
    with TestClient(create_app(platform_settings)) as platform_client:
        employee_login = platform_client.post(
            "/api/v1/auth/chat/login",
            headers={"Origin": ORIGINS["chat"]},
            json={"username": "new.employee", "password": initial_password},
        )
        assert employee_login.status_code == 200, employee_login.text
        assert employee_login.json()["user"]["id"] == user_id
        admin_login_without_application = platform_client.post(
            "/api/v1/auth/admin/login",
            headers={"Origin": ORIGINS["admin"]},
            json={"username": "new.employee", "password": initial_password},
        )
        assert admin_login_without_application.status_code == 401

        application_access = rbac.mutate(
            "PUT",
            f"/api/v1/admin/users/{user_id}/applications",
            {"applications": ["chat", "admin"]},
        )
        assert application_access.status_code == 204, application_access.text
        access_only = rbac.admin.get("/api/v1/admin/users?page=1&page_size=20&search=new.employee").json()["items"][0]
        assert access_only["applications"] == ["admin", "chat"]
        assert access_only["role_names"] == ["知识库管理员"]
        assert (
            platform_client.post(
                "/api/v1/auth/admin/login",
                headers={"Origin": ORIGINS["admin"]},
                json={"username": "new.employee", "password": initial_password},
            ).status_code
            == 200
        )
        assert platform_client.get("/api/v1/authorization/admin/me").json()["permission_codes"] == [
            "dashboard.read",
            "document.read",
            "kb.read",
        ]

    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        credential = connection.execute(
            "SELECT c.password_hash, c.username FROM platform_password_credentials c "
            "JOIN identities i ON i.id=c.identity_id WHERE i.user_id=%s",
            (user_id,),
        ).fetchone()
        assert credential is not None
        assert credential[1] == "new.employee"
        assert PasswordHasher().verify(str(credential[0]), initial_password)
        applications = connection.execute(
            "SELECT application FROM identity_applications a JOIN identities i ON i.id=a.identity_id "
            "WHERE i.user_id=%s ORDER BY application",
            (user_id,),
        ).fetchall()
        assert [row[0] for row in applications] == ["admin", "chat"]
        audit_rows = connection.execute(
            "SELECT COALESCE(before_snapshot::text,'') || COALESCE(after_snapshot::text,'') "
            "FROM audit_events WHERE object_id=%s",
            (user_id,),
        ).fetchall()
        assert audit_rows
        assert all(initial_password not in str(row[0]) for row in audit_rows)

    assigned = rbac.mutate(
        "PATCH",
        f"/api/v1/admin/departments/{department['id']}",
        {
            "name": "人力资源部",
            "description": "员工服务",
            "status": "ACTIVE",
            "leader_ids": [user_id],
            "deputy_ids": [],
        },
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["leader_ids"] == [user_id]
    assert assigned.json()["member_count"] == 1

    tree = rbac.admin.get("/api/v1/admin/departments")
    assert tree.status_code == 200, tree.text
    assert tree.json()["total"] == 1
    assert tree.json()["items"][0]["leader_names"] == ["新员工"]

    child_response = rbac.mutate(
        "POST",
        "/api/v1/admin/departments",
        {"name": "员工关系组", "parent_id": department["id"], "status": "ACTIVE"},
    )
    assert child_response.status_code == 201, child_response.text
    child_id = child_response.json()["id"]
    cycle = rbac.mutate(
        "PATCH",
        f"/api/v1/admin/departments/{department['id']}",
        {
            "name": "人力资源部",
            "parent_id": child_id,
            "description": "员工服务",
            "status": "ACTIVE",
            "leader_ids": [user_id],
            "deputy_ids": [],
        },
    )
    assert cycle.status_code == 409

    disabled = rbac.mutate(
        "PATCH",
        f"/api/v1/admin/departments/{department['id']}",
        {
            "name": "人力资源部",
            "description": "员工服务",
            "status": "DISABLED",
            "leader_ids": [user_id],
            "deputy_ids": [],
        },
    )
    assert disabled.status_code == 409


def test_unified_enforcer_covers_every_fixed_operation(rbac: RbacFixture) -> None:
    service = create_iam_services(rbac.auth.settings).rbac
    assert service is not None
    for role in SYSTEM_ROLE_PERMISSIONS:
        token = rbac.clients[role].cookies["er_admin_access"]
        for permission in PERMISSION_CODES:
            kb_id = rbac.kb_a if permission in {"kb.read", "kb.manage"} else None
            if permission in SYSTEM_ROLE_PERMISSIONS[role]:
                asyncio.run(service.require("admin", token, permission, kb_id))
            else:
                with pytest.raises(AuthorizationDenied):
                    asyncio.run(service.require("admin", token, permission, kb_id))


def test_kb_scope_is_filtered_and_admin_roles_do_not_grant_chat_access(rbac: RbacFixture) -> None:
    for role, expected in (
        ("SUPER_ADMIN", {str(rbac.kb_a), str(rbac.kb_b)}),
        ("AUDIT_READONLY", {str(rbac.kb_a), str(rbac.kb_b)}),
        ("KB_ADMIN", {str(rbac.kb_a)}),
        ("EMPLOYEE", set[str]()),
    ):
        response = rbac.clients[role].get("/api/v1/authorization/admin/knowledge-bases")
        assert {item["kb_id"] for item in response.json()["items"]} == expected
    client = rbac.clients["KB_ADMIN"]
    assert client.get(f"/api/v1/authorization/admin/knowledge-bases/{rbac.kb_b}").status_code == 403
    assert client.get(f"/api/v1/authorization/admin/knowledge-bases/{rbac.kb_a}").json()["can_manage"] is False
    result = rbac.auth.login("chat")
    assert result.status_code == 200
    assert rbac.admin.get("/api/v1/authorization/chat/knowledge-bases").json()["items"] == []


def test_custom_role_cannot_escalate_and_permission_edits_take_effect_immediately(rbac: RbacFixture) -> None:
    for code in ("role.manage", "user.manage", "acl.manage", "provider.manage", "trace.reveal_identity"):
        assert (
            rbac.mutate(
                "POST", "/api/v1/admin/roles", {"code": "ESCALATE", "name": "forbidden", "permission_codes": [code]}
            ).status_code
            == 403
        )
    created = rbac.mutate(
        "POST",
        "/api/v1/admin/roles",
        {"code": "CUSTOM_READER", "name": "自定义只读", "permission_codes": ["role.read"]},
    )
    assert created.status_code == 201, created.text
    role_id = created.json()["role"]["id"]
    assert (
        rbac.mutate("PUT", f"/api/v1/admin/users/{rbac.users['EMPLOYEE']}/roles", {"role_ids": [role_id]}).status_code
        == 204
    )
    employee = rbac.clients["EMPLOYEE"]
    assert employee.get("/api/v1/admin/roles").status_code == 200
    assert (
        rbac.mutate("PATCH", f"/api/v1/admin/roles/{role_id}", {"name": "撤销读取", "permission_codes": []}).status_code
        == 200
    )
    assert employee.get("/api/v1/admin/roles").status_code == 403
    assert rbac.mutate("DELETE", f"/api/v1/admin/roles/{role_id}", {}).status_code == 204
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        permission_row = connection.execute("SELECT id FROM permissions WHERE code='role.read'").fetchone()
        assert permission_row is not None
        permission_id = str(permission_row[0])
        summaries = connection.execute(
            "SELECT before_snapshot,after_snapshot FROM audit_events WHERE object_id=%s AND action='iam.permission_change' AND result='SUCCEEDED'",
            (role_id,),
        ).fetchall()
        assert len(summaries) == 1
        assert summaries[0][0]["permission_ids"] == [permission_id]
        assert summaries[0][1]["permission_ids"] == []


def test_fixed_roles_and_last_active_administrator_are_protected(rbac: RbacFixture) -> None:
    for role_id in rbac.roles.values():
        assert (
            rbac.mutate(
                "PATCH", f"/api/v1/admin/roles/{role_id}", {"name": "tampered", "permission_codes": []}
            ).status_code
            == 409
        )
        assert rbac.mutate("DELETE", f"/api/v1/admin/roles/{role_id}", {}).status_code == 409
    response = rbac.mutate("PUT", f"/api/v1/admin/users/{rbac.users['SUPER_ADMIN']}/roles", {"role_ids": []})
    assert response.status_code == 409
    application_revoke = rbac.mutate(
        "PUT",
        f"/api/v1/admin/users/{rbac.users['SUPER_ADMIN']}/applications",
        {"applications": ["chat"]},
    )
    assert application_revoke.status_code == 409
    assert rbac.admin.get("/api/v1/admin/roles").status_code == 200


def test_stale_version_csrf_confirmation_and_principal_forgery_are_rejected(rbac: RbacFixture) -> None:
    version = rbac.version()
    payload = {"code": "READER", "name": "reader", "permission_codes": ["role.read"]}
    assert rbac.mutate("POST", "/api/v1/admin/roles", payload).status_code == 201
    assert rbac.mutate("POST", "/api/v1/admin/roles", {**payload, "code": "STALE"}, version=version).status_code == 409
    response = rbac.admin.post(
        "/api/v1/admin/roles",
        headers={"Origin": ORIGIN},
        json={"expected_policy_version": rbac.version(), "confirm": True, **payload},
    )
    assert response.status_code == 403
    assert rbac.mutate("POST", "/api/v1/admin/roles", {**payload, "confirm": False}).status_code == 422
    assert (
        rbac.mutate(
            "POST", "/api/v1/admin/roles", {**payload, "subject_id": str(rbac.users["SUPER_ADMIN"])}
        ).status_code
        == 422
    )


def test_resource_revocation_and_transactional_audit(rbac: RbacFixture) -> None:
    client = rbac.clients["KB_ADMIN"]
    assert client.get(f"/api/v1/authorization/admin/knowledge-bases/{rbac.kb_b}").status_code == 403
    grant = {
        "application": "admin",
        "principal_type": "USER",
        "principal_id": str(rbac.users["KB_ADMIN"]),
        "permission": "READ",
    }
    assert rbac.mutate("PUT", f"/api/v1/admin/kb-access/{rbac.kb_b}", grant).status_code == 204
    assert client.get(f"/api/v1/authorization/admin/knowledge-bases/{rbac.kb_b}").status_code == 200
    listed = rbac.admin.get(f"/api/v1/admin/kb-access/{rbac.kb_b}").json()["items"]
    grant_id = next(
        item["grant"]["id"] for item in listed if item["grant"]["principal_id"] == str(rbac.users["KB_ADMIN"])
    )
    assert rbac.mutate("DELETE", f"/api/v1/admin/kb-access/{rbac.kb_b}/{grant_id}", {}).status_code == 204
    assert client.get(f"/api/v1/authorization/admin/knowledge-bases/{rbac.kb_b}").status_code == 403
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute(
            "SELECT count(*) FROM audit_events WHERE action='iam.permission_change' AND result='SUCCEEDED'"
        ).fetchone() == (2,)
        audit_row = connection.execute(
            "SELECT after_snapshot FROM audit_events WHERE action='iam.permission_change' AND result='SUCCEEDED' AND after_snapshot->>'enabled'='true'"
        ).fetchone()
        assert audit_row is not None
        after = audit_row[0]
        assert after["resource_purpose"] == "admin"
        assert after["resource_grant"]["principal_id"] == str(rbac.users["KB_ADMIN"])
        assert after["resource_grant"]["permission"] == "READ"


def test_audit_failure_rolls_back_role_creation(rbac: RbacFixture) -> None:
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        connection.execute(
            "CREATE FUNCTION refuse_rbac_audit() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.action<>'iam.login' THEN RAISE EXCEPTION 'audit unavailable'; END IF; RETURN NEW; END $$"
        )
        connection.execute(
            "CREATE TRIGGER refuse_rbac_audit BEFORE INSERT ON audit_events FOR EACH ROW EXECUTE FUNCTION refuse_rbac_audit()"
        )
    response = rbac.mutate(
        "POST", "/api/v1/admin/roles", {"code": "ROLLBACK_PROBE", "name": "rollback", "permission_codes": []}
    )
    assert response.status_code == 503, response.text
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute("SELECT count(*) FROM roles WHERE code='ROLLBACK_PROBE'").fetchone() == (0,)


def test_bootstrap_requires_an_explicit_active_user_and_is_single_use(auth: AuthFixture) -> None:
    asyncio.run(appoint_first_admin(auth.settings, auth.user_id))
    with pytest.raises(RbacConflict):
        asyncio.run(appoint_first_admin(auth.settings, auth.user_id))


def test_concurrent_stale_mutations_cannot_both_commit(rbac: RbacFixture) -> None:
    version = rbac.version()

    def create(number: int) -> int:
        with TestClient(create_app(rbac.auth.settings)) as client:
            client.cookies.update(dict(rbac.admin.cookies))
            response = client.post(
                "/api/v1/admin/roles",
                headers={"Origin": ORIGIN, "X-CSRF-Token": rbac.csrf["SUPER_ADMIN"]},
                json={
                    "expected_policy_version": version,
                    "confirm": True,
                    "code": f"CONCURRENT_{number}",
                    "name": "concurrent",
                    "permission_codes": [],
                },
            )
            return response.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(create, range(2))) == [201, 409]


def test_direct_database_constraints_protect_fixed_matrix_and_acl_references(rbac: RbacFixture) -> None:
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        for statement in (
            "DELETE FROM role_permissions WHERE role_id=(SELECT id FROM roles WHERE code='SUPER_ADMIN')",
            "UPDATE permissions SET code='forged.manage',resource='forged',action='manage' WHERE code='role.read'",
            "TRUNCATE role_permissions",
        ):
            with pytest.raises(CheckViolation), connection.transaction():
                connection.execute(statement)
        with pytest.raises(ForeignKeyViolation), connection.transaction():
            connection.execute(
                "INSERT INTO kb_resource_grants(id,kb_id,purpose,principal_type,principal_id,permission) VALUES(%s,%s,'admin','USER',%s,'READ')",
                (uuid4(), rbac.kb_a, uuid4()),
            )
        with pytest.raises(ForeignKeyViolation), connection.transaction():
            connection.execute(
                "INSERT INTO kb_resource_grants(id,kb_id,purpose,principal_type,principal_id,permission) VALUES(%s,%s,'admin','USER',%s,'READ')",
                (uuid4(), uuid4(), rbac.users["SUPER_ADMIN"]),
            )


def test_existing_jwt_loses_authority_after_role_revocation(rbac: RbacFixture) -> None:
    client = rbac.clients["AUDIT_READONLY"]
    assert client.get("/api/v1/admin/roles").status_code == 200
    assert (
        rbac.mutate("PUT", f"/api/v1/admin/users/{rbac.users['AUDIT_READONLY']}/roles", {"role_ids": []}).status_code
        == 204
    )
    assert (
        client.get(
            "/api/v1/admin/roles", headers={"X-Roles": "SUPER_ADMIN", "X-User-ID": str(rbac.users["SUPER_ADMIN"])}
        ).status_code
        == 403
    )
    response = client.get("/api/v1/authorization/admin/me")
    assert response.status_code == 200 and response.json()["permission_codes"] == []


def test_acl_read_requires_resource_access_and_grants_reference_existing_resources(rbac: RbacFixture) -> None:
    unknown = uuid4()
    for actor in ("SUPER_ADMIN", "AUDIT_READONLY"):
        assert rbac.clients[actor].get(f"/api/v1/admin/kb-access/{unknown}").status_code == 403
    # Only the nondelegable security-management capability can establish a first ACL.
    assert rbac.admin.get(f"/api/v1/authorization/admin/knowledge-bases/{unknown}").status_code == 403
    assert (
        rbac.mutate(
            "PUT",
            f"/api/v1/admin/kb-access/{rbac.kb_a}",
            {
                "application": "admin",
                "principal_type": "USER",
                "principal_id": str(rbac.users["SUPER_ADMIN"]),
                "permission": "MANAGE",
            },
        ).status_code
        == 204
    )
    assert rbac.admin.get(f"/api/v1/admin/kb-access/{rbac.kb_a}").status_code == 200
    assert rbac.clients["AUDIT_READONLY"].get(f"/api/v1/admin/kb-access/{unknown}").status_code == 403


def test_super_admin_admin_kb_access_is_role_derived_and_has_no_chat_grant(rbac: RbacFixture) -> None:
    assert rbac.admin.get(f"/api/v1/authorization/admin/knowledge-bases/{rbac.kb_a}").json() == {
        "kb_id": str(rbac.kb_a),
        "can_manage": True,
    }
    scopes = rbac.admin.get("/api/v1/authorization/admin/knowledge-bases?page=1&page_size=20").json()["items"]
    assert {item["kb_id"] for item in scopes} == {str(rbac.kb_a), str(rbac.kb_b)}
    assert all(item["can_manage"] for item in scopes)
    grants = rbac.admin.get(f"/api/v1/admin/kb-access/{rbac.kb_a}").json()["items"]
    assert all(
        item["grant"]["principal_id"] != str(rbac.roles["SUPER_ADMIN"])
        for item in grants
        if item["application"] == "admin"
    )


def test_department_acl_batch_is_atomic_and_uses_live_membership(rbac: RbacFixture) -> None:
    department_id = uuid4()
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        connection.execute(
            "INSERT INTO departments(id,name,status) VALUES(%s,'授权测试部门','ACTIVE')", (department_id,)
        )
        connection.execute(
            "INSERT INTO department_memberships(department_id,user_id,duty) VALUES(%s,%s,'LEAD'),(%s,%s,'MEMBER')",
            (department_id, rbac.users["KB_ADMIN"], department_id, rbac.users["EMPLOYEE"]),
        )

    path = f"/api/v1/admin/kb-access/{rbac.kb_b}/batch"
    payload = {
        "upsert": [
            {
                "application": "admin",
                "principal_type": "DEPARTMENT",
                "principal_id": str(department_id),
                "permission": "READ",
            },
            {
                "application": "chat",
                "principal_type": "DEPARTMENT",
                "principal_id": str(department_id),
                "permission": "READ",
            },
        ],
        "revoke_ids": [],
    }
    assert rbac.mutate("POST", path, payload).status_code == 204
    assert rbac.clients["KB_ADMIN"].get(f"/api/v1/authorization/admin/knowledge-bases/{rbac.kb_b}").status_code == 200
    employee = rbac.clients["EMPLOYEE"]
    assert (
        employee.post(
            "/api/v1/auth/chat/login",
            headers={"Origin": "http://127.0.0.1:5173"},
            json={"username": "EMPLOYEE", "password": PASSWORD},
        ).status_code
        == 200
    )
    assert employee.get(f"/api/v1/authorization/chat/knowledge-bases/{rbac.kb_b}").status_code == 200

    before_membership_change = rbac.version()
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        connection.execute(
            "DELETE FROM department_memberships WHERE department_id=%s AND user_id=%s",
            (department_id, rbac.users["EMPLOYEE"]),
        )
    assert rbac.version() != before_membership_change
    assert employee.get(f"/api/v1/authorization/chat/knowledge-bases/{rbac.kb_b}").status_code == 403

    grants = rbac.admin.get(f"/api/v1/admin/kb-access/{rbac.kb_b}").json()["items"]
    ids = [
        item["grant"]["id"]
        for item in grants
        if item["grant"]["principal_type"] == "DEPARTMENT" and item["grant"]["principal_id"] == str(department_id)
    ]
    assert len(ids) == 2
    assert rbac.mutate("POST", path, {"upsert": [], "revoke_ids": ids}).status_code == 204
    assert employee.get(f"/api/v1/authorization/chat/knowledge-bases/{rbac.kb_b}").status_code == 403


def test_department_batch_with_stale_revoke_writes_no_partial_grants(rbac: RbacFixture) -> None:
    department_id = uuid4()
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        connection.execute(
            "INSERT INTO departments(id,name,status) VALUES(%s,'批次回滚部门','ACTIVE')", (department_id,)
        )
    response = rbac.mutate(
        "POST",
        f"/api/v1/admin/kb-access/{rbac.kb_b}/batch",
        {
            "upsert": [
                {
                    "application": "chat",
                    "principal_type": "DEPARTMENT",
                    "principal_id": str(department_id),
                    "permission": "READ",
                }
            ],
            "revoke_ids": [str(uuid4())],
        },
    )
    assert response.status_code == 409
    grants = rbac.admin.get(f"/api/v1/admin/kb-access/{rbac.kb_b}").json()["items"]
    assert all(item["grant"]["principal_id"] != str(department_id) for item in grants)


def test_legacy_principal_type_isolation_and_chat_grant_revocation(rbac: RbacFixture) -> None:
    source_id = uuid4()
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        for kind, actor in (("EMPLOYEE", "KB_ADMIN"), ("ADMIN_USER", "AUDIT_READONLY")):
            connection.execute(
                "INSERT INTO subject_bindings(principal_type,principal_id,user_id) VALUES(%s,%s,%s)",
                (kind, source_id, rbac.users[actor]),
            )
    assert (
        rbac.mutate(
            "PUT",
            f"/api/v1/admin/kb-access/{rbac.kb_b}",
            {
                "application": "chat",
                "principal_type": "EMPLOYEE",
                "principal_id": str(source_id),
                "permission": "READ",
            },
        ).status_code
        == 204
    )
    for actor, status in (("KB_ADMIN", 200), ("AUDIT_READONLY", 403)):
        client = rbac.clients[actor]
        assert (
            client.post(
                "/api/v1/auth/chat/login",
                headers={"Origin": "http://127.0.0.1:5173"},
                json={"username": actor, "password": PASSWORD},
            ).status_code
            == 200
        )
        assert client.get(f"/api/v1/authorization/chat/knowledge-bases/{rbac.kb_b}").status_code == status
    grants = rbac.admin.get(f"/api/v1/admin/kb-access/{rbac.kb_b}").json()["items"]
    grant_id = next(item["grant"]["id"] for item in grants if item["application"] == "chat")
    assert rbac.mutate("DELETE", f"/api/v1/admin/kb-access/{rbac.kb_b}/{grant_id}", {}).status_code == 204
    assert rbac.clients["KB_ADMIN"].get(f"/api/v1/authorization/chat/knowledge-bases/{rbac.kb_b}").status_code == 403


def test_missing_or_revoked_session_cannot_access_rbac(rbac: RbacFixture) -> None:
    with TestClient(create_app(rbac.auth.settings)) as anonymous:
        assert anonymous.get("/api/v1/admin/roles").status_code == 401
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        connection.execute(
            "UPDATE auth_sessions SET revoked_at=CURRENT_TIMESTAMP WHERE user_id=%s", (rbac.users["SUPER_ADMIN"],)
        )
    assert rbac.admin.get("/api/v1/admin/roles").status_code == 401
    assert (
        rbac.admin.post(
            "/api/v1/admin/roles",
            headers={"Origin": ORIGIN, "X-CSRF-Token": rbac.csrf["SUPER_ADMIN"]},
            json={
                "confirm": True,
                "expected_policy_version": "rbac-v1:1",
                "code": "DENIED",
                "name": "denied",
                "permission_codes": [],
            },
        ).status_code
        == 401
    )
