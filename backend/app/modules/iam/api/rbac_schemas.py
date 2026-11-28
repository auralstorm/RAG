"""Safe RBAC views and explicit, version-bound mutation intents."""

from typing import Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from app.api.schemas.common import HttpContract
from app.modules.iam.domain.contracts import PermissionCode, Role
from app.modules.iam.domain.sessions import Application
from app.modules.policy.domain.contracts import KnowledgePermission, PolicyVersion, ResourceGrant


class RoleView(HttpContract):
    role: Role
    permission_codes: tuple[str, ...]


class CapabilityView(HttpContract):
    subject_id: UUID
    application: Application
    policy_version: PolicyVersion
    roles: tuple[Role, ...]
    permission_codes: tuple[str, ...]


class KnowledgeScope(HttpContract):
    kb_id: UUID
    can_manage: bool


class GrantView(HttpContract):
    application: Application
    grant: ResourceGrant


class ConfirmedMutation(HttpContract):
    expected_policy_version: PolicyVersion
    confirm: Literal[True]


class CreateRole(ConfirmedMutation):
    code: str = Field(min_length=1, max_length=64, pattern=r"^[A-Z][A-Z0-9_]*$")
    name: str = Field(min_length=1, max_length=128, pattern=r"\S")
    permission_codes: tuple[PermissionCode, ...] = Field(max_length=100)


class UpdateRole(ConfirmedMutation):
    name: str = Field(min_length=1, max_length=128, pattern=r"\S")
    permission_codes: tuple[PermissionCode, ...] = Field(max_length=100)


class AssignRoles(ConfirmedMutation):
    role_ids: tuple[UUID, ...] = Field(max_length=100)


class PutGrant(ConfirmedMutation):
    application: Application
    principal_type: Literal["USER", "ROLE", "ADMIN_USER", "EMPLOYEE", "DEPARTMENT"]
    principal_id: UUID
    permission: KnowledgePermission


class BatchGrant(HttpContract):
    application: Application
    principal_type: Literal["USER", "ROLE", "ADMIN_USER", "EMPLOYEE", "DEPARTMENT"]
    principal_id: UUID
    permission: KnowledgePermission


class BatchKnowledgeAccess(ConfirmedMutation):
    upsert: tuple[BatchGrant, ...] = Field(max_length=20)
    revoke_ids: tuple[UUID, ...] = Field(max_length=20)

    @model_validator(mode="after")
    def validate_batch(self) -> Self:
        upsert_keys = [(item.application, item.principal_type, item.principal_id) for item in self.upsert]
        if not upsert_keys and not self.revoke_ids:
            raise ValueError("Knowledge-base access batch cannot be empty")
        if len(upsert_keys) != len(set(upsert_keys)):
            raise ValueError("Knowledge-base access batch contains duplicate grants")
        if len(self.revoke_ids) != len(set(self.revoke_ids)):
            raise ValueError("Knowledge-base access batch contains duplicate revocations")
        if any(item.application == "chat" and item.permission is not KnowledgePermission.READ for item in self.upsert):
            raise ValueError("Chat grants can only have READ permission")
        return self
