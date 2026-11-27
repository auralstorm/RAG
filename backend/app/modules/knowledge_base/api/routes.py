"""Admin Knowledge Base API with current policy and resource checks."""

from collections.abc import Awaitable, Callable, Mapping
from typing import Annotated, TypeVar
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.api.audit_context import audit_context
from app.modules.iam.api.security import guard_origin
from app.modules.iam.domain.rbac import AuthorizationDenied, RbacConflict
from app.modules.iam.domain.sessions import Application, AuthenticationDenied, AuthenticationUnavailable
from app.modules.knowledge_base.api.schemas import (
    CreateKnowledgeBase,
    DeleteKnowledgeBase,
    EmbeddingModelOption,
    EmbeddingModelOptionsResponse,
    KnowledgeBaseAdminView,
    KnowledgeBasePageResponse,
    KnowledgeBaseQuery,
    UpdateKnowledgeBase,
)
from app.modules.knowledge_base.application.management import KnowledgeBaseMutationContext, KnowledgeBaseService
from app.modules.knowledge_base.domain.contracts import KnowledgeBaseStatus
from app.modules.knowledge_base.domain.repository import (
    KnowledgeBaseConflict,
    KnowledgeBaseNotFound,
    KnowledgeBaseRecord,
    KnowledgeBaseUnavailable,
)

ResultT = TypeVar("ResultT")


def create_knowledge_base_router(
    service: KnowledgeBaseService | None,
    origins: Mapping[Application, list[str]],
) -> APIRouter:
    """Build the KB management routes without exposing persistence fields."""
    router = APIRouter(prefix="/api/v1/admin/knowledge-bases", tags=["knowledge-bases"])

    def current_service() -> KnowledgeBaseService:
        if service is None:
            raise KnowledgeBaseUnavailable()
        return service

    def token(request: Request) -> str:
        guard_origin(request, "admin", origins)
        access = request.cookies.get("er_admin_access", "")
        if not access:
            raise HTTPException(401)
        return access

    def context(request: Request, payload: CreateKnowledgeBase | UpdateKnowledgeBase | DeleteKnowledgeBase):
        correlated = audit_context(request)
        return KnowledgeBaseMutationContext(
            expected_policy_version=payload.expected_policy_version,
            request_id=correlated.request_id,
            trace_id=correlated.trace_id,
            csrf_token=request.headers.get("X-CSRF-Token", ""),
            ip_address=correlated.ip_address,
        )

    async def invoke(operation: Callable[[], Awaitable[ResultT]], response: Response) -> ResultT:
        response.headers["Cache-Control"] = "no-store"
        try:
            return await operation()
        except AuthenticationDenied as error:
            raise HTTPException(401) from error
        except AuthorizationDenied as error:
            raise HTTPException(403) from error
        except (RbacConflict, KnowledgeBaseConflict) as error:
            raise HTTPException(409) from error
        except KnowledgeBaseNotFound as error:
            raise HTTPException(404) from error
        except (AuthenticationUnavailable, KnowledgeBaseUnavailable) as error:
            raise HTTPException(503) from error

    async def mutate(
        operation: Callable[[KnowledgeBaseService, str], Awaitable[ResultT]],
        request: Request,
        response: Response,
        kb_id: UUID | None,
    ) -> ResultT:
        async def execute() -> ResultT:
            registry = current_service()
            try:
                guard_origin(request, "admin", origins, mutation=True)
            except HTTPException:
                await registry.denied_mutation(audit_context(request), kb_id)
                raise
            return await operation(registry, request.cookies.get("er_admin_access", ""))

        return await invoke(execute, response)

    def view(record: KnowledgeBaseRecord) -> KnowledgeBaseAdminView:
        return KnowledgeBaseAdminView.model_validate(
            record.knowledge_base.model_dump(mode="python") | {"embedding_model_name": record.embedding_model_name}
        )

    @router.get("", response_model=KnowledgeBasePageResponse)
    async def list_knowledge_bases(
        request: Request,
        response: Response,
        query: Annotated[KnowledgeBaseQuery, Query()],
    ) -> KnowledgeBasePageResponse:
        page = await invoke(
            lambda: current_service().list_knowledge_bases(
                token(request),
                page=query.page,
                page_size=query.page_size,
                name=query.name,
                status=query.status,
            ),
            response,
        )
        return KnowledgeBasePageResponse(
            items=[view(item) for item in page.items],
            total=page.total,
            page=query.page,
            page_size=query.page_size,
        )

    @router.get("/embedding-models", response_model=EmbeddingModelOptionsResponse)
    async def embedding_models(request: Request, response: Response) -> EmbeddingModelOptionsResponse:
        models = await invoke(lambda: current_service().embedding_models(token(request)), response)
        return EmbeddingModelOptionsResponse(
            items=[
                EmbeddingModelOption(id=item.id, display_name=item.name, dimensions=item.dimensions) for item in models
            ]
        )

    @router.post("", status_code=201, response_model=KnowledgeBaseAdminView)
    async def create(payload: CreateKnowledgeBase, request: Request, response: Response) -> KnowledgeBaseAdminView:
        record = await mutate(
            lambda registry, access: registry.create_knowledge_base(
                access,
                context(request, payload),
                name=payload.name,
                description=payload.description,
                embedding_model_id=payload.embedding_model_id,
            ),
            request,
            response,
            None,
        )
        return view(record)

    @router.get("/{kb_id}", response_model=KnowledgeBaseAdminView)
    async def get(kb_id: UUID, request: Request, response: Response) -> KnowledgeBaseAdminView:
        record = await invoke(lambda: current_service().get_knowledge_base(token(request), kb_id), response)
        return view(record)

    @router.patch("/{kb_id}", response_model=KnowledgeBaseAdminView)
    async def update(
        kb_id: UUID, payload: UpdateKnowledgeBase, request: Request, response: Response
    ) -> KnowledgeBaseAdminView:
        record = await mutate(
            lambda registry, access: registry.update_knowledge_base(
                access,
                context(request, payload),
                kb_id,
                expected_updated_at=payload.expected_updated_at,
                name=payload.name,
                description=payload.description,
                status=KnowledgeBaseStatus(payload.status) if payload.status else None,
                embedding_model_id=payload.embedding_model_id,
            ),
            request,
            response,
            kb_id,
        )
        return view(record)

    @router.delete("/{kb_id}", status_code=204)
    async def delete(kb_id: UUID, payload: DeleteKnowledgeBase, request: Request, response: Response) -> Response:
        await mutate(
            lambda registry, access: registry.delete_knowledge_base(
                access,
                context(request, payload),
                kb_id,
                expected_updated_at=payload.expected_updated_at,
            ),
            request,
            response,
            kb_id,
        )
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return router
