"""Admin use cases for platform users and enterprise departments."""

import asyncio
import hmac
import secrets
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv6Address
from uuid import UUID, uuid4

from app.modules.audit.application.recording import security_event
from app.modules.audit.domain.contracts import AuditAction, AuditResult, AuditSnapshot
from app.modules.audit.domain.recording import AuditContext
from app.modules.iam.domain.contracts import UserGender, UserStatus
from app.modules.iam.domain.directory import (
    CreateUserResult,
    DepartmentNode,
    DepartmentStatus,
    DirectoryRepository,
    DirectoryTransaction,
    UserDirectoryEntry,
    UserListResult,
)
from app.modules.iam.domain.rbac import AuthorizationDenied, RbacConflict
from app.modules.iam.domain.sessions import Application, AuthenticationDenied, AuthenticationUnavailable
from app.modules.policy.application.enforcement import Authority, PolicyEnforcer


@dataclass(frozen=True)
class DirectoryMutationContext:
    expected_version: str
    request_id: UUID
    trace_id: str
    csrf_token: str = field(repr=False)
    ip_address: IPv4Address | IPv6Address | None = field(default=None, repr=False)


class DirectoryService:
    def __init__(
        self,
        transactions: DirectoryTransaction,
        enforcer: PolicyEnforcer,
        hash_password: Callable[[str], str],
    ) -> None:
        self.transactions = transactions
        self.enforcer = enforcer
        self.hash_password = hash_password

    async def denied_mutation(self, context: DirectoryMutationContext) -> None:
        async with self.transactions() as repository:
            await repository.audit(
                security_event(
                    AuditContext(context.request_id, context.trace_id, context.ip_address),
                    AuditAction.LIFECYCLE_CHANGE,
                    AuditResult.DENIED,
                )
            )

    def _event(
        self,
        authority: Authority,
        context: DirectoryMutationContext,
        object_id: UUID | None,
        before: AuditSnapshot | None,
        after: AuditSnapshot | None,
    ):
        return security_event(
            AuditContext(context.request_id, context.trace_id, context.ip_address),
            AuditAction.LIFECYCLE_CHANGE,
            AuditResult.SUCCEEDED,
            actor_user_id=authority.session.user.id,
            roles=tuple(item.role for item in authority.roles),
            object_id=object_id,
            before=before,
            after=after,
        )

    @asynccontextmanager
    async def _write(
        self,
        token: str,
        context: DirectoryMutationContext,
        permission: str,
        object_id: UUID | None = None,
    ) -> AsyncGenerator[tuple[DirectoryRepository, Authority]]:
        failure: AuthenticationDenied | AuthorizationDenied | RbacConflict | None = None
        async with self.transactions() as repository:
            version = await repository.policy_version(write=True)
            authority: Authority | None = None
            try:
                authority = await self.enforcer.load(repository, "admin", token, version)
                async with repository.savepoint():
                    self.enforcer.require(authority, permission)
                    if not hmac.compare_digest(context.csrf_token, authority.session.csrf_token):
                        raise AuthorizationDenied()
                    if context.expected_version != version:
                        raise RbacConflict()
                    yield repository, authority
                    self.enforcer.require(authority, permission)
            except (AuthenticationDenied, AuthorizationDenied, RbacConflict) as error:
                failure = error
                await repository.audit(
                    security_event(
                        AuditContext(context.request_id, context.trace_id, context.ip_address),
                        AuditAction.LIFECYCLE_CHANGE,
                        AuditResult.FAILED if isinstance(error, RbacConflict) else AuditResult.DENIED,
                        actor_user_id=authority.session.user.id if authority else None,
                        roles=tuple(item.role for item in authority.roles) if authority else (),
                        object_id=object_id,
                    )
                )
        if failure is not None:
            raise failure

    async def list_users(
        self,
        token: str,
        *,
        page: int,
        page_size: int,
        search: str | None,
        status: UserStatus | None,
    ) -> UserListResult:
        async with self.transactions() as repository:
            authority = await self.enforcer.load(
                repository, "admin", token, await repository.policy_version(write=False)
            )
            self.enforcer.require(authority, "user.read")
            items, total = await repository.list_user_directory(
                offset=(page - 1) * page_size, limit=page_size, search=search, status=status
            )
            return UserListResult(items=items, total=total)

    async def create_user(
        self,
        token: str,
        context: DirectoryMutationContext,
        *,
        username: str,
        display_name: str,
        gender: UserGender | None,
        status: UserStatus,
        department_ids: tuple[UUID, ...],
    ) -> CreateUserResult:
        username = username.strip()
        display_name = display_name.strip()
        if not username or not display_name:
            raise RbacConflict()
        initial_password = secrets.token_urlsafe(18)
        user_id = uuid4()
        async with self._write(token, context, "user.manage", user_id) as (repository, authority):
            password_hash = await asyncio.to_thread(self.hash_password, initial_password)
            await repository.create_platform_user(
                user_id=user_id,
                identity_id=uuid4(),
                username=username,
                display_name=display_name,
                gender=gender,
                status=status,
                password_hash=password_hash,
                department_ids=department_ids,
            )
            user = await repository.user_directory(user_id)
            if user is None:
                raise AuthenticationUnavailable()
            await repository.audit(
                self._event(
                    authority,
                    context,
                    user_id,
                    AuditSnapshot(user_status=UserStatus.DISABLED, application_access=()),
                    AuditSnapshot(
                        user_status=status,
                        application_access=("chat",),
                        department_ids=department_ids,
                    ),
                )
            )
        return CreateUserResult(user=user, initial_password=initial_password)

    async def update_user(
        self,
        token: str,
        context: DirectoryMutationContext,
        user_id: UUID,
        *,
        display_name: str,
        gender: UserGender | None,
        status: UserStatus,
        department_ids: tuple[UUID, ...],
    ) -> UserDirectoryEntry:
        async with self._write(token, context, "user.manage", user_id) as (repository, authority):
            before = await repository.user_directory(user_id)
            if before is None:
                raise RbacConflict()
            active_admins = await repository.active_super_admins()
            if status is not UserStatus.ACTIVE and user_id in active_admins and len(active_admins) == 1:
                raise RbacConflict()
            if not await repository.update_directory_user(
                user_id=user_id,
                display_name=display_name.strip(),
                gender=gender,
                status=status,
                department_ids=department_ids,
            ):
                raise RbacConflict()
            after = await repository.user_directory(user_id)
            if after is None:
                raise RbacConflict()
            await repository.audit(
                self._event(
                    authority,
                    context,
                    user_id,
                    AuditSnapshot(
                        user_status=before.status,
                        application_access=before.applications,
                        department_ids=tuple(item.id for item in before.departments),
                    ),
                    AuditSnapshot(
                        user_status=after.status,
                        application_access=after.applications,
                        department_ids=tuple(item.id for item in after.departments),
                    ),
                )
            )
            return after

    async def update_applications(
        self,
        token: str,
        context: DirectoryMutationContext,
        user_id: UUID,
        applications: tuple[Application, ...],
    ) -> None:
        async with self._write(token, context, "user.manage", user_id) as (repository, authority):
            before = await repository.user_applications(user_id)
            if not before and await repository.user_directory(user_id) is None:
                raise RbacConflict()
            if "admin" not in applications and user_id in await repository.active_super_admins():
                admins = await repository.active_super_admins()
                if len(admins) == 1:
                    raise RbacConflict()
            await repository.set_user_applications(user_id, tuple(sorted(set(applications))))
            after = await repository.user_applications(user_id)
            await repository.audit(
                self._event(
                    authority,
                    context,
                    user_id,
                    AuditSnapshot(application_access=before),
                    AuditSnapshot(application_access=after),
                )
            )

    async def list_departments(self, token: str) -> tuple[DepartmentNode, ...]:
        async with self.transactions() as repository:
            authority = await self.enforcer.load(
                repository, "admin", token, await repository.policy_version(write=False)
            )
            self.enforcer.require(authority, "employee.read")
            flat = await repository.department_nodes()
            nodes = {item.id: item.model_copy(update={"children": ()}) for item in flat}
            children: dict[UUID | None, list[DepartmentNode]] = {}
            for item in flat:
                children.setdefault(item.parent_id, []).append(nodes[item.id])
            visiting: set[UUID] = set()

            def build(item: DepartmentNode) -> DepartmentNode:
                if item.id in visiting:
                    raise RbacConflict()
                visiting.add(item.id)
                result = item.model_copy(
                    update={"children": tuple(build(child) for child in children.get(item.id, []))}
                )
                visiting.remove(item.id)
                return result

            return tuple(build(item) for item in children.get(None, []))

    async def get_department(self, token: str, department_id: UUID) -> DepartmentNode:
        async with self.transactions() as repository:
            authority = await self.enforcer.load(
                repository, "admin", token, await repository.policy_version(write=False)
            )
            self.enforcer.require(authority, "employee.read")
            department = await repository.department(department_id)
            if department is None:
                raise RbacConflict()
            return department

    async def create_department(
        self,
        token: str,
        context: DirectoryMutationContext,
        department: DepartmentNode,
    ) -> DepartmentNode:
        async with self._write(token, context, "employee.manage", department.id) as (repository, authority):
            if department.parent_id is not None:
                parent = await repository.department(department.parent_id)
                if parent is None or parent.status is not DepartmentStatus.ACTIVE:
                    raise RbacConflict()
            await repository.create_department(department)
            await repository.replace_department_leads(department.id, department.leader_ids, department.deputy_ids)
            await repository.audit(
                self._event(
                    authority,
                    context,
                    department.id,
                    AuditSnapshot(enabled=False, department_name=department.name),
                    AuditSnapshot(
                        enabled=department.status is DepartmentStatus.ACTIVE,
                        department_name=department.name,
                        parent_department_id=department.parent_id,
                        department_leader_ids=department.leader_ids,
                        department_deputy_ids=department.deputy_ids,
                    ),
                )
            )
            return (await repository.department(department.id)) or department

    async def update_department(
        self,
        token: str,
        context: DirectoryMutationContext,
        department: DepartmentNode,
    ) -> DepartmentNode:
        async with self._write(token, context, "employee.manage", department.id) as (repository, authority):
            before = await repository.department(department.id)
            if before is None or not await repository.update_department(department):
                raise RbacConflict()
            after = await repository.department(department.id)
            if after is None:
                raise RbacConflict()
            await repository.audit(
                self._event(
                    authority,
                    context,
                    department.id,
                    AuditSnapshot(
                        enabled=before.status is DepartmentStatus.ACTIVE,
                        department_name=before.name,
                        parent_department_id=before.parent_id,
                        department_leader_ids=before.leader_ids,
                        department_deputy_ids=before.deputy_ids,
                    ),
                    AuditSnapshot(
                        enabled=after.status is DepartmentStatus.ACTIVE,
                        department_name=after.name,
                        parent_department_id=after.parent_id,
                        department_leader_ids=after.leader_ids,
                        department_deputy_ids=after.deputy_ids,
                    ),
                )
            )
            return after
