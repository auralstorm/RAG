"""Cookie-authenticated Chat conversation metadata routes."""

from collections.abc import Awaitable, Callable, Mapping
from typing import TypeVar
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.modules.conversations.api.schemas import (
    ConversationPageResponse,
    ConversationResponse,
    CreateConversation,
)
from app.modules.conversations.application.conversations import ConversationService
from app.modules.conversations.domain.repository import ConversationPersistenceUnavailable
from app.modules.iam.api.security import guard_origin
from app.modules.iam.domain.rbac import AuthorizationDenied
from app.modules.iam.domain.sessions import Application, AuthenticationDenied, AuthenticationUnavailable

ResultT = TypeVar("ResultT")


def create_conversation_router(
    service: ConversationService | None,
    origins: Mapping[Application, list[str]],
) -> APIRouter:
    """Build the Chat API without exposing persistence or owner identifiers."""
    router = APIRouter(prefix="/api/v1/chat/conversations", tags=["chat"])

    def current_service() -> ConversationService:
        if service is None:
            raise ConversationPersistenceUnavailable()
        return service

    def token(request: Request) -> str:
        guard_origin(request, "chat", origins)
        access = request.cookies.get("er_chat_access", "")
        if not access:
            raise HTTPException(401)
        return access

    async def invoke(operation: Callable[[], Awaitable[ResultT]], response: Response) -> ResultT:
        response.headers["Cache-Control"] = "no-store"
        try:
            return await operation()
        except AuthenticationDenied as error:
            raise HTTPException(401) from error
        except AuthenticationUnavailable as error:
            raise HTTPException(503) from error
        except AuthorizationDenied as error:
            raise HTTPException(403) from error
        except LookupError as error:
            raise HTTPException(404) from error
        except PermissionError as error:
            raise HTTPException(403) from error
        except ConversationPersistenceUnavailable as error:
            raise HTTPException(503) from error

    @router.post("", status_code=201, response_model=ConversationResponse)
    async def create(payload: CreateConversation, request: Request, response: Response) -> ConversationResponse:
        guard_origin(request, "chat", origins, mutation=True)
        access = token(request)
        conversation = await invoke(
            lambda: current_service().create(
                access,
                request.headers.get("X-CSRF-Token", ""),
                payload.title,
            ),
            response,
        )
        return ConversationResponse(conversation=conversation)

    @router.get("", response_model=ConversationPageResponse)
    async def list_conversations(
        request: Request,
        response: Response,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
    ) -> ConversationPageResponse:
        access = token(request)
        result = await invoke(
            lambda: current_service().list(access, page=page, page_size=page_size),
            response,
        )
        return ConversationPageResponse(items=list(result.items), total=result.total, page=page, page_size=page_size)

    @router.get("/{conversation_id}", response_model=ConversationResponse)
    async def get(conversation_id: UUID, request: Request, response: Response) -> ConversationResponse:
        access = token(request)
        conversation = await invoke(
            lambda: current_service().get(access, conversation_id),
            response,
        )
        return ConversationResponse(conversation=conversation)

    @router.delete("/{conversation_id}", status_code=204)
    async def delete(conversation_id: UUID, request: Request, response: Response) -> Response:
        guard_origin(request, "chat", origins, mutation=True)
        access = request.cookies.get("er_chat_access", "")
        if not access:
            raise HTTPException(401)
        await invoke(
            lambda: current_service().delete(access, request.headers.get("X-CSRF-Token", ""), conversation_id),
            response,
        )
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return router
