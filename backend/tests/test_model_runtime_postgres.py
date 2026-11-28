"""Production authority/admission/usage against real PostgreSQL; supplier IO is controlled."""

import asyncio
import json
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier, Event
from uuid import UUID, uuid4

import pytest
from app.adapters.postgres import postgres_conninfo
from app.core.authentication import create_iam_services
from app.core.model_gateway import ProductionModelGateway
from app.core.model_registry import create_model_registry
from app.main import create_app
from app.modules.knowledge_base.domain.contracts import EmbeddingBinding
from app.modules.model_gateway.application.facts import ModelCallScope
from app.modules.model_gateway.domain.contracts import (
    ChatMessage,
    ChatRequest,
    EmbeddingRequest,
    ModelErrorCode,
    ModelFailure,
    ModelResponse,
    PreparedModelCall,
)
from app.modules.model_gateway.domain.runtime import ModelCallRefusedError, ModelExecutionError
from psycopg import Connection
from pydantic import SecretStr
from tests.test_auth_postgres import auth as auth
from tests.test_auth_postgres import postgres_settings as postgres_settings
from tests.test_model_gateway_contracts import response
from tests.test_provider_registry_postgres import KEY, PROXY, ProviderFixture
from tests.test_provider_registry_postgres import providers as providers
from tests.test_rbac_postgres import PASSWORD
from tests.test_rbac_postgres import rbac as rbac

from scripts.migrate_database import run_migration

pytestmark = pytest.mark.infrastructure
ADMIN = ModelCallScope("admin")


class ControlledExecutor:
    def __init__(self, callback: Callable[[], None] | None = None) -> None:
        self.callback = callback
        self.calls: list[PreparedModelCall] = []
        self.started = asyncio.Event()
        self.release: asyncio.Event | None = None
        self.failure: ModelFailure | None = None

    async def invoke(
        self,
        call: PreparedModelCall,
        *,
        credential: SecretStr,
        proxy_url: SecretStr | None = None,
    ) -> ModelResponse:
        assert credential.get_secret_value() == KEY
        self.calls.append(call)
        self.started.set()
        if self.release is not None:
            await self.release.wait()
        if self.callback is not None:
            self.callback()
        if self.failure is not None:
            raise ModelExecutionError(self.failure)
        return response(call.request)


def model(providers: ProviderFixture, *, embedding: bool = False, **changes: object) -> dict[str, object]:
    created_provider = providers.create(name=f"Runtime {uuid4().hex}", proxy_url=None)
    assert created_provider.status_code == 201, created_provider.text
    provider = created_provider.json()
    fields: dict[str, object] = {
        "vendor_model_key": "synthetic-embedding" if embedding else "synthetic-chat",
        "display_name": "Runtime fixture",
        "capabilities": ["embedding"] if embedding else ["chat"],
        "max_input_tokens": 128,
        **(
            {"embedding_dimension": 3, "max_batch_size": 2}
            if embedding
            else {
                "context_window": 256,
                "max_output_tokens": 32,
                "is_default": True,
            }
        ),
        **changes,
    }
    created = providers.write_payload("POST", f"/api/v1/admin/providers/{provider['id']}/models", fields)
    assert created.status_code == 201, created.text
    return created.json()


def chat_request(item: dict[str, object]) -> ChatRequest:
    return ChatRequest(
        request_id=uuid4(),
        trace_id=uuid4().hex,
        model_id=UUID(str(item["id"])),
        config_version=str(item["config_version"]),
        deadline_at=datetime.now(UTC) + timedelta(seconds=45),
        messages=(ChatMessage(role="user", content="private-test-prompt"),),
        max_output_tokens=16,
    )


def gateway(providers: ProviderFixture, tmp_path: Path) -> ProductionModelGateway:
    settings = providers.rbac.auth.settings.model_copy(
        update={
            "model_tokenizers_config_ref": None,
            "model_provider_allowed_hosts": ["api.example.com"],
        }
    )
    rbac_service = create_iam_services(settings).rbac
    models = create_model_registry(settings, rbac_service)
    secrets = providers.provider_call_resolver
    assert models is not None and secrets is not None
    return ProductionModelGateway(settings, models, secrets)


def token(providers: ProviderFixture) -> str:
    value = providers.admin.cookies.get("er_admin_access")
    assert isinstance(value, str)
    return value


def test_production_chat_embedding_and_content_free_durable_usage(providers: ProviderFixture, tmp_path: Path) -> None:
    chat, embedding = model(providers), model(providers, embedding=True)
    service = gateway(providers, tmp_path)
    executor = ControlledExecutor()
    service.executor = executor
    request = chat_request(chat)
    readonly_token = providers.clients["AUDIT_READONLY"].cookies.get("er_admin_access")
    assert isinstance(readonly_token, str)
    with pytest.raises(ModelCallRefusedError) as denied:
        asyncio.run(service.invoke(ADMIN, readonly_token, request))
    assert denied.value.code is ModelErrorCode.ACCESS_DENIED
    bound = service.bind(ADMIN, token(providers))
    assert token(providers) not in repr(bound)
    result = asyncio.run(bound.invoke(request))
    assert result.usage.source.value == "REPORTED"
    vector_request = EmbeddingRequest(
        request_id=uuid4(),
        trace_id=uuid4().hex,
        model_id=UUID(str(embedding["id"])),
        config_version=str(embedding["config_version"]),
        deadline_at=datetime.now(UTC) + timedelta(seconds=45),
        texts=("one", "two"),
        input_type="document",
        binding=EmbeddingBinding(
            embedding_model_id=UUID(str(embedding["id"])),
            config_version=str(embedding["config_version"]),
            dimensions=3,
        ),
    )
    asyncio.run(service.invoke(ADMIN, token(providers), vector_request))
    with pytest.raises(ModelCallRefusedError) as caught:
        asyncio.run(service.invoke(ADMIN, token(providers), request))
    assert caught.value.code is ModelErrorCode.INVALID_REQUEST
    assert len(executor.calls) == 2
    with Connection.connect(postgres_conninfo(providers.rbac.auth.settings)) as connection:
        rows = connection.execute(
            "SELECT status,operation,usage,elapsed_ms FROM model_call_logs ORDER BY started_at"
        ).fetchall()
        assert [row[:2] for row in rows] == [("SUCCEEDED", "chat"), ("SUCCEEDED", "embedding")]
        assert all(row[2]["source"] == "REPORTED" and row[3] >= 0 for row in rows)
        all_records = json.dumps(
            connection.execute("SELECT to_jsonb(l) FROM model_call_logs l").fetchall(), default=str
        )
        assert all(
            value not in all_records for value in (KEY, PROXY, "private-test-prompt", "answer", "synthetic-chat")
        )
        assert "actor_" in all_records


def test_chat_requires_current_kb_acl_and_default_model_and_withholds_revoked_result(
    providers: ProviderFixture, tmp_path: Path
) -> None:
    item = model(providers)
    service = gateway(providers, tmp_path)
    employee = providers.clients["EMPLOYEE"]
    login = employee.post(
        "/api/v1/auth/chat/login",
        headers={"Origin": "http://127.0.0.1:5173"},
        json={"username": "EMPLOYEE", "password": PASSWORD},
    )
    assert login.status_code == 200
    chat_token = employee.cookies.get("er_chat_access")
    assert isinstance(chat_token, str)
    executor = ControlledExecutor()
    service.executor = executor
    scope = ModelCallScope("chat", providers.rbac.kb_a)
    asyncio.run(service.invoke(scope, chat_token, chat_request(item)))
    with pytest.raises(ModelCallRefusedError) as caught:
        asyncio.run(service.invoke(ModelCallScope("chat", providers.rbac.kb_b), chat_token, chat_request(item)))
    assert caught.value.code is ModelErrorCode.ACCESS_DENIED
    nondefault = model(providers, is_default=False)
    with pytest.raises(ModelCallRefusedError) as caught:
        asyncio.run(service.invoke(scope, chat_token, chat_request(nondefault)))
    assert caught.value.code is ModelErrorCode.ACCESS_DENIED
    with pytest.raises(ModelCallRefusedError) as caught:
        asyncio.run(service.invoke(ADMIN, chat_token, chat_request(item)))
    assert caught.value.code is ModelErrorCode.ACCESS_DENIED

    def revoke_acl() -> None:
        with Connection.connect(postgres_conninfo(providers.rbac.auth.settings)) as connection:
            connection.execute(
                "DELETE FROM kb_resource_grants WHERE purpose='chat' AND principal_id=%s",
                (providers.rbac.users["EMPLOYEE"],),
            )

    executor.callback = revoke_acl
    request = chat_request(item)
    with pytest.raises(ModelCallRefusedError) as caught:
        asyncio.run(service.invoke(scope, chat_token, request))
    assert caught.value.code is ModelErrorCode.ACCESS_DENIED
    with Connection.connect(postgres_conninfo(providers.rbac.auth.settings)) as connection:
        record = connection.execute(
            "SELECT status,error_code,usage FROM model_call_logs WHERE request_id=%s", (request.request_id,)
        ).fetchone()
        assert record is not None and record[:2] == ("FAILED", "ACCESS_DENIED")
        assert record[2]["source"] == "REPORTED"  # Consumed usage survives delivery denial.
    assert len(executor.calls) == 2


def test_admission_is_shared_between_independent_gateway_instances(providers: ProviderFixture, tmp_path: Path) -> None:
    item = model(providers, max_concurrency=1)
    first = gateway(providers, tmp_path)
    second = gateway(providers, tmp_path)
    executor = ControlledExecutor()
    first.executor = second.executor = executor

    async def exercise() -> None:
        executor.release = asyncio.Event()
        active = asyncio.create_task(first.invoke(ADMIN, token(providers), chat_request(item)))
        await asyncio.wait_for(executor.started.wait(), 5)
        try:
            with pytest.raises(ModelCallRefusedError) as caught:
                await second.invoke(ADMIN, token(providers), chat_request(item))
            assert caught.value.code is ModelErrorCode.RATE_LIMITED
        finally:
            executor.release.set()
            await active
        await second.invoke(ADMIN, token(providers), chat_request(item))

    asyncio.run(exercise())
    assert len(executor.calls) == 2

    # Race two independent connections into admission, rather than checking only an occupied slot.
    barrier, release = Barrier(2), Event()

    class ContendedExecutor:
        async def invoke(
            self, call: PreparedModelCall, *, credential: SecretStr, proxy_url: SecretStr | None = None
        ) -> ModelResponse:
            assert await asyncio.to_thread(release.wait, 10)
            return response(call.request)

    first.executor = second.executor = ContendedExecutor()

    def race(service: ProductionModelGateway) -> str:
        barrier.wait(timeout=10)
        try:
            asyncio.run(service.invoke(ADMIN, token(providers), chat_request(item)))
            return "SUCCEEDED"
        except ModelCallRefusedError as error:
            return error.code.value

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(race, service) for service in (first, second)]
        try:
            completed, _ = wait(futures, timeout=8, return_when=FIRST_COMPLETED)
            assert len(completed) == 1
            assert next(iter(completed)).result() == "RATE_LIMITED"
        finally:
            release.set()
        assert sorted(future.result() for future in futures) == ["RATE_LIMITED", "SUCCEEDED"]


def test_rolling_rate_budget_survives_success_and_recovers_after_window(
    providers: ProviderFixture, tmp_path: Path
) -> None:
    item = model(providers, rpm_limit=1)
    service = gateway(providers, tmp_path)
    service.executor = ControlledExecutor()
    asyncio.run(service.invoke(ADMIN, token(providers), chat_request(item)))
    with pytest.raises(ModelCallRefusedError) as caught:
        asyncio.run(service.invoke(ADMIN, token(providers), chat_request(item)))
    assert caught.value.code is ModelErrorCode.RATE_LIMITED
    with Connection.connect(postgres_conninfo(providers.rbac.auth.settings)) as connection:
        connection.execute("UPDATE model_call_logs SET started_at=clock_timestamp()-interval '61 seconds'")
    asyncio.run(service.invoke(ADMIN, token(providers), chat_request(item)))


def test_cancelled_unknown_call_holds_slot_and_is_not_replayed_after_expiry(
    providers: ProviderFixture, tmp_path: Path
) -> None:
    item = model(providers, max_concurrency=1)
    service = gateway(providers, tmp_path)
    executor = ControlledExecutor()
    service.executor = executor
    request = chat_request(item)

    async def exercise() -> None:
        executor.release = asyncio.Event()
        active = asyncio.create_task(service.invoke(ADMIN, token(providers), request))
        await asyncio.wait_for(executor.started.wait(), 5)
        active.cancel()
        with pytest.raises(asyncio.CancelledError):
            await active
        with pytest.raises(ModelCallRefusedError) as caught:
            await service.invoke(ADMIN, token(providers), chat_request(item))
        assert caught.value.code is ModelErrorCode.RATE_LIMITED

    asyncio.run(exercise())
    with Connection.connect(postgres_conninfo(providers.rbac.auth.settings)) as connection:
        record = connection.execute("SELECT status,outcome_unknown,usage FROM model_call_logs").fetchone()
        assert record == ("CANCELLED", True, None)
        connection.execute(
            "UPDATE model_call_logs SET started_at=clock_timestamp()-interval '61 seconds',lease_expires_at=clock_timestamp()-interval '1 second'"
        )
    executor.release = None
    asyncio.run(service.invoke(ADMIN, token(providers), chat_request(item)))
    with pytest.raises(ModelCallRefusedError) as caught:
        asyncio.run(service.invoke(ADMIN, token(providers), request))
    assert caught.value.code is ModelErrorCode.INVALID_REQUEST


def test_provider_failure_and_expired_crash_lease_are_durably_unknown(
    providers: ProviderFixture, tmp_path: Path
) -> None:
    item = model(providers)
    service = gateway(providers, tmp_path)
    executor = ControlledExecutor()
    executor.failure = ModelFailure(code=ModelErrorCode.UNAVAILABLE, retryable=False, outcome_unknown=True)
    service.executor = executor
    with pytest.raises(ModelExecutionError) as caught:
        asyncio.run(service.invoke(ADMIN, token(providers), chat_request(item)))
    assert caught.value.failure.outcome_unknown
    with Connection.connect(postgres_conninfo(providers.rbac.auth.settings)) as connection:
        record = connection.execute("SELECT status,error_code,outcome_unknown,usage FROM model_call_logs").fetchone()
        assert record == ("FAILED", "UNAVAILABLE", True, None)
        # Simulate a process that died after committing its reservation and before finalization.
        connection.execute(
            "UPDATE model_call_logs SET status='RUNNING',finished_at=NULL,elapsed_ms=NULL,started_at=clock_timestamp()-interval '61 seconds',lease_expires_at=clock_timestamp()-interval '1 second'"
        )
    executor.failure = None
    asyncio.run(service.invoke(ADMIN, token(providers), chat_request(item)))
    with Connection.connect(postgres_conninfo(providers.rbac.auth.settings)) as connection:
        row = connection.execute(
            "SELECT status,error_code,outcome_unknown FROM model_call_logs ORDER BY started_at LIMIT 1"
        ).fetchone()
        assert row == ("UNKNOWN", "OUTCOME_UNKNOWN", True)


def test_runtime_migration_preserves_registry_and_application_needs_no_profiles(
    providers: ProviderFixture, tmp_path: Path
) -> None:
    item = model(providers, tokenizer_version="legacy-tokenizer")
    settings = providers.rbac.auth.settings
    run_migration(settings, "downgrade", "0007_model_registry")
    run_migration(settings, "upgrade")
    with Connection.connect(postgres_conninfo(settings)) as connection:
        assert connection.execute("SELECT id FROM models WHERE id=%s", (item["id"],)).fetchone() is not None
        assert connection.execute("SELECT count(*) FROM model_call_logs").fetchone() == (0,)
    configured = settings.model_copy(update={"model_tokenizers_config_ref": None})
    # Missing Provider secrets leave the call entry disabled while registry pages remain available.
    assert create_app(configured).state.model_gateway is None
    configured = configured.model_copy(update={"provider_secrets_config_ref": tmp_path / "provider-keys.json"})
    assert isinstance(create_app(configured).state.model_gateway, ProductionModelGateway)


def test_live_registry_disable_and_identity_revocation_withhold_output_but_retain_usage(
    providers: ProviderFixture,
    tmp_path: Path,
) -> None:
    item = model(providers)
    service = gateway(providers, tmp_path)
    for target, code in (("model", ModelErrorCode.MODEL_DISABLED), ("provider", ModelErrorCode.PROVIDER_DISABLED)):
        path = (
            f"/api/v1/admin/models/{item['id']}"
            if target == "model"
            else f"/api/v1/admin/providers/{item['provider_id']}"
        )
        current = providers.admin.get(path).json()
        changed: list[dict[str, object]] = []

        def disable(
            selected_path: str = path,
            version: object = current["config_version"],
            changes: list[dict[str, object]] = changed,
        ) -> None:
            result = providers.write("PATCH", selected_path, expected_config_version=version, status="DISABLED")
            assert result.status_code == 200, result.text
            changes.append(result.json())

        service.executor = ControlledExecutor(disable)
        request = chat_request(item)
        with pytest.raises(ModelCallRefusedError) as caught:
            asyncio.run(service.invoke(ADMIN, token(providers), request))
        assert caught.value.code is code
        result = providers.write("PATCH", path, expected_config_version=changed[0]["config_version"], status="ACTIVE")
        assert result.status_code == 200, result.text
        if target == "model":
            item = result.json()
        with Connection.connect(postgres_conninfo(providers.rbac.auth.settings)) as connection:
            record = connection.execute(
                "SELECT error_code,usage FROM model_call_logs WHERE request_id=%s", (request.request_id,)
            ).fetchone()
            assert record is not None and record[0] == code.value and record[1]["source"] == "REPORTED"

    def revoke_identity() -> None:
        with Connection.connect(postgres_conninfo(providers.rbac.auth.settings)) as connection:
            connection.execute(
                "UPDATE identities SET status='DISABLED' WHERE id=%s", (providers.rbac.auth.identity_id,)
            )

    service.executor = ControlledExecutor(revoke_identity)
    with pytest.raises(ModelCallRefusedError) as caught:
        asyncio.run(service.invoke(ADMIN, token(providers), chat_request(item)))
    assert caught.value.code is ModelErrorCode.ACCESS_DENIED


def test_hosted_calls_ignore_tpm_and_keep_unknown_usage_without_token_reservations(
    providers: ProviderFixture, tmp_path: Path
) -> None:
    from app.modules.model_gateway.domain.contracts import ModelUsage, UsageSource

    item = model(providers, tpm_limit=1)
    assert item["tokenizer_version"] is None
    service = gateway(providers, tmp_path)
    service.journal.settings = service.journal.settings.model_copy(update={"model_default_tpm_limit": 1})

    class NoUsageExecutor(ControlledExecutor):
        async def invoke(
            self, call: PreparedModelCall, *, credential: SecretStr, proxy_url: SecretStr | None = None
        ) -> ModelResponse:
            result = await super().invoke(call, credential=credential, proxy_url=proxy_url)
            return result.model_copy(
                update={
                    "usage": ModelUsage(
                        input_tokens=None,
                        output_tokens=None,
                        total_tokens=None,
                        source=UsageSource.UNAVAILABLE,
                    )
                }
            )

    service.executor = NoUsageExecutor()
    for _ in range(2):
        result = asyncio.run(service.invoke(ADMIN, token(providers), chat_request(item)))
        assert result.usage.source is UsageSource.UNAVAILABLE
    with Connection.connect(postgres_conninfo(providers.rbac.auth.settings)) as connection:
        rows = connection.execute("SELECT reserved_tokens,admission_limits,usage FROM model_call_logs").fetchall()
        assert len(rows) == 2
        assert all(row[0] is None and "tpm" not in row[1] for row in rows)
        assert all(row[2]["total_tokens"] is None and row[2]["source"] == "UNAVAILABLE" for row in rows)


def test_optional_tokenizer_metadata_keeps_immutable_history_and_refuses_lossy_downgrade(
    providers: ProviderFixture, tmp_path: Path
) -> None:
    from sqlalchemy.exc import IntegrityError

    item = model(providers, tokenizer_version="legacy-tokenizer")
    path = f"/api/v1/admin/models/{item['id']}"
    renamed = providers.write("PATCH", path, expected_config_version=item["config_version"], display_name="Renamed")
    assert renamed.status_code == 200 and renamed.json()["tokenizer_version"] == "legacy-tokenizer"
    cleared = providers.write(
        "PATCH", path, expected_config_version=renamed.json()["config_version"], tokenizer_version=None
    )
    assert cleared.status_code == 200 and cleared.json()["tokenizer_version"] is None
    settings = providers.rbac.auth.settings
    with Connection.connect(postgres_conninfo(settings)) as connection:
        versions = connection.execute(
            "SELECT configuration->>'tokenizer_version' FROM model_config_versions WHERE model_id=%s ORDER BY created_at",
            (item["id"],),
        ).fetchall()
        assert [row[0] for row in versions] == ["legacy-tokenizer", "legacy-tokenizer", None]
    service = gateway(providers, tmp_path)
    service.executor = ControlledExecutor()
    asyncio.run(service.invoke(ADMIN, token(providers), chat_request(cleared.json())))
    with pytest.raises(IntegrityError):
        run_migration(settings, "downgrade", "0008_model_call_journal")
    assert "0009_optional_model_tokenizer" in run_migration(settings, "current")
    assert providers.admin.get(path).json()["tokenizer_version"] is None
    with Connection.connect(postgres_conninfo(settings)) as connection:
        assert connection.execute("SELECT count(*) FROM model_call_logs").fetchone() == (1,)
