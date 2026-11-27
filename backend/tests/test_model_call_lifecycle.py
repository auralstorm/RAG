"""Admission failures, cancellation and failed persistence must never turn into successful model output."""

import asyncio
from datetime import timedelta
from uuid import UUID

import pytest
from app.modules.model_gateway.application.execution import ResolvedProviderCall
from app.modules.model_gateway.application.facade import ModelCallAuthority, ModelGatewayFacade
from app.modules.model_gateway.domain.contracts import (
    ModelErrorCode,
    ModelResponse,
    PreparedModelCall,
    TokenMeasurement,
)
from app.modules.model_gateway.domain.registry import RegisteredProvider
from app.modules.model_gateway.domain.runtime import (
    ModelCallCompletion,
    ModelCallRefusedError,
    ModelExecutionError,
    ModelRuntimeUnavailable,
)
from app.modules.policy.domain.contracts import AccessContext
from pydantic import SecretStr
from tests.test_model_gateway_contracts import (
    NOW,
    FakeModelCallExecutor,
    FakeModelCallFactsSource,
    FakeModelCallJournal,
    FakeModelCallSecretResolver,
    scenario,
)


@pytest.mark.anyio
async def test_admission_failure_never_resolves_secrets_or_calls_provider() -> None:
    request, context, facts = scenario()
    executor = FakeModelCallExecutor()

    class DeniedJournal(FakeModelCallJournal):
        async def reserve(self, call: PreparedModelCall, measurement: TokenMeasurement) -> UUID:
            raise ModelCallRefusedError(ModelErrorCode.RATE_LIMITED)

    class NoSecrets:
        async def resolve_model_call(
            self, token: str, provider_id: UUID, expected_config_version: str, context: AccessContext
        ) -> ResolvedProviderCall:
            pytest.fail("A rate-limited call must not resolve provider secrets")

    journal = DeniedJournal()
    facade = ModelGatewayFacade(
        FakeModelCallFactsSource(ModelCallAuthority(context, facts)),
        NoSecrets(),
        executor,
        journal=journal,
        clock=lambda: NOW,
    )
    with pytest.raises(ModelCallRefusedError):
        await facade.invoke("synthetic-session-token", request)
    assert executor.calls == [] and journal.completions == []


@pytest.mark.anyio
async def test_failed_usage_persistence_withholds_successful_response() -> None:
    request, context, facts = scenario()

    class BrokenJournal(FakeModelCallJournal):
        async def finish(self, reservation_id: UUID, completion: ModelCallCompletion) -> None:
            raise ModelRuntimeUnavailable()

    executor = FakeModelCallExecutor()
    facade = ModelGatewayFacade(
        FakeModelCallFactsSource(ModelCallAuthority(context, facts)),
        FakeModelCallSecretResolver(
            context, RegisteredProvider.model_validate(facts.provider.model_dump() | {"remarks": ""})
        ),
        executor,
        journal=BrokenJournal(),
        clock=lambda: NOW,
    )
    with pytest.raises(ModelRuntimeUnavailable):
        await facade.invoke("synthetic-session-token", request)
    assert len(executor.calls) == 1


@pytest.mark.anyio
async def test_cancelled_execution_is_journaled_with_unknown_usage() -> None:
    request, context, facts = scenario()
    started = asyncio.Event()

    class BlockingExecutor:
        async def invoke(
            self, call: PreparedModelCall, *, credential: SecretStr, proxy_url: SecretStr | None = None
        ) -> ModelResponse:
            started.set()
            await asyncio.Event().wait()
            raise AssertionError("Cancelled executor must not return")

    journal = FakeModelCallJournal()
    facade = ModelGatewayFacade(
        FakeModelCallFactsSource(ModelCallAuthority(context, facts)),
        FakeModelCallSecretResolver(
            context, RegisteredProvider.model_validate(facts.provider.model_dump() | {"remarks": ""})
        ),
        BlockingExecutor(),
        journal=journal,
        clock=lambda: NOW,
    )
    task = asyncio.create_task(facade.invoke("synthetic-session-token", request))
    await asyncio.wait_for(started.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert journal.completions == [ModelCallCompletion(status="CANCELLED", outcome_unknown=True)]


@pytest.mark.anyio
async def test_unexpected_execution_failure_is_sanitized_and_unknown_outcome_is_not_retried() -> None:
    request, context, facts = scenario()

    class BrokenExecutor:
        async def invoke(
            self, call: PreparedModelCall, *, credential: SecretStr, proxy_url: SecretStr | None = None
        ) -> ModelResponse:
            raise RuntimeError("private-provider-details-and-key")

    journal = FakeModelCallJournal()
    facade = ModelGatewayFacade(
        FakeModelCallFactsSource(ModelCallAuthority(context, facts)),
        FakeModelCallSecretResolver(
            context, RegisteredProvider.model_validate(facts.provider.model_dump() | {"remarks": ""})
        ),
        BrokenExecutor(),
        journal=journal,
        clock=lambda: NOW,
    )
    with pytest.raises(ModelExecutionError) as caught:
        await facade.invoke("synthetic-session-token", request)
    assert str(caught.value) == "UNAVAILABLE"
    assert not caught.value.failure.retryable and caught.value.failure.outcome_unknown
    assert len(journal.calls) == 1 and journal.completions[0].usage is None


@pytest.mark.anyio
async def test_waiting_for_admission_does_not_extend_the_prepared_call_deadline() -> None:
    request, context, facts = scenario()
    times = iter((NOW, NOW + timedelta(seconds=31)))
    journal = FakeModelCallJournal()
    executor = FakeModelCallExecutor()
    facade = ModelGatewayFacade(
        FakeModelCallFactsSource(ModelCallAuthority(context, facts)),
        FakeModelCallSecretResolver(
            context, RegisteredProvider.model_validate(facts.provider.model_dump() | {"remarks": ""})
        ),
        executor,
        journal=journal,
        clock=lambda: next(times),
    )
    with pytest.raises(ModelCallRefusedError) as caught:
        await facade.invoke("synthetic-session-token", request)
    assert caught.value.code is ModelErrorCode.DEADLINE_EXCEEDED
    assert executor.calls == []
    assert journal.completions[0].error_code is ModelErrorCode.DEADLINE_EXCEEDED
    assert not journal.completions[0].outcome_unknown
