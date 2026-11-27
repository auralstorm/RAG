"""Compose trusted call facts, current Provider secrets, one adapter attempt and result validation."""

import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from pydantic import SecretStr

from app.modules.iam.domain.rbac import AuthorizationDenied
from app.modules.iam.domain.sessions import AuthenticationDenied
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
    ModelFailure,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    PreparedModelCall,
)
from app.modules.model_gateway.domain.runtime import ModelCallCompletion, ModelCallJournal, ModelExecutionError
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
        journal: ModelCallJournal,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.facts = facts
        self.secrets = secrets
        self.executor = executor
        self.journal = journal
        self.clock = clock or (lambda: datetime.now(UTC))

    async def invoke(self, token: str, request: ModelRequest) -> ModelResponse:
        if isinstance(request, ChatRequest) and request.stream:
            raise ModelCallRefusedError(ModelErrorCode.CAPABILITY_UNSUPPORTED)

        initial = await self.facts.resolve(token, request)
        call = prepare_model_call(request, initial.context, initial.facts, now=self.clock())
        reservation = await self.journal.reserve(call, initial.facts.measurement)
        response: ModelResponse | None = None
        started = False
        completion = ModelCallCompletion(status="FAILED", error_code=ModelErrorCode.UNAVAILABLE)
        try:
            remaining = call.timeout_seconds - (self.clock() - call.prepared_at).total_seconds()
            if remaining <= 0:
                raise ModelCallRefusedError(ModelErrorCode.DEADLINE_EXCEEDED)
            async with asyncio.timeout(remaining):
                resolved = await self._resolve_secrets(token, call)
                started = True
                response = await self.executor.invoke(
                    call,
                    credential=resolved.credential,
                    proxy_url=resolved.proxy_url,
                )
                current = await self.facts.refresh(token, call)
                result = validate_model_result(call, response, current.context, current.facts, now=self.clock())
            completion = ModelCallCompletion(status="SUCCEEDED", usage=response.usage)
            return result
        except asyncio.CancelledError:
            completion = ModelCallCompletion(
                status="CANCELLED",
                outcome_unknown=started and response is None,
                usage=response.usage if response is not None else None,
            )
            raise
        except ModelExecutionError as error:
            completion = ModelCallCompletion(
                status="FAILED",
                error_code=error.failure.code,
                outcome_unknown=response is None and error.failure.outcome_unknown,
                usage=response.usage if response is not None else error.failure.usage,
            )
            raise
        except ModelCallRefusedError as error:
            completion = ModelCallCompletion(
                status="FAILED",
                error_code=error.code,
                outcome_unknown=started and response is None,
                usage=response.usage if response is not None else None,
            )
            raise
        except (AuthenticationDenied, AuthorizationDenied):
            completion = ModelCallCompletion(
                status="FAILED",
                error_code=ModelErrorCode.ACCESS_DENIED,
                outcome_unknown=started and response is None,
                usage=response.usage if response is not None else None,
            )
            raise ModelCallRefusedError(ModelErrorCode.ACCESS_DENIED) from None
        except Exception as error:
            code = ModelErrorCode.DEADLINE_EXCEEDED if isinstance(error, TimeoutError) else ModelErrorCode.UNAVAILABLE
            completion = ModelCallCompletion(
                status="FAILED",
                error_code=code,
                outcome_unknown=started and response is None,
                usage=response.usage if response is not None else None,
            )
            raise ModelExecutionError(
                ModelFailure(code=code, retryable=False, outcome_unknown=completion.outcome_unknown)
            ) from None
        finally:
            # Persist usage even when delivery was denied. A failed finish withholds the response;
            # the committed reservation continues occupying its slot until its deadline.
            await asyncio.shield(self.journal.finish(reservation, completion))

    async def _resolve_secrets(self, token: str, call: PreparedModelCall) -> ResolvedProviderCall:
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

        return resolved


@dataclass(frozen=True)
class AuthenticatedModelGateway:
    """Session-bound implementation of the business ModelGateway port; authority is still reloaded per call."""

    facade: ModelGatewayFacade = field(repr=False)
    token: str = field(repr=False)

    async def invoke(self, request: ModelRequest) -> ModelResponse:
        return await self.facade.invoke(self.token, request)

    def stream(self, request: ChatRequest) -> AsyncIterator[ModelStreamEvent]:
        raise ModelCallRefusedError(ModelErrorCode.CAPABILITY_UNSUPPORTED)
