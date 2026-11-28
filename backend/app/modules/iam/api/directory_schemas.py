"""HTTP DTOs for protected user and department administration."""

from uuid import UUID

from pydantic import Field, model_validator

from app.api.schemas.common import HttpContract, PageResponse
from app.modules.iam.api.rbac_schemas import ConfirmedMutation
from app.modules.iam.domain.contracts import UserGender, UserStatus
from app.modules.iam.domain.directory import DepartmentNode, DepartmentStatus, UserDirectoryEntry
from app.modules.iam.domain.sessions import Application


class UserDirectoryPage(PageResponse[UserDirectoryEntry]):
    pass


class DepartmentDirectory(HttpContract):
    items: tuple[DepartmentNode, ...]
    total: int = Field(ge=0)


class CreateDirectoryUser(ConfirmedMutation):
    username: str = Field(min_length=1, max_length=128, pattern=r"\S")
    display_name: str = Field(min_length=1, max_length=128, pattern=r"\S")
    gender: UserGender | None = None
    status: UserStatus = UserStatus.ACTIVE
    department_ids: tuple[UUID, ...] = Field(default=(), max_length=100)


class CreatedDirectoryUser(HttpContract):
    user: UserDirectoryEntry
    initial_password: str = Field(repr=False)


class UpdateDirectoryUser(ConfirmedMutation):
    display_name: str = Field(min_length=1, max_length=128, pattern=r"\S")
    gender: UserGender | None = None
    status: UserStatus
    department_ids: tuple[UUID, ...] = Field(max_length=100)


class UpdateApplications(ConfirmedMutation):
    applications: tuple[Application, ...] = Field(max_length=2)

    @model_validator(mode="after")
    def unique_applications(self) -> "UpdateApplications":
        if len(set(self.applications)) != len(self.applications):
            raise ValueError("Application access entries must be unique")
        return self


class CreateDirectoryDepartment(ConfirmedMutation):
    name: str = Field(min_length=1, max_length=128, pattern=r"\S")
    parent_id: UUID | None = None
    description: str = Field(default="", max_length=500)
    status: DepartmentStatus = DepartmentStatus.ACTIVE
    leader_ids: tuple[UUID, ...] = Field(default=(), max_length=100)
    deputy_ids: tuple[UUID, ...] = Field(default=(), max_length=100)

    @model_validator(mode="after")
    def disjoint_leaders(self) -> "CreateDirectoryDepartment":
        if set(self.leader_ids) & set(self.deputy_ids):
            raise ValueError("A user cannot be both leader and deputy for one department")
        return self


class UpdateDirectoryDepartment(CreateDirectoryDepartment):
    pass
