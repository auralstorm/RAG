"""Protected HTTP routes for platform user and department administration."""

from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime
from typing import Annotated, TypeVar
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.api.audit_context import audit_context
from app.api.schemas.common import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.modules.iam.api.directory_schemas import (
    CreatedDirectoryUser,
    CreateDirectoryDepartment,
    CreateDirectoryUser,
    DepartmentDirectory,
    UpdateApplications,
    UpdateDirectoryDepartment,
    UpdateDirectoryUser,
    UserDirectoryPage,
)
from app.modules.iam.api.rbac_schemas import ConfirmedMutation
from app.modules.iam.api.security import guard_origin
from app.modules.iam.application.directory import DirectoryMutationContext, DirectoryService
from app.modules.iam.domain.contracts import UserStatus
from app.modules.iam.domain.directory import DepartmentNode, DepartmentStatus
from app.modules.iam.domain.rbac import AuthorizationDenied, RbacConflict
from app.modules.iam.domain.sessions import Application, AuthenticationDenied, AuthenticationUnavailable

ResultT = TypeVar("ResultT")


def create_directory_router(service: DirectoryService | None, origins: Mapping[Application, list[str]]) -> APIRouter:
    router = APIRouter(prefix="/api/v1/admin", tags=["user-directory"])

    def current_service() -> DirectoryService:
        if service is None:
            raise HTTPException(503)
        return service

    def access_token(request: Request) -> str:
        guard_origin(request, "admin", origins)
        return request.cookies.get("er_admin_access", "")

    def context(request: Request, payload: ConfirmedMutation) -> DirectoryMutationContext:
        correlated = audit_context(request)
        return DirectoryMutationContext(
            payload.expected_policy_version,
            correlated.request_id,
            correlated.trace_id,
            request.headers.get("X-CSRF-Token", ""),
            correlated.ip_address,
        )

    async def invoke(operation: Callable[[], Awaitable[ResultT]], response: Response) -> ResultT:
        response.headers["Cache-Control"] = "no-store"
        try:
            return await operation()
        except AuthenticationDenied as error:
            raise HTTPException(401) from error
        except AuthorizationDenied as error:
            raise HTTPException(403) from error
        except RbacConflict as error:
            raise HTTPException(409) from error
        except AuthenticationUnavailable as error:
            raise HTTPException(503) from error

    async def mutate(
        request: Request,
        payload: ConfirmedMutation,
        response: Response,
        operation: Callable[[str], Awaitable[ResultT]],
    ) -> ResultT:
        async def execute() -> ResultT:
            try:
                guard_origin(request, "admin", origins, mutation=True)
            except HTTPException:
                if service is not None:
                    correlated = audit_context(request)
                    await current_service().denied_mutation(
                        DirectoryMutationContext(
                            payload.expected_policy_version,
                            correlated.request_id,
                            correlated.trace_id,
                            request.headers.get("X-CSRF-Token", ""),
                            correlated.ip_address,
                        )
                    )
                raise
            return await operation(request.cookies.get("er_admin_access", ""))

        return await invoke(execute, response)

    @router.get("/users", response_model=UserDirectoryPage)
    async def users(
        request: Request,
        response: Response,
        page_number: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
        search: Annotated[str | None, Query(max_length=128)] = None,
        status: UserStatus | None = None,
    ) -> UserDirectoryPage:
        result = await invoke(
            lambda: current_service().list_users(
                access_token(request),
                page=page_number,
                page_size=page_size,
                search=search.strip() if search and search.strip() else None,
                status=status,
            ),
            response,
        )
        return UserDirectoryPage(items=list(result.items), total=result.total, page=page_number, page_size=page_size)

    @router.post("/users", response_model=CreatedDirectoryUser, status_code=201)
    async def create_user(payload: CreateDirectoryUser, request: Request, response: Response) -> CreatedDirectoryUser:
        result = await mutate(
            request,
            payload,
            response,
            lambda token: current_service().create_user(
                token,
                context(request, payload),
                username=payload.username,
                display_name=payload.display_name,
                gender=payload.gender,
                status=payload.status,
                department_ids=payload.department_ids,
            ),
        )
        return CreatedDirectoryUser(user=result.user, initial_password=result.initial_password)

    @router.patch("/users/{user_id}")
    async def update_user(user_id: UUID, payload: UpdateDirectoryUser, request: Request, response: Response):
        return await mutate(
            request,
            payload,
            response,
            lambda token: current_service().update_user(
                token,
                context(request, payload),
                user_id,
                display_name=payload.display_name,
                gender=payload.gender,
                status=payload.status,
                department_ids=payload.department_ids,
            ),
        )

    @router.put("/users/{user_id}/applications", status_code=204)
    async def update_applications(
        user_id: UUID, payload: UpdateApplications, request: Request, response: Response
    ) -> Response:
        await mutate(
            request,
            payload,
            response,
            lambda token: current_service().update_applications(
                token, context(request, payload), user_id, payload.applications
            ),
        )
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @router.get("/departments", response_model=DepartmentDirectory)
    async def departments(request: Request, response: Response) -> DepartmentDirectory:
        items = await invoke(lambda: current_service().list_departments(access_token(request)), response)
        return DepartmentDirectory(items=items, total=len(items))

    @router.post("/departments", response_model=DepartmentNode, status_code=201)
    async def create_department(
        payload: CreateDirectoryDepartment, request: Request, response: Response
    ) -> DepartmentNode:
        now = datetime.now(UTC)
        department = DepartmentNode(
            id=uuid4(),
            name=payload.name.strip(),
            parent_id=payload.parent_id,
            description=payload.description,
            status=payload.status,
            leader_ids=payload.leader_ids,
            deputy_ids=payload.deputy_ids,
            member_count=0,
            created_at=now,
        )
        return await mutate(
            request,
            payload,
            response,
            lambda token: current_service().create_department(token, context(request, payload), department),
        )

    @router.patch("/departments/{department_id}", response_model=DepartmentNode)
    async def update_department(
        department_id: UUID,
        payload: UpdateDirectoryDepartment,
        request: Request,
        response: Response,
    ) -> DepartmentNode:
        before = await invoke(lambda: current_service().get_department(access_token(request), department_id), response)
        department = before.model_copy(
            update={
                "name": payload.name.strip(),
                "parent_id": payload.parent_id,
                "description": payload.description,
                "status": DepartmentStatus(payload.status),
                "leader_ids": payload.leader_ids,
                "deputy_ids": payload.deputy_ids,
            }
        )
        return await mutate(
            request,
            payload,
            response,
            lambda token: current_service().update_department(token, context(request, payload), department),
        )

    return router
