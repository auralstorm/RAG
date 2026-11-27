"""POC readiness and evidence against real registry, sessions and journals; supplier IO is controlled."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.adapters.postgres import postgres_conninfo
from app.core.authentication import create_iam_services
from app.core.model_gateway import create_model_gateway
from app.core.model_registry import create_model_registry
from app.core.provider_registry import create_provider_registry
from app.modules.model_gateway.application.facts import ModelCallScope
from psycopg import Connection
from tests.test_auth_postgres import auth as auth
from tests.test_auth_postgres import postgres_settings as postgres_settings
from tests.test_model_runtime_postgres import ControlledExecutor, model, token
from tests.test_model_tokenizers import install_tokenizer
from tests.test_provider_registry_postgres import ProviderFixture
from tests.test_provider_registry_postgres import providers as providers
from tests.test_rbac_postgres import rbac as rbac

from scripts.poc.models import Report, inventory, preflight, smoke, verify_journal

pytestmark = pytest.mark.infrastructure


def test_poc_reads_without_mutation_and_requires_exact_durable_evidence(
    providers: ProviderFixture, tmp_path: Path
) -> None:
    model(providers)
    model(providers, embedding=True)
    settings = providers.rbac.auth.settings.model_copy(
        update={
            "provider_secrets_config_ref": tmp_path / "provider-keys.json",
            "model_tokenizers_config_ref": install_tokenizer(tmp_path),
            "model_provider_allowed_hosts": ["api.example.com"],
        }
    )

    def counts() -> tuple[int, int]:
        with Connection.connect(postgres_conninfo(settings)) as connection:
            row = connection.execute(
                "SELECT (SELECT count(*) FROM model_call_logs),(SELECT count(*) FROM audit_events)"
            ).fetchone()
            assert row is not None
            return row[0], row[1]

    async def execute() -> None:
        evidence = Report(started_at=datetime.now(UTC))
        before = counts()
        items = await inventory(settings)
        selected = await preflight(settings, items, evidence, None, None)
        assert evidence.status == "READY" and not evidence.calls
        assert counts() == before
        iam = create_iam_services(settings)
        _, secrets = create_provider_registry(settings, iam.rbac)
        gateway = create_model_gateway(settings, create_model_registry(settings, iam.rbac), secrets)
        assert gateway is not None
        executor = ControlledExecutor()
        gateway.executor = executor
        await smoke(gateway.bind(ModelCallScope("admin"), token(providers)), selected, evidence)
        assert len(executor.calls) == 2
        assert evidence.status == "FAIL"  # Durable facts have not yet been read back.
        await verify_journal(settings, evidence)
        assert evidence.status == "SMOKE_PASS"
        assert all(call.journal_verified for call in evidence.calls)
        assert "private-test-prompt" not in evidence.model_dump_json()
        with Connection.connect(postgres_conninfo(settings)) as connection:
            connection.execute(
                "UPDATE model_call_logs SET trace_id=%s WHERE request_id=%s",
                ("f" * 32, evidence.calls[0].request_id),
            )
        await verify_journal(settings, evidence)
        assert evidence.status == "FAIL" and not evidence.calls[0].journal_verified

    asyncio.run(execute())
