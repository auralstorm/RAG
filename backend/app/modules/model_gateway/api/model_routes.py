"""Admin ModelConfig API with current model permissions, CSRF and optimistic versions."""

from collections.abc import Awaitable, Callable, Mapping
from typing import Annotated, TypeVar
from uuid import UUID

from app.api.audit_context import audit_context
from app.modules.iam.api.security import guard_origin
from app.modules.iam.domain.rbac import AuthorizationDenied, RbacConflict
from app.modules.iam.domain.sessions import Application, AuthenticationDenied, AuthenticationUnavailable
from app.modules.model_gateway.api.model_schemas import (
    CreateModel,
    ModelAdminView,
    ModelMutation,
    ModelPageResponse,
    ModelQuery,
    ModelVersionMutation,
    UpdateModel,
)
from app.modules.model_gateway.application.models import ModelMutationContext, ModelRegistryService
from app.modules.model_gateway.domain.model_registry import (
    ModelConflict,
    ModelNotFound,
    ModelRegistryUnavailable,
    RegisteredModel,
)
from fastapi import APIRouter, HTTPException, Query, Request, Response

ResultT = TypeVar("ResultT")


def model_view(model: RegisteredModel) -> ModelAdminView:
    return ModelAdminView.model_validate(model.model_dump(mode="python"))


def create_model_router(
    service: ModelRegistryService | None,
    origins: Mapping[Application, list[str]],
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/admin", tags=["models"])

    def current_service() -> ModelRegistryService:
        if service is None:
            raise HTTPException(503)
        return service

    def token(request: Request) -> str:
        guard_origin(request, "admin", origins)
        return request.cookies.get("er_admin_access", "")

    def mutation_context(request: Request, payload: ModelMutation) -> ModelMutationContext:
        correlated = audit_context(request)
        return ModelMutationContext(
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
        except (RbacConflict, ModelConflict) as error:
            raise HTTPException(409) from error
        except ModelNotFound as error:
            raise HTTPException(404) from error
        except (ModelRegistryUnavailable, AuthenticationUnavailable) as error:
            raise HTTPException(503) from error

    async def invoke_mutation(
        operation: Callable[[ModelRegistryService, str], Awaitable[ResultT]],
        request: Request,
        response: Response,
        payload: ModelMutation,
        model_id: UUID | None = None,
    ) -> ResultT:
        async def execute() -> ResultT:
            registry = current_service()
            try:
                guard_origin(request, "admin", origins, mutation=True)
            except HTTPException:
                await registry.denied_mutation(audit_context(request), model_id)
                raise
            return await operation(registry, request.cookies.get("er_admin_access", ""))

        return await invoke(execute, response)

    @router.get("/providers/{provider_id}/models")
    async def list_models(
        provider_id: UUID,
        request: Request,
        response: Response,
        query: Annotated[ModelQuery, Query()],
    ) -> ModelPageResponse:
        result = await invoke(
            lambda: current_service().list_models(
                token(request),
                provider_id=provider_id,
                page=query.page,
                page_size=query.page_size,
                name=query.name,
                status=query.status,
                capability=query.capability,
            ),
            response,
        )
        return ModelPageResponse(
            items=[model_view(item) for item in result.items],
            total=result.total,
            page=query.page,
            page_size=query.page_size,
        )

    @router.post("/providers/{provider_id}/models", status_code=201)
    async def create_model(
        provider_id: UUID,
        payload: CreateModel,
        request: Request,
        response: Response,
    ) -> ModelAdminView:
        model = await invoke_mutation(
            lambda registry, access: registry.create_model(
                access,
                mutation_context(request, payload),
                provider_id=provider_id,
                vendor_model_key=payload.vendor_model_key,
                display_name=payload.display_name,
                capabilities=payload.capabilities,
                tokenizer_version=payload.tokenizer_version,
                max_input_tokens=payload.max_input_tokens,
                context_window=payload.context_window,
                max_output_tokens=payload.max_output_tokens,
                embedding_dimension=payload.embedding_dimension,
                max_batch_size=payload.max_batch_size,
                rpm_limit=payload.rpm_limit,
                tpm_limit=payload.tpm_limit,
                max_concurrency=payload.max_concurrency,
                status=payload.status,
                is_default=payload.is_default,
                weight=payload.weight,
            ),
            request,
            response,
            payload,
        )
        return model_view(model)

    @router.get("/models/{model_id}")
    async def get_model(model_id: UUID, request: Request, response: Response) -> ModelAdminView:
        model = await invoke(lambda: current_service().get_model(token(request), model_id), response)
        return model_view(model)

    @router.patch("/models/{model_id}")
    async def update_model(
        model_id: UUID,
        payload: UpdateModel,
        request: Request,
        response: Response,
    ) -> ModelAdminView:
        changes = payload.model_dump(
            mode="python",
            exclude_unset=True,
            exclude={"expected_policy_version", "expected_config_version", "confirm"},
        )
        model = await invoke_mutation(
            lambda registry, access: registry.update_model(
                access,
                mutation_context(request, payload),
                model_id,
                expected_config_version=payload.expected_config_version,
                changes=changes,
            ),
            request,
            response,
            payload,
            model_id,
        )
        return model_view(model)

    @router.delete("/models/{model_id}", status_code=204)
    async def delete_model(
        model_id: UUID,
        payload: ModelVersionMutation,
        request: Request,
        response: Response,
    ) -> Response:
        async def execute() -> None:
            registry = current_service()
            try:
                guard_origin(request, "admin", origins, mutation=True)
            except HTTPException:
                await registry.denied_mutation(audit_context(request), model_id)
                raise
            await registry.delete_model(
                request.cookies.get("er_admin_access", ""),
                mutation_context(request, payload),
                model_id,
                payload.expected_config_version,
            )

        await invoke(execute, response)
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return router
