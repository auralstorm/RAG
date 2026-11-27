"""Verify safe readiness, bounded execution and truthful evidence without supplier calls."""

import asyncio
import json
import stat
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from app.core.config import Settings
from app.modules.model_gateway.domain.contracts import (
    ChatRequest,
    EmbeddingRequest,
    ModelCapability,
    ModelErrorCode,
    ModelOperation,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    RegistryStatus,
)
from app.modules.model_gateway.domain.runtime import ModelCallRefusedError
from pydantic_settings import SettingsConfigDict
from tests.test_model_gateway_contracts import changed, response, scenario
from tests.test_model_tokenizers import install_tokenizer

from scripts.initialize_platform_auth import initialize as initialize_auth
from scripts.initialize_provider_secrets import initialize as initialize_secrets
from scripts.poc import models as poc


class PocSettings(Settings):
    model_config = SettingsConfigDict(env_file=None)


def configured(tmp_path: Path) -> tuple[Settings, poc.Inventory]:
    _, _, chat = scenario()
    _, _, embedding = scenario(ModelOperation.EMBEDDING)
    provider = changed(chat.provider, provider_type="openai_compatible")
    items = poc.Inventory(
        "0008_model_call_journal",
        True,
        (changed(chat.model, is_default=True), changed(embedding.model, id=UUID(int=42))),
        {provider.id: provider},
    )
    auth, secrets = tmp_path / "auth.json", tmp_path / "secrets.json"
    initialize_auth(auth)
    initialize_secrets(secrets)
    settings = PocSettings(
        environment="test",
        auth_platform_config_ref=auth,
        provider_secrets_config_ref=secrets,
        model_tokenizers_config_ref=install_tokenizer(tmp_path),
        model_provider_allowed_hosts=["model.example.test"],
    )
    return settings, items


def report() -> poc.Report:
    return poc.Report(started_at=datetime.now(UTC))


@pytest.mark.anyio
async def test_preflight_ready_is_not_supplier_acceptance(tmp_path: Path) -> None:
    settings, items = configured(tmp_path)
    evidence = report()
    selected = await poc.preflight(settings, items, evidence, None, None)
    assert [selection.operation for selection in selected] == ["chat", "embedding"]
    assert evidence.status == "READY" and not evidence.calls and not evidence.issues


def test_invoke_blocked_before_prompt_or_network(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings, items = configured(tmp_path)
    provider = next(iter(items.providers.values()))
    assert provider is not None
    items = replace(
        items,
        journal_available=False,
        providers={provider.id: changed(provider, provider_type="custom", base_url="https://other.example.test/")},
    )
    settings = settings.model_copy(update={"model_tokenizers_config_ref": None})

    async def inspect(_: Settings) -> poc.Inventory:
        return items

    def forbidden(*_args: object, **_kwargs: object) -> None:
        pytest.fail("Blocked preflight must not request a token or construct the execution Gateway")

    monkeypatch.setattr(poc, "load_settings", lambda: settings)
    monkeypatch.setattr(poc, "inventory", inspect)
    monkeypatch.setattr(poc.getpass, "getpass", forbidden)
    monkeypatch.setattr(poc, "bind_gateway", forbidden)
    monkeypatch.setattr(poc, "ROOT", tmp_path)
    monkeypatch.setattr(poc, "OUTPUT", tmp_path / "evidence")
    assert poc.main(["--invoke"]) == 1
    saved = json.loads((tmp_path / "evidence/report.json").read_text())
    assert saved["status"] == "BLOCKED" and saved["calls"] == []
    assert {issue["code"] for issue in saved["issues"]} == {
        "JOURNAL_MIGRATION_REQUIRED",
        "TOKENIZER_CONFIG_MISSING",
        "PROVIDER_ADAPTER_UNSUPPORTED",
        "PROVIDER_ENDPOINT_NOT_APPROVED",
    }
    assert "other.example.test" not in json.dumps(saved)


@pytest.mark.anyio
@pytest.mark.parametrize("problem", ["checksum", "template", "version"])
async def test_preflight_rejects_invalid_or_unmatched_tokenizer(tmp_path: Path, problem: str) -> None:
    settings, items = configured(tmp_path)
    assert settings.model_tokenizers_config_ref is not None
    path = settings.model_tokenizers_config_ref
    payload = json.loads(path.read_text())
    if problem == "checksum":
        payload["profiles"]["tokenizer-v1"]["sha256"] = "0" * 64
    elif problem == "template":
        payload["profiles"]["tokenizer-v1"]["chat_template"] = None
    else:
        payload["profiles"]["other-version"] = payload["profiles"].pop("tokenizer-v1")
    path.write_text(json.dumps(payload))
    evidence = report()
    await poc.preflight(settings, items, evidence, None, None)
    assert evidence.status == "BLOCKED"
    assert {issue.code for issue in evidence.issues} == {
        "TOKENIZER_CONFIG_INVALID" if problem == "checksum" else "MODEL_TOKENIZER_NOT_READY"
    }
    if problem == "template":
        assert {issue.operation for issue in evidence.issues} == {"chat"}


def test_ambiguous_model_requires_explicit_selection_and_disabled_is_rejected(tmp_path: Path) -> None:
    _, items = configured(tmp_path)
    second = changed(items.models[1], id=UUID(int=43))
    items = replace(items, models=(*items.models, second))
    evidence = report()
    assert len(poc.select_models(items, evidence, None, None)) == 1
    assert evidence.issues[0].code == "SELECT_ONE_ACTIVE_MODEL"
    selected = poc.select_models(items, report(), None, second.id)
    assert selected[1].model.id == second.id
    items = replace(items, models=(items.models[0], changed(second, status=RegistryStatus.DISABLED)))
    assert len(poc.select_models(items, report(), None, second.id)) == 1


def test_multicapability_model_still_generates_two_distinct_operation_requests(tmp_path: Path) -> None:
    _, items = configured(tmp_path)
    hybrid = changed(
        items.models[0],
        capabilities=frozenset({ModelCapability.CHAT, ModelCapability.EMBEDDING}),
        embedding_dimension=3,
        max_batch_size=2,
    )
    selected = poc.select_models(replace(items, models=(hybrid,)), report(), None, None)
    requests = tuple(poc.smoke_request(selection) for selection in selected)
    assert isinstance(requests[0], ChatRequest) and requests[0].max_output_tokens <= 16
    assert not requests[0].stream
    assert isinstance(requests[1], EmbeddingRequest) and len(requests[1].texts) == 2
    assert requests[1].binding.embedding_model_id == hybrid.id
    assert requests[0].request_id != requests[1].request_id
    assert requests[0].deadline_at <= datetime.now(UTC) + timedelta(seconds=30)


class ControlledGateway:
    def __init__(self, error: BaseException | None = None) -> None:
        self.error = error
        self.requests: list[ModelRequest] = []

    async def invoke(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return response(request)

    async def stream(self, request: ChatRequest) -> AsyncIterator[ModelStreamEvent]:
        raise AssertionError("POC smoke must not use streaming")
        yield  # pragma: no cover -- Retain async iterator protocol.


@pytest.mark.anyio
async def test_smoke_does_not_claim_success_before_durable_verification(tmp_path: Path) -> None:
    _, items = configured(tmp_path)
    evidence, gateway = report(), ControlledGateway()
    await poc.smoke(gateway, poc.select_models(items, evidence, None, None), evidence)
    assert len(gateway.requests) == 2
    assert evidence.status == "FAIL" and all(call.status == "SUCCEEDED" for call in evidence.calls)
    payload = evidence.model_dump_json()
    assert "Reply with" not in payload and "answer" not in payload and "vectors" not in payload
    assert "synthetic/private-vendor-key" not in payload


@pytest.mark.anyio
async def test_refusal_and_unknown_error_stop_without_retry(tmp_path: Path) -> None:
    _, items = configured(tmp_path)
    selected = poc.select_models(items, report(), None, None)
    evidence = report()
    gateway = ControlledGateway(ModelCallRefusedError(ModelErrorCode.RATE_LIMITED))
    await poc.smoke(gateway, selected, evidence)
    assert len(gateway.requests) == 1 and evidence.calls[0].error_code == "RATE_LIMITED"
    evidence, gateway = report(), ControlledGateway(asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        await poc.smoke(gateway, selected, evidence)
    assert len(gateway.requests) == 1 and evidence.calls[0].outcome_unknown
    assert evidence.calls[0].error_code == "OUTCOME_UNKNOWN"


def test_unexpected_error_is_redacted_and_reports_stay_private(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = "synthetic-private-credential-in-error"
    monkeypatch.setattr(poc, "ROOT", tmp_path)
    monkeypatch.setattr(poc, "OUTPUT", tmp_path / "evidence")

    async def broken(_: object, _report: poc.Report) -> None:
        raise RuntimeError(raw)

    monkeypatch.setattr(poc, "run", broken)
    assert poc.main([]) == 1
    files = list((tmp_path / "evidence").glob("*.json"))
    assert len(files) == 2
    for path in files:
        assert raw not in path.read_text()
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert json.loads(path.read_text())["status"] == "FAIL"
