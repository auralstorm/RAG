"""Compose trusted call facts, current Provider secrets, one adapter attempt and result validation."""

import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol, cast
from uuid import UUID

from pydantic import SecretStr

from app.modules.iam.domain.rbac import AuthorizationDenied
from app.modules.iam.domain.sessions import AuthenticationDenied
from app.modules.model_gateway.application.execution import ResolvedProviderCall
from app.modules.model_gateway.application.invocation import (
    ModelCallRefusedError,
    prepare_model_call,
    validate_model_delivery,
    validate_model_result,
)
from app.modules.model_gateway.domain.contracts import (
    ChatOutput,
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
    """Load server-derived authorization, registry and admission facts for each check."""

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


class ModelStreamExecutor(Protocol):
    """Optional execution port implemented only by adapters that support Chat streaming."""

    def stream(
        self,
        call: PreparedModelCall,
        *,
        credential: SecretStr,
        proxy_url: SecretStr | None = None,
    ) -> AsyncIterator[ModelStreamEvent]: ...


class ModelGatewayFacade:
    """Execute one authorized call through a single approved adapter and durable reservation."""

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
        reservation = await self.journal.reserve(call)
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

    async def stream(self, token: str, request: ChatRequest) -> AsyncIterator[ModelStreamEvent]:
        """Stream one Chat attempt, rechecking authority before each event is handed to the caller.

        Consumers must buffer deltas until the Chat event contract validates a successful terminal;
        this method does not make partially streamed provider output safe for browser delivery.
        """
        if not request.stream:
            raise ModelCallRefusedError(ModelErrorCode.INVALID_REQUEST)
        if not callable(getattr(self.executor, "stream", None)):
            raise ModelCallRefusedError(ModelErrorCode.CAPABILITY_UNSUPPORTED)

        initial = await self.facts.resolve(token, request)
        call = prepare_model_call(request, initial.context, initial.facts, now=self.clock())
        reservation = await self.journal.reserve(call)
        started = False
        terminal = False
        completion = ModelCallCompletion(status="FAILED", error_code=ModelErrorCode.UNAVAILABLE)
        sequence = 0
        content: list[str] = []
        usage = None
        iterator: AsyncIterator[ModelStreamEvent] | None = None
        try:
            remaining = call.timeout_seconds - (self.clock() - call.prepared_at).total_seconds()
            if remaining <= 0:
                raise ModelCallRefusedError(ModelErrorCode.DEADLINE_EXCEEDED)
            async with asyncio.timeout(remaining):
                resolved = await self._resolve_secrets(token, call)
                started = True
                iterator = cast(ModelStreamExecutor, self.executor).stream(
                    call,
                    credential=resolved.credential,
                    proxy_url=resolved.proxy_url,
                )
                async for event in iterator:
                    if (
                        event.request_id != request.request_id
                        or event.trace_id != request.trace_id
                        or event.model_id != call.model.id
                        or event.config_version != call.model.config_version
                        or event.sequence_no != sequence + 1
                        or terminal
                    ):
                        raise ModelCallRefusedError(ModelErrorCode.INVALID_RESPONSE)

                    current = await self.facts.refresh(token, call)
                    validate_model_delivery(call, current.context, current.facts, now=self.clock())

                    sequence = event.sequence_no
                    if event.event_type == "delta":
                        assert event.delta is not None
                        content.append(event.delta)
                    elif event.event_type == "completed":
                        assert event.response is not None
                        response = validate_model_result(
                            call, event.response, current.context, current.facts, now=self.clock()
                        )
                        if not isinstance(response.output, ChatOutput) or response.output.content != "".join(content):
                            raise ModelCallRefusedError(ModelErrorCode.INVALID_RESPONSE)
                        usage = response.usage
                        terminal = True
                        completion = ModelCallCompletion(status="SUCCEEDED", usage=usage)
                    else:
                        assert event.failure is not None
                        terminal = True
                        usage = event.failure.usage
                        completion = ModelCallCompletion(
                            status="FAILED",
                            error_code=event.failure.code,
                            outcome_unknown=event.failure.outcome_unknown,
                            usage=usage,
                        )
                        # The Adapter has already converted the provider failure to a safe terminal event.
                        # Preserve it as the stream's terminal fact; the API layer decides its wire mapping.
                    yield event

                if not terminal:
                    raise ModelCallRefusedError(ModelErrorCode.INVALID_RESPONSE)
        except asyncio.CancelledError:
            completion = ModelCallCompletion(
                status="CANCELLED",
                outcome_unknown=started and not terminal,
                usage=usage,
            )
            raise
        except GeneratorExit:
            completion = ModelCallCompletion(
                status="CANCELLED",
                outcome_unknown=started and not terminal,
                usage=usage,
            )
            raise
        except ModelExecutionError as error:
            completion = ModelCallCompletion(
                status="FAILED",
                error_code=error.failure.code,
                outcome_unknown=error.failure.outcome_unknown,
                usage=error.failure.usage or usage,
            )
            raise
        except ModelCallRefusedError as error:
            completion = ModelCallCompletion(
                status="FAILED",
                error_code=error.code,
                outcome_unknown=started and not terminal,
                usage=usage,
            )
            raise
        except (AuthenticationDenied, AuthorizationDenied):
            completion = ModelCallCompletion(
                status="FAILED",
                error_code=ModelErrorCode.ACCESS_DENIED,
                outcome_unknown=started and not terminal,
                usage=usage,
            )
            raise ModelCallRefusedError(ModelErrorCode.ACCESS_DENIED) from None
        except Exception as error:
            code = ModelErrorCode.DEADLINE_EXCEEDED if isinstance(error, TimeoutError) else ModelErrorCode.UNAVAILABLE
            completion = ModelCallCompletion(
                status="FAILED",
                error_code=code,
                outcome_unknown=started and not terminal,
                usage=usage,
            )
            raise ModelExecutionError(
                ModelFailure(code=code, retryable=False, outcome_unknown=completion.outcome_unknown, usage=usage)
            ) from None
        finally:
            try:
                if iterator is not None:
                    close = getattr(iterator, "aclose", None)
                    if close is not None:
                        await asyncio.shield(close())
            finally:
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
        return self.facade.stream(self.token, request)
