"""User directory and department membership facts for the Admin account workflows."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from enum import StrEnum
from typing import Protocol, Self
from uuid import UUID

from pydantic import Field, model_validator

from app.core.contracts import UtcTimestamp
from app.modules.audit.domain.contracts import AuditEvent
from app.modules.iam.domain.contracts import IamContract, UserGender, UserStatus
from app.modules.iam.domain.rbac import RbacRepository
from app.modules.iam.domain.sessions import Application


class DepartmentStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class DepartmentDuty(StrEnum):
    MEMBER = "MEMBER"
    LEAD = "LEAD"
    DEPUTY = "DEPUTY"


class DepartmentRef(IamContract):
    id: UUID
    name: str


class UserDirectoryEntry(IamContract):
    id: UUID
    username: str
    display_name: str
    gender: UserGender | None
    status: UserStatus
    departments: tuple[DepartmentRef, ...] = ()
    applications: tuple[Application, ...] = ()
    role_ids: tuple[UUID, ...] = ()
    role_names: tuple[str, ...] = ()
    created_at: UtcTimestamp


class UserListResult(IamContract):
    items: tuple[UserDirectoryEntry, ...]
    total: int


class DepartmentNode(IamContract):
    id: UUID
    name: str
    parent_id: UUID | None
    description: str
    status: DepartmentStatus
    leader_ids: tuple[UUID, ...] = ()
    deputy_ids: tuple[UUID, ...] = ()
    leader_names: tuple[str, ...] = ()
    deputy_names: tuple[str, ...] = ()
    member_count: int = Field(ge=0)
    created_at: UtcTimestamp
    children: tuple["DepartmentNode", ...] = ()


class DepartmentTreeResult(IamContract):
    items: tuple[DepartmentNode, ...]
    total: int


class CreateUserResult(IamContract):
    user: UserDirectoryEntry
    initial_password: str = Field(repr=False)


class DirectoryRepository(RbacRepository, Protocol):
    async def list_user_directory(
        self, *, offset: int, limit: int, search: str | None, status: UserStatus | None
    ) -> tuple[tuple[UserDirectoryEntry, ...], int]: ...

    async def user_directory(self, user_id: UUID) -> UserDirectoryEntry | None: ...

    async def create_platform_user(
        self,
        *,
        user_id: UUID,
        identity_id: UUID,
        username: str,
        display_name: str,
        gender: UserGender | None,
        status: UserStatus,
        password_hash: str,
        department_ids: tuple[UUID, ...],
    ) -> None: ...

    async def update_directory_user(
        self,
        *,
        user_id: UUID,
        display_name: str,
        gender: UserGender | None,
        status: UserStatus,
        department_ids: tuple[UUID, ...],
    ) -> bool: ...

    async def user_applications(self, user_id: UUID) -> tuple[Application, ...]: ...

    async def set_user_applications(self, user_id: UUID, applications: tuple[Application, ...]) -> None: ...

    async def replace_department_leads(
        self, department_id: UUID, leaders: tuple[UUID, ...], deputies: tuple[UUID, ...]
    ) -> None: ...

    async def department_nodes(self) -> tuple[DepartmentNode, ...]: ...

    async def create_department(self, department: DepartmentNode) -> None: ...

    async def update_department(self, department: DepartmentNode) -> bool: ...

    async def department(self, department_id: UUID) -> DepartmentNode | None: ...

    async def audit(self, event: AuditEvent) -> None: ...


type DirectoryTransaction = Callable[[], AbstractAsyncContextManager[DirectoryRepository]]


class DepartmentTreeNode(DepartmentNode):
    @model_validator(mode="after")
    def validate_tree(self) -> Self:
        if any(child.parent_id != self.id for child in self.children):
            raise ValueError("Department child has an inconsistent parent")
        return self
