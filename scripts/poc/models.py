"""Inspect local Model Gateway readiness, or run two bounded calls through its production Facade."""

import argparse
import asyncio
import getpass
import os
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from app.adapters.postgres import postgres_transaction
from app.core.authentication import create_iam_services
from app.core.config import Settings, load_settings
from app.core.model_registry import create_model_registry
from app.core.provider_registry import create_provider_registry
from app.modules.knowledge_base.domain.contracts import EmbeddingBinding
from app.modules.model_gateway.application.facts import ModelCallScope
from app.modules.model_gateway.domain.contracts import (
    ChatMessage,
    ChatRequest,
    EmbeddingRequest,
    ModelCallRequest,
    ModelCapability,
    ModelGateway,
    ModelRequest,
    RegistryStatus,
    StoredModelConfig,
    StoredProvider,
    UsageSource,
)
from app.modules.model_gateway.domain.runtime import ModelCallRefusedError, ModelExecutionError
from app.modules.model_gateway.infrastructure.postgres_models import PostgresModelRegistryRepository
from app.modules.model_gateway.infrastructure.tokenizers import LocalModelTokenMeter
from pydantic import BaseModel, ConfigDict, Field, JsonValue

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / ".poc-results/models"


class Issue(BaseModel):
    model_config = ConfigDict(frozen=True)
    code: str
    operation: str | None = None
    model_id: UUID | None = None


class CallEvidence(BaseModel):
    operation: str
    model_id: UUID
    config_version: str
    request_id: UUID
    trace_id: str
    status: Literal["SUCCEEDED", "FAILED"]
    error_code: str | None = None
    outcome_unknown: bool = False
    usage: dict[str, JsonValue] | None = None
    elapsed_ms: float | None = None
    journal_verified: bool = False


class Report(BaseModel):
    poc_id: str = "POC-04"
    run_id: UUID = Field(default_factory=uuid4)
    started_at: datetime
    finished_at: datetime | None = None
    status: Literal["BLOCKED", "READY", "SMOKE_PASS", "FAIL"] = "BLOCKED"
    migration: str | None = None
    issues: list[Issue] = Field(default_factory=list[Issue])
    calls: list[CallEvidence] = Field(default_factory=list[CallEvidence])
    qualification: str = (
        "Readiness or nonstreaming Chat/Embedding smoke only; not full POC-04 or P2-02 acceptance. "
        "No Reranker, streaming, load, failure injection or business Chat/Worker acceptance."
    )


@dataclass(frozen=True)
class Inventory:
    migration: str | None
    journal_available: bool
    models: tuple[StoredModelConfig, ...] = field(repr=False)
    providers: Mapping[UUID, StoredProvider | None] = field(repr=False)


@dataclass(frozen=True)
class Selection:
    operation: Literal["chat", "embedding"]
    model: StoredModelConfig = field(repr=False)


async def inventory(settings: Settings) -> Inventory:
    """Only registry metadata, never encrypted or plaintext credential rows; no locks or writes."""
    async with postgres_transaction(settings) as connection:
        await connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        await connection.execute("SET LOCAL statement_timeout='5s'")
        revision = await (await connection.execute("SELECT version_num FROM alembic_version")).fetchone()
        journal = await (await connection.execute("SELECT to_regclass('model_call_logs') IS NOT NULL")).fetchone()
        repository = PostgresModelRegistryRepository(connection)
        models: list[StoredModelConfig] = []
        page = 1
        while True:
            result = await repository.models(
                provider_id=None, page=page, page_size=100, name=None, status=None, capability=None
            )
            models.extend(result.items)
            if len(models) >= result.total:
                break
            page += 1
        providers = {model.provider_id: await repository.provider(model.provider_id) for model in models}
    return Inventory(str(revision[0]) if revision else None, bool(journal and journal[0]), tuple(models), providers)


def select_models(
    items: Inventory, report: Report, chat_id: UUID | None, embedding_id: UUID | None
) -> tuple[Selection, ...]:
    selected: list[Selection] = []
    options: tuple[tuple[Literal["chat", "embedding"], ModelCapability, UUID | None], ...] = (
        ("chat", ModelCapability.CHAT, chat_id),
        ("embedding", ModelCapability.EMBEDDING, embedding_id),
    )
    for operation, capability, selected_id in options:
        candidates = [
            model
            for model in items.models
            if capability in model.capabilities
            and model.status is RegistryStatus.ACTIVE
            and (model.id == selected_id if selected_id else operation != "chat" or model.is_default)
        ]
        if len(candidates) != 1:
            report.issues.append(Issue(code="SELECT_ONE_ACTIVE_MODEL", operation=operation, model_id=selected_id))
        else:
            selected.append(Selection(operation, candidates[0]))
    return tuple(selected)


def smoke_request(selection: Selection) -> ModelRequest:
    model = selection.model
    fields = ModelCallRequest(
        request_id=uuid4(),
        trace_id=uuid4().hex,
        model_id=model.id,
        config_version=model.config_version,
        deadline_at=datetime.now(UTC) + timedelta(seconds=30),
    ).model_dump()
    if selection.operation == "chat":
        return ChatRequest(
            **fields,
            messages=(ChatMessage(role="user", content="Reply with OK."),),
            max_output_tokens=min(16, model.max_output_tokens or 16),
        )
    assert model.embedding_dimension is not None
    return EmbeddingRequest(
        **fields,
        texts=("Model Gateway smoke check.", "Embedding batch check."),
        input_type="document",
        binding=EmbeddingBinding(
            embedding_model_id=model.id,
            config_version=model.config_version,
            dimensions=model.embedding_dimension,
        ),
    )


async def preflight(
    settings: Settings, items: Inventory, report: Report, chat_id: UUID | None, embedding_id: UUID | None
) -> tuple[Selection, ...]:
    report.migration = items.migration
    if not items.journal_available:
        report.issues.append(Issue(code="JOURNAL_MIGRATION_REQUIRED"))
    iam = create_iam_services(settings)
    if iam.rbac is None:
        report.issues.append(Issue(code="AUTHORIZATION_CONFIG_MISSING"))
    if settings.provider_secrets_config_ref is None:
        report.issues.append(Issue(code="PROVIDER_SECRET_CONFIG_MISSING"))
    else:
        # Validate deployment encryption keys without decrypting any provider credential.
        create_provider_registry(settings, iam.rbac)
    selected = select_models(items, report, chat_id, embedding_id)
    meter: LocalModelTokenMeter | None = None
    if settings.model_tokenizers_config_ref is None:
        report.issues.append(Issue(code="TOKENIZER_CONFIG_MISSING"))
    else:
        try:
            meter = LocalModelTokenMeter(settings.model_tokenizers_config_ref)
        except Exception:
            report.issues.append(Issue(code="TOKENIZER_CONFIG_INVALID"))
    for selection in selected:
        model, operation = selection.model, selection.operation
        codes: list[str] = []
        provider = items.providers.get(model.provider_id)
        if provider is None or provider.status is not RegistryStatus.ACTIVE:
            codes.append("PROVIDER_NOT_ACTIVE")
        else:
            if provider.provider_type != "openai_compatible":
                codes.append("PROVIDER_ADAPTER_UNSUPPORTED")
            if (
                provider.base_url.scheme != "https"
                or provider.base_url.host not in settings.model_provider_allowed_hosts
            ):
                codes.append("PROVIDER_ENDPOINT_NOT_APPROVED")
            if provider.credential_ref is None or provider.credential_ref.environment != settings.environment:
                codes.append("PROVIDER_CREDENTIAL_NOT_CONFIGURED")
        if operation == "embedding" and (model.max_batch_size or 0) < 2:
            codes.append("EMBEDDING_BATCH_TOO_SMALL")
        if meter is not None:
            try:
                measurement = await meter.measure(smoke_request(selection), model)
                if max(measurement.input_tokens) > model.max_input_tokens:
                    codes.append("INPUT_TOKEN_LIMIT")
                if operation == "chat" and sum(measurement.input_tokens) + min(16, model.max_output_tokens or 16) > (
                    model.context_window or 0
                ):
                    codes.append("CONTEXT_TOKEN_LIMIT")
            except ModelCallRefusedError:
                codes.append("MODEL_TOKENIZER_NOT_READY")
        report.issues.extend(Issue(code=code, operation=operation, model_id=model.id) for code in codes)
    report.status = "BLOCKED" if report.issues else "READY"
    return selected


async def smoke(gateway: ModelGateway, models: tuple[Selection, ...], report: Report) -> None:
    """One attempt per operation. Persist safe evidence; never persist prompts, answers or vectors."""
    for selection in models:
        request = smoke_request(selection)
        evidence = CallEvidence(
            operation=request.operation,
            model_id=request.model_id,
            config_version=request.config_version,
            request_id=request.request_id,
            trace_id=request.trace_id,
            status="FAILED",
        )
        report.calls.append(evidence)
        try:
            response = await gateway.invoke(request)
        except ModelCallRefusedError as error:
            evidence.error_code = error.code.value
            break
        except ModelExecutionError as error:
            evidence.error_code = error.failure.code.value
            evidence.outcome_unknown = error.failure.outcome_unknown
            if error.failure.usage is not None:
                evidence.usage = error.failure.usage.model_dump(mode="json")
            break
        except BaseException:
            # Cancellation or a persistence outage cannot prove the provider did not execute.
            evidence.error_code = "OUTCOME_UNKNOWN"
            evidence.outcome_unknown = True
            raise
        evidence.status = "SUCCEEDED"
        evidence.usage = response.usage.model_dump(mode="json")
        evidence.elapsed_ms = response.elapsed_ms
        if (
            response.usage.source is not UsageSource.REPORTED
            or response.usage.input_tokens is None
            or response.usage.total_tokens is None
        ):
            report.issues.append(
                Issue(code="SUPPLIER_USAGE_NOT_REPORTED", operation=request.operation, model_id=request.model_id)
            )
    report.status = "FAIL"  # Becomes SMOKE_PASS only after durable rows are verified.


async def verify_journal(settings: Settings, report: Report) -> None:
    async with postgres_transaction(settings) as connection:
        await connection.execute("SET TRANSACTION READ ONLY")
        await connection.execute("SET LOCAL statement_timeout='5s'")
        for call in report.calls:
            row = await (
                await connection.execute(
                    "SELECT status,trace_id,model_id,config_version,usage FROM model_call_logs WHERE request_id=%s",
                    (call.request_id,),
                )
            ).fetchone()
            call.journal_verified = bool(
                row
                and row[0] == call.status
                and row[1] == call.trace_id
                and row[2] == call.model_id
                and row[3] == call.config_version
                and row[4] == call.usage
            )
    report.status = (
        "SMOKE_PASS"
        if len(report.calls) == 2
        and {call.operation for call in report.calls} == {"chat", "embedding"}
        and all(call.status == "SUCCEEDED" and call.journal_verified for call in report.calls)
        and not report.issues
        else "FAIL"
    )


def save_report(report: Report) -> Path:
    report.finished_at = datetime.now(UTC)
    OUTPUT.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = report.model_dump_json(indent=2) + "\n"
    target = OUTPUT / f"{report.run_id}.json"
    # Replace each report atomically with a private file; do not follow a prior report symlink.
    for path in (target, OUTPUT / "report.json"):
        with tempfile.NamedTemporaryFile(mode="w", dir=OUTPUT, delete=False) as temporary:
            temporary.write(payload)
        os.replace(temporary.name, path)
    return target


async def run(args: argparse.Namespace, report: Report) -> None:
    settings = load_settings()
    items = await inventory(settings)
    models = await preflight(settings, items, report, args.chat_model, args.embedding_model)
    if report.status != "READY" or not args.invoke:
        return
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        report.issues.append(Issue(code="INTERACTIVE_TERMINAL_REQUIRED"))
        report.status = "BLOCKED"
        return
    # The operator supplies a current, short-lived Admin access token via a hidden terminal prompt.
    # No synthetic session, identity or permission is created by this tool.
    token = getpass.getpass("Current Admin access token (hidden): ").strip()
    if not token:
        report.issues.append(Issue(code="ADMIN_ACCESS_TOKEN_REQUIRED"))
        report.status = "BLOCKED"
        return
    gateway = bind_gateway(settings, token)
    if gateway is None:
        report.issues.append(Issue(code="GATEWAY_NOT_CONFIGURED"))
        report.status = "BLOCKED"
        return
    await smoke(gateway, models, report)
    await verify_journal(settings, report)


def bind_gateway(settings: Settings, token: str) -> ModelGateway | None:
    # Import the SDK only after preflight and operator input; LiteLLM can fetch metadata on import.
    from app.core.model_gateway import create_model_gateway

    iam = create_iam_services(settings)
    _, secrets = create_provider_registry(settings, iam.rbac)
    gateway = create_model_gateway(settings, create_model_registry(settings, iam.rbac), secrets)
    return gateway.bind(ModelCallScope("admin"), token) if gateway is not None else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--invoke", action="store_true", help="After readiness passes, call Chat once and Embedding once"
    )
    parser.add_argument("--chat-model", type=UUID, help="Default: the active default Chat model")
    parser.add_argument("--embedding-model", type=UUID, help="Required if more than one Embedding model is active")
    args = parser.parse_args(argv)
    report = Report(started_at=datetime.now(UTC))
    try:
        asyncio.run(run(args, report))
    except (KeyboardInterrupt, EOFError):
        report.status = "FAIL"
        report.issues.append(Issue(code="OPERATOR_CANCELLED"))
    except Exception:
        # Never echo DB connection strings, file validation inputs or supplier exception bodies.
        report.status = "FAIL"
        report.issues.append(Issue(code="PREFLIGHT_OR_RUNTIME_UNAVAILABLE"))
    path = save_report(report)
    print(f"POC-04 {report.status}; evidence: {path.relative_to(ROOT)}")
    for issue in report.issues:
        print(f"  {issue.code}" + (f" ({issue.operation}: {issue.model_id})" if issue.operation else ""))
    return 0 if report.status in {"READY", "SMOKE_PASS"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
