"""Compose trusted call facts, current Provider secrets, one adapter attempt and result validation."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from pydantic import SecretStr

from app.modules.model_gateway.application.execution import ResolvedProviderCall
from app.modules.model_gateway.application.invocation import (
    ModelCallRefusedError,
    prepare_model_call,
    validate_model_result,
)
from app.modules.model_gateway.domain.contracts import (
    ChatRequest,
    ModelCallFacts,
    ModelErrorCode,
    ModelRequest,
    ModelResponse,
    PreparedModelCall,
)
from app.modules.policy.domain.contracts import AccessContext


@dataclass(frozen=True)
class ModelCallAuthority:
    context: AccessContext = field(repr=False)
    facts: ModelCallFacts = field(repr=False)


class ModelCallFactsSource(Protocol):
    """Load server-derived authorization, registry, tokenizer and admission facts for each check."""

    async def resolve(self, token: str, request: ModelRequest) -> ModelCallAuthority: ...

    async def refresh(self, token: str, call: PreparedModelCall) -> ModelCallAuthority: ...


class ModelCallSecretResolver(Protocol):
    async def resolve_model_call(
        self,
        token: str,
        provider_id: UUID,
        expected_config_version: str,
        context: AccessContext,
    ) -> ResolvedProviderCall: ...


class ModelCallExecutor(Protocol):
    async def invoke(
        self,
        call: PreparedModelCall,
        *,
        credential: SecretStr,
        proxy_url: SecretStr | None = None,
    ) -> ModelResponse: ...


class ModelGatewayFacade:
    """Execute one non-streaming call from current server facts through a single approved adapter."""

    def __init__(
        self,
        facts: ModelCallFactsSource,
        secrets: ModelCallSecretResolver,
        executor: ModelCallExecutor,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.facts = facts
        self.secrets = secrets
        self.executor = executor
        self.clock = clock or (lambda: datetime.now(UTC))

    async def invoke(self, token: str, request: ModelRequest) -> ModelResponse:
        if isinstance(request, ChatRequest) and request.stream:
            raise ModelCallRefusedError(ModelErrorCode.CAPABILITY_UNSUPPORTED)

        initial = await self.facts.resolve(token, request)
        call = prepare_model_call(request, initial.context, initial.facts, now=self.clock())
        resolved = await self.secrets.resolve_model_call(
            token,
            call.provider.id,
            call.provider.config_version,
            call.context,
        )
        if (
            resolved.context.subject_id,
            resolved.context.identity_id,
            resolved.context.environment,
            resolved.context.purpose,
        ) != (
            call.context.subject_id,
            call.context.identity_id,
            call.context.environment,
            call.context.purpose,
        ) or resolved.provider.id != call.provider.id:
            raise ModelCallRefusedError(ModelErrorCode.ACCESS_DENIED)
        if resolved.provider.config_version != call.provider.config_version:
            raise ModelCallRefusedError(ModelErrorCode.CONFIG_MISMATCH)

        response = await self.executor.invoke(
            call,
            credential=resolved.credential,
            proxy_url=resolved.proxy_url,
        )
        current = await self.facts.refresh(token, call)
        return validate_model_result(
            call,
            response,
            current.context,
            current.facts,
            now=self.clock(),
        )
