"""Transactional IAM/Policy database bridge; no HTTP layer accesses these tables."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from uuid import UUID

from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation

from app.adapters.iam_repository import PostgresAuthRepository
from app.modules.iam.domain.contracts import Permission, Role, SubjectBinding, User, UserGender, UserStatus
from app.modules.iam.domain.directory import (
    DepartmentNode,
    DepartmentStatus,
    UserDirectoryEntry,
)
from app.modules.iam.domain.identity_providers import PLATFORM_ISSUER, PLATFORM_PROVIDER_KEY
from app.modules.iam.domain.rbac import RbacConflict, RoleDetails
from app.modules.iam.domain.sessions import Application
from app.modules.policy.domain.contracts import ResourceGrant


class PostgresRbacRepository(PostgresAuthRepository):
    @asynccontextmanager
    async def savepoint(self) -> AsyncGenerator[None]:
        try:
            async with self.connection.transaction():
                yield
        except (CheckViolation, ForeignKeyViolation, UniqueViolation) as error:
            raise RbacConflict() from error

    async def policy_version(self, *, write: bool) -> str:
        cursor = await self.connection.execute(
            "SELECT version FROM policy_state WHERE singleton FOR UPDATE"
            if write
            else "SELECT version FROM policy_state WHERE singleton FOR SHARE"
        )
        row = await cursor.fetchone()
        if row is None:
            raise RuntimeError("Current policy state is unavailable")
        return f"rbac-v1:{row[0]}"

    async def roles(self, user_id: UUID | None = None) -> tuple[RoleDetails, ...]:
        cursor = await self.connection.execute(
            "SELECT to_jsonb(r)-'created_at'-'updated_at'-'deleted_at', "
            "COALESCE(array_agg(DISTINCT p.code) FILTER (WHERE p.code IS NOT NULL),'{}') "
            "FROM roles r LEFT JOIN role_permissions rp ON rp.role_id=r.id LEFT JOIN permissions p ON p.id=rp.permission_id "
            "WHERE r.deleted_at IS NULL AND (%s::uuid IS NULL OR EXISTS(SELECT 1 FROM user_roles ur WHERE ur.role_id=r.id AND ur.user_id=%s)) "
            "GROUP BY r.id ORDER BY r.code",
            (user_id, user_id),
        )
        return tuple(
            RoleDetails(Role.model_validate(row[0]), frozenset(str(code) for code in row[1]))
            for row in await cursor.fetchall()
        )

    async def permissions(self) -> tuple[Permission, ...]:
        cursor = await self.connection.execute(
            "SELECT to_jsonb(p)-'created_at'-'updated_at' FROM permissions p ORDER BY code"
        )
        return tuple(Permission.model_validate(row[0]) for row in await cursor.fetchall())

    async def bindings(self, user_id: UUID) -> tuple[SubjectBinding, ...]:
        cursor = await self.connection.execute(
            "SELECT to_jsonb(b)-'created_at' FROM subject_bindings b WHERE user_id=%s", (user_id,)
        )
        return tuple(SubjectBinding.model_validate(row[0]) for row in await cursor.fetchall())

    async def department_ids(self, user_id: UUID) -> frozenset[UUID]:
        cursor = await self.connection.execute(
            "SELECT dm.department_id FROM department_memberships dm "
            "JOIN departments d ON d.id=dm.department_id "
            "WHERE dm.user_id=%s AND d.status='ACTIVE' AND d.deleted_at IS NULL",
            (user_id,),
        )
        return frozenset(UUID(str(row[0])) for row in await cursor.fetchall())

    async def department_lead_ids(self, user_id: UUID) -> frozenset[UUID]:
        cursor = await self.connection.execute(
            "SELECT dm.department_id FROM department_memberships dm "
            "JOIN departments d ON d.id=dm.department_id "
            "WHERE dm.user_id=%s AND dm.duty IN ('LEAD','DEPUTY') "
            "AND d.status='ACTIVE' AND d.deleted_at IS NULL",
            (user_id,),
        )
        return frozenset(UUID(str(row[0])) for row in await cursor.fetchall())

    async def grants(
        self,
        application: Application,
        user_id: UUID,
        roles: tuple[RoleDetails, ...],
        bindings: tuple[SubjectBinding, ...],
    ) -> tuple[ResourceGrant, ...]:
        cursor = await self.connection.execute(
            "SELECT jsonb_build_object('id',g.id,'kb_id',g.kb_id,'principal_type',g.principal_type,'principal_id',g.principal_id,'permission',g.permission) "
            "FROM kb_resource_grants g WHERE purpose=%s AND ((principal_type='USER' AND principal_id=%s) "
            "OR (principal_type='ROLE' AND principal_id=ANY(%s::uuid[])) "
            "OR (principal_type='DEPARTMENT' AND principal_id IN (SELECT dm.department_id FROM department_memberships dm "
            "JOIN departments d ON d.id=dm.department_id WHERE dm.user_id=%s AND d.status='ACTIVE' AND d.deleted_at IS NULL)) "
            "OR EXISTS(SELECT 1 FROM subject_bindings b "
            "WHERE b.principal_type=g.principal_type AND b.principal_id=g.principal_id AND b.user_id=%s)) ORDER BY g.id",
            (application, user_id, [item.role.id for item in roles], user_id, user_id),
        )
        return tuple(ResourceGrant.model_validate(row[0]) for row in await cursor.fetchall())

    async def all_grants(self, kb_id: UUID) -> tuple[tuple[Application, ResourceGrant], ...]:
        cursor = await self.connection.execute(
            "SELECT jsonb_build_object('id',g.id,'kb_id',g.kb_id,'principal_type',g.principal_type,'principal_id',g.principal_id,'permission',g.permission),purpose "
            "FROM kb_resource_grants g WHERE kb_id=%s ORDER BY id",
            (kb_id,),
        )
        # The database restricts purposes to the same closed application vocabulary.
        return tuple(
            ("chat" if row[1] == "chat" else "admin", ResourceGrant.model_validate(row[0]))
            for row in await cursor.fetchall()
        )

    async def all_knowledge_base_ids(self) -> tuple[UUID, ...]:
        cursor = await self.connection.execute("SELECT id FROM knowledge_bases WHERE deleted_at IS NULL ORDER BY id")
        return tuple(UUID(str(row[0])) for row in await cursor.fetchall())

    async def knowledge_base_exists(self, kb_id: UUID) -> bool:
        cursor = await self.connection.execute(
            "SELECT 1 FROM knowledge_bases WHERE id=%s AND deleted_at IS NULL", (kb_id,)
        )
        return await cursor.fetchone() is not None

    async def create_role(self, role: Role, permissions: frozenset[str]) -> None:
        await self.connection.execute(
            "INSERT INTO roles(id,code,name,is_system,protected) VALUES(%s,%s,%s,false,false)",
            (role.id, role.code, role.name),
        )
        await self._insert_permissions(role.id, permissions)

    async def _insert_permissions(self, role_id: UUID, permissions: frozenset[str]) -> None:
        await self.connection.execute(
            "INSERT INTO role_permissions(role_id,permission_id) SELECT %s,id FROM permissions WHERE code=ANY(%s::text[])",
            (role_id, list(permissions)),
        )

    async def update_role(self, role_id: UUID, name: str, permissions: frozenset[str]) -> None:
        await self.connection.execute(
            "UPDATE roles SET name=%s WHERE id=%s AND NOT protected AND deleted_at IS NULL", (name, role_id)
        )
        await self.connection.execute("DELETE FROM role_permissions WHERE role_id=%s", (role_id,))
        await self._insert_permissions(role_id, permissions)

    async def delete_role(self, role_id: UUID) -> None:
        await self.connection.execute(
            "UPDATE roles SET deleted_at=CURRENT_TIMESTAMP WHERE id=%s AND NOT protected", (role_id,)
        )

    async def user(self, user_id: UUID) -> User | None:
        cursor = await self.connection.execute(
            "SELECT to_jsonb(u)-'deleted_at' FROM users u WHERE id=%s AND deleted_at IS NULL", (user_id,)
        )
        row = await cursor.fetchone()
        return User.model_validate(row[0]) if row else None

    async def department_is_active(self, department_id: UUID) -> bool:
        cursor = await self.connection.execute(
            "SELECT 1 FROM departments WHERE id=%s AND status='ACTIVE' AND deleted_at IS NULL",
            (department_id,),
        )
        return await cursor.fetchone() is not None

    async def list_user_directory(
        self, *, offset: int, limit: int, search: str | None, status: UserStatus | None
    ) -> tuple[tuple[UserDirectoryEntry, ...], int]:
        predicate = "u.deleted_at IS NULL AND i.deleted_at IS NULL AND c.identity_id IS NOT NULL"
        parameters: list[object] = []
        if search:
            predicate += " AND (u.display_name ILIKE %s OR c.username ILIKE %s)"
            parameters.extend((f"%{search}%", f"%{search}%"))
        if status is not None:
            predicate += " AND u.status=%s"
            parameters.append(status.value)
        count_cursor = await self.connection.execute(
            "SELECT count(*) FROM users u JOIN identities i ON i.user_id=u.id "
            "JOIN platform_password_credentials c ON c.identity_id=i.id WHERE " + predicate,
            tuple(parameters),
        )
        count_row = await count_cursor.fetchone()
        if count_row is None:
            raise RbacConflict()
        total = int(count_row[0])
        cursor = await self.connection.execute(
            "SELECT jsonb_build_object('schema_version','1.0','id',u.id,'username',c.username,"
            "'display_name',u.display_name,'gender',u.gender,'status',u.status,'created_at',u.created_at,"
            "'departments',COALESCE((SELECT jsonb_agg(jsonb_build_object('schema_version','1.0','id',d.id,'name',d.name) ORDER BY d.name) "
            "FROM department_memberships dm JOIN departments d ON d.id=dm.department_id "
            "WHERE dm.user_id=u.id AND d.deleted_at IS NULL),'[]'::jsonb),"
            "'applications',COALESCE((SELECT jsonb_agg(da.application ORDER BY da.application) "
            "FROM identity_applications da WHERE da.identity_id=i.id),'[]'::jsonb),"
            "'role_ids',COALESCE((SELECT jsonb_agg(ur.role_id ORDER BY r.name) FROM user_roles ur "
            "JOIN roles r ON r.id=ur.role_id WHERE ur.user_id=u.id AND r.deleted_at IS NULL),'[]'::jsonb),"
            "'role_names',COALESCE((SELECT jsonb_agg(r.name ORDER BY r.name) FROM user_roles ur "
            "JOIN roles r ON r.id=ur.role_id WHERE ur.user_id=u.id AND r.deleted_at IS NULL),'[]'::jsonb)) "
            "FROM users u JOIN identities i ON i.user_id=u.id JOIN platform_password_credentials c ON c.identity_id=i.id "
            "WHERE " + predicate + " ORDER BY u.created_at DESC,u.id LIMIT %s OFFSET %s",
            (*parameters, limit, offset),
        )
        items = tuple(UserDirectoryEntry.model_validate(row[0]) for row in await cursor.fetchall())
        return items, total

    async def user_directory(self, user_id: UUID) -> UserDirectoryEntry | None:
        cursor = await self.connection.execute(
            "SELECT jsonb_build_object('schema_version','1.0','id',u.id,'username',c.username,"
            "'display_name',u.display_name,'gender',u.gender,'status',u.status,'created_at',u.created_at,"
            "'departments',COALESCE((SELECT jsonb_agg(jsonb_build_object('schema_version','1.0','id',d.id,'name',d.name) ORDER BY d.name) "
            "FROM department_memberships dm JOIN departments d ON d.id=dm.department_id "
            "WHERE dm.user_id=u.id AND d.deleted_at IS NULL),'[]'::jsonb),"
            "'applications',COALESCE((SELECT jsonb_agg(da.application ORDER BY da.application) "
            "FROM identity_applications da WHERE da.identity_id=i.id),'[]'::jsonb),"
            "'role_ids',COALESCE((SELECT jsonb_agg(ur.role_id ORDER BY r.name) FROM user_roles ur "
            "JOIN roles r ON r.id=ur.role_id WHERE ur.user_id=u.id AND r.deleted_at IS NULL),'[]'::jsonb),"
            "'role_names',COALESCE((SELECT jsonb_agg(r.name ORDER BY r.name) FROM user_roles ur "
            "JOIN roles r ON r.id=ur.role_id WHERE ur.user_id=u.id AND r.deleted_at IS NULL),'[]'::jsonb)) "
            "FROM users u JOIN identities i ON i.user_id=u.id JOIN platform_password_credentials c ON c.identity_id=i.id "
            "WHERE u.id=%s AND u.deleted_at IS NULL AND i.deleted_at IS NULL",
            (user_id,),
        )
        row = await cursor.fetchone()
        return UserDirectoryEntry.model_validate(row[0]) if row else None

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
    ) -> None:
        try:
            await self.connection.execute(
                "INSERT INTO users(id,display_name,gender,status) VALUES(%s,%s,%s,%s)",
                (user_id, display_name, gender.value if gender else None, status.value),
            )
            await self.connection.execute(
                "INSERT INTO identities(id,user_id,provider_key,issuer,subject,status) VALUES(%s,%s,%s,%s,%s,'ACTIVE')",
                (identity_id, user_id, PLATFORM_PROVIDER_KEY, PLATFORM_ISSUER, str(user_id)),
            )
            await self.connection.execute(
                "INSERT INTO platform_password_credentials(identity_id,username,password_hash) VALUES(%s,%s,%s)",
                (identity_id, username, password_hash),
            )
            await self.connection.execute(
                "INSERT INTO identity_applications(identity_id,application) VALUES(%s,'chat')", (identity_id,)
            )
            await self.connection.execute(
                "INSERT INTO department_memberships(department_id,user_id,duty) "
                "SELECT d.id,%s,'MEMBER' FROM departments d WHERE d.id=ANY(%s::uuid[]) "
                "AND d.status='ACTIVE' AND d.deleted_at IS NULL "
                "ON CONFLICT(department_id,user_id) DO NOTHING",
                (user_id, list(department_ids)),
            )
            check = await self.connection.execute(
                "SELECT count(DISTINCT id) FROM departments WHERE id=ANY(%s::uuid[]) AND status='ACTIVE' AND deleted_at IS NULL",
                (list(department_ids),),
            )
            check_row = await check.fetchone()
            if check_row is None or int(check_row[0]) != len(set(department_ids)):
                raise RbacConflict()
        except UniqueViolation as error:
            raise RbacConflict() from error

    async def update_directory_user(
        self,
        *,
        user_id: UUID,
        display_name: str,
        gender: UserGender | None,
        status: UserStatus,
        department_ids: tuple[UUID, ...],
    ) -> bool:
        cursor = await self.connection.execute(
            "UPDATE users SET display_name=%s,gender=%s,status=%s WHERE id=%s AND deleted_at IS NULL RETURNING id",
            (display_name, gender.value if gender else None, status.value, user_id),
        )
        if await cursor.fetchone() is None:
            return False
        await self.connection.execute(
            "DELETE FROM department_memberships WHERE user_id=%s AND duty='MEMBER'", (user_id,)
        )
        await self.connection.execute(
            "INSERT INTO department_memberships(department_id,user_id,duty) "
            "SELECT d.id,%s,'MEMBER' FROM departments d WHERE d.id=ANY(%s::uuid[]) "
            "AND d.status='ACTIVE' AND d.deleted_at IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM department_memberships dm WHERE dm.department_id=d.id "
            "AND dm.user_id=%s AND dm.duty IN ('LEAD','DEPUTY')) ON CONFLICT DO NOTHING",
            (user_id, list(department_ids), user_id),
        )
        check = await self.connection.execute(
            "SELECT count(DISTINCT id) FROM departments WHERE id=ANY(%s::uuid[]) AND status='ACTIVE' AND deleted_at IS NULL",
            (list(department_ids),),
        )
        check_row = await check.fetchone()
        if check_row is None or int(check_row[0]) != len(set(department_ids)):
            raise RbacConflict()
        return True

    async def user_applications(self, user_id: UUID) -> tuple[Application, ...]:
        cursor = await self.connection.execute(
            "SELECT a.application FROM identities i JOIN platform_password_credentials c ON c.identity_id=i.id "
            "LEFT JOIN identity_applications a ON a.identity_id=i.id WHERE i.user_id=%s "
            "AND i.provider_key=%s AND i.issuer=%s AND i.deleted_at IS NULL ORDER BY a.application",
            (user_id, PLATFORM_PROVIDER_KEY, PLATFORM_ISSUER),
        )
        return tuple("chat" if row[0] == "chat" else "admin" for row in await cursor.fetchall() if row[0] is not None)

    async def set_user_applications(self, user_id: UUID, applications: tuple[Application, ...]) -> None:
        cursor = await self.connection.execute(
            "SELECT i.id FROM identities i JOIN platform_password_credentials c ON c.identity_id=i.id "
            "WHERE i.user_id=%s AND i.provider_key=%s AND i.issuer=%s AND i.deleted_at IS NULL FOR UPDATE",
            (user_id, PLATFORM_PROVIDER_KEY, PLATFORM_ISSUER),
        )
        row = await cursor.fetchone()
        if row is None:
            raise RbacConflict()
        identity_id = UUID(str(row[0]))
        await self.connection.execute("DELETE FROM identity_applications WHERE identity_id=%s", (identity_id,))
        if applications:
            await self.connection.execute(
                "INSERT INTO identity_applications(identity_id,application) SELECT %s,unnest(%s::text[])",
                (identity_id, list(applications)),
            )

    async def replace_department_leads(
        self, department_id: UUID, leaders: tuple[UUID, ...], deputies: tuple[UUID, ...]
    ) -> None:
        if set(leaders) & set(deputies):
            raise RbacConflict()
        target_ids = tuple(dict.fromkeys((*leaders, *deputies)))
        if target_ids:
            cursor = await self.connection.execute(
                "SELECT count(DISTINCT id) FROM users WHERE id=ANY(%s::uuid[]) AND status='ACTIVE' AND deleted_at IS NULL",
                (list(target_ids),),
            )
            target_row = await cursor.fetchone()
            if target_row is None or int(target_row[0]) != len(target_ids):
                raise RbacConflict()
        await self.connection.execute(
            "UPDATE department_memberships SET duty='MEMBER' WHERE department_id=%s AND duty IN ('LEAD','DEPUTY')",
            (department_id,),
        )
        for user_id in leaders:
            await self.connection.execute(
                "INSERT INTO department_memberships(department_id,user_id,duty) VALUES(%s,%s,'LEAD') "
                "ON CONFLICT(department_id,user_id) DO UPDATE SET duty='LEAD'",
                (department_id, user_id),
            )
        for user_id in deputies:
            await self.connection.execute(
                "INSERT INTO department_memberships(department_id,user_id,duty) VALUES(%s,%s,'DEPUTY') "
                "ON CONFLICT(department_id,user_id) DO UPDATE SET duty='DEPUTY'",
                (department_id, user_id),
            )

    async def department_nodes(self) -> tuple[DepartmentNode, ...]:
        cursor = await self.connection.execute(
            "SELECT jsonb_build_object('schema_version','1.0','id',d.id,'name',d.name,'parent_id',d.parent_id,"
            "'description',d.description,'status',d.status,'created_at',d.created_at,'member_count',"
            "(SELECT count(*) FROM department_memberships dm JOIN users u ON u.id=dm.user_id "
            "WHERE dm.department_id=d.id AND u.status='ACTIVE' AND u.deleted_at IS NULL),"
            "'leader_names',COALESCE((SELECT jsonb_agg(u.display_name ORDER BY u.display_name) "
            "FROM department_memberships dm JOIN users u ON u.id=dm.user_id WHERE dm.department_id=d.id AND dm.duty='LEAD'), '[]'::jsonb),"
            "'deputy_names',COALESCE((SELECT jsonb_agg(u.display_name ORDER BY u.display_name) "
            "FROM department_memberships dm JOIN users u ON u.id=dm.user_id WHERE dm.department_id=d.id AND dm.duty='DEPUTY'), '[]'::jsonb),"
            "'leader_ids',COALESCE((SELECT jsonb_agg(u.id ORDER BY u.display_name) FROM department_memberships dm "
            "JOIN users u ON u.id=dm.user_id WHERE dm.department_id=d.id AND dm.duty='LEAD'), '[]'::jsonb),"
            "'deputy_ids',COALESCE((SELECT jsonb_agg(u.id ORDER BY u.display_name) FROM department_memberships dm "
            "JOIN users u ON u.id=dm.user_id WHERE dm.department_id=d.id AND dm.duty='DEPUTY'), '[]'::jsonb),"
            "'children','[]'::jsonb) FROM departments d WHERE d.deleted_at IS NULL ORDER BY d.name,d.id"
        )
        return tuple(DepartmentNode.model_validate(row[0]) for row in await cursor.fetchall())

    async def create_department(self, department: DepartmentNode) -> None:
        try:
            await self.connection.execute(
                "INSERT INTO departments(id,name,parent_id,description,status) VALUES(%s,%s,%s,%s,%s)",
                (department.id, department.name, department.parent_id, department.description, department.status.value),
            )
        except UniqueViolation as error:
            raise RbacConflict() from error

    async def update_department(self, department: DepartmentNode) -> bool:
        if department.parent_id == department.id:
            raise RbacConflict()
        if department.parent_id is not None:
            cursor = await self.connection.execute(
                "WITH RECURSIVE descendants(id) AS (SELECT id FROM departments WHERE parent_id=%s AND deleted_at IS NULL "
                "UNION ALL SELECT d.id FROM departments d JOIN descendants x ON d.parent_id=x.id WHERE d.deleted_at IS NULL) "
                "SELECT EXISTS(SELECT 1 FROM descendants WHERE id=%s)",
                (department.id, department.parent_id),
            )
            descendant_row = await cursor.fetchone()
            if descendant_row is None or bool(descendant_row[0]):
                raise RbacConflict()
        if department.status is DepartmentStatus.DISABLED:
            cursor = await self.connection.execute(
                "SELECT EXISTS(SELECT 1 FROM department_memberships dm JOIN users u ON u.id=dm.user_id "
                "WHERE dm.department_id=%s AND u.status='ACTIVE' AND u.deleted_at IS NULL) OR "
                "EXISTS(SELECT 1 FROM departments child WHERE child.parent_id=%s "
                "AND child.status='ACTIVE' AND child.deleted_at IS NULL)",
                (department.id, department.id),
            )
            occupancy_row = await cursor.fetchone()
            if occupancy_row is None or bool(occupancy_row[0]):
                raise RbacConflict()
        try:
            cursor = await self.connection.execute(
                "UPDATE departments SET name=%s,parent_id=%s,description=%s,status=%s "
                "WHERE id=%s AND deleted_at IS NULL RETURNING id",
                (department.name, department.parent_id, department.description, department.status.value, department.id),
            )
        except UniqueViolation as error:
            raise RbacConflict() from error
        if await cursor.fetchone() is None:
            return False
        await self.replace_department_leads(department.id, department.leader_ids, department.deputy_ids)
        return True

    async def department(self, department_id: UUID) -> DepartmentNode | None:
        return next((item for item in await self.department_nodes() if item.id == department_id), None)

    async def replace_user_roles(self, user_id: UUID, role_ids: tuple[UUID, ...]) -> None:
        await self.connection.execute("DELETE FROM user_roles WHERE user_id=%s", (user_id,))
        await self.connection.execute(
            "INSERT INTO user_roles(user_id,role_id) SELECT %s,id FROM roles WHERE id=ANY(%s::uuid[])",
            (user_id, list(role_ids)),
        )

    async def active_super_admins(self) -> frozenset[UUID]:
        cursor = await self.connection.execute(
            "SELECT DISTINCT u.id FROM users u JOIN user_roles ur ON ur.user_id=u.id JOIN roles r ON r.id=ur.role_id "
            "WHERE u.status='ACTIVE' AND u.deleted_at IS NULL AND r.code='SUPER_ADMIN' AND r.deleted_at IS NULL "
            "AND EXISTS(SELECT 1 FROM identities i JOIN identity_applications a ON a.identity_id=i.id "
            "WHERE i.user_id=u.id AND i.status='ACTIVE' AND i.deleted_at IS NULL AND a.application='admin')"
        )
        return frozenset(UUID(str(row[0])) for row in await cursor.fetchall())

    async def put_grant(self, application: Application, grant: ResourceGrant) -> None:
        await self.connection.execute(
            "INSERT INTO kb_resource_grants(id,kb_id,purpose,principal_type,principal_id,permission) VALUES(%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT(kb_id,purpose,principal_type,principal_id) DO UPDATE SET permission=EXCLUDED.permission",
            (
                grant.id,
                grant.kb_id,
                application,
                grant.principal_type.value,
                grant.principal_id,
                grant.permission.value,
            ),
        )

    async def delete_grant(self, kb_id: UUID, grant_id: UUID) -> bool:
        cursor = await self.connection.execute(
            "DELETE FROM kb_resource_grants WHERE id=%s AND kb_id=%s RETURNING id", (grant_id, kb_id)
        )
        return await cursor.fetchone() is not None
