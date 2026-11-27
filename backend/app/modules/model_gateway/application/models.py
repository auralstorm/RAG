"""Authorized ModelConfig CRUD with immutable version snapshots and audit."""

import hmac
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from ipaddress import IPv4Address, IPv6Address
from uuid import UUID, uuid4

from app.modules.audit.application.recording import security_event
from app.modules.audit.domain.contracts import AuditAction, AuditEvent, AuditResult, AuditSnapshot
from app.modules.audit.domain.recording import AuditContext
from app.modules.iam.domain.rbac import AuthorizationDenied, RbacConflict
from app.modules.iam.domain.sessions import AuthenticationDenied
from app.modules.model_gateway.domain.contracts import ModelCapability, RegistryStatus
from app.modules.model_gateway.domain.model_registry import (
    ModelConflict,
    ModelNotFound,
    ModelPage,
    ModelRegistryRepository,
    ModelRegistryTransaction,
    RegisteredModel,
)
from app.modules.policy.application.enforcement import Authority, PolicyEnforcer


@dataclass(frozen=True)
class ModelMutationContext:
    expected_version: str
    request_id: UUID
    trace_id: str
    csrf_token: str = field(repr=False)
    ip_address: IPv4Address | IPv6Address | None = field(default=None, repr=False)


class ModelRegistryService:
    def __init__(self, transactions: ModelRegistryTransaction, enforcer: PolicyEnforcer) -> None:
        self.transactions = transactions
        self.enforcer = enforcer

    async def denied_mutation(self, context: AuditContext, model_id: UUID | None = None) -> None:
        async with self.transactions() as repository:
            await repository.audit(
                security_event(
                    context,
                    AuditAction.MODEL_CHANGE,
                    AuditResult.DENIED,
                    object_id=model_id,
                )
            )

    @staticmethod
    def _snapshot(model: RegisteredModel) -> AuditSnapshot:
        return AuditSnapshot(
            enabled=model.status is RegistryStatus.ACTIVE,
            configuration_id=UUID(model.config_version),
        )

    @asynccontextmanager
    async def _write(
        self,
        token: str,
        context: ModelMutationContext,
        model_id: UUID | None,
    ) -> AsyncGenerator[tuple[ModelRegistryRepository, Authority], None]:
        failure: AuthenticationDenied | AuthorizationDenied | RbacConflict | ModelConflict | ModelNotFound | None = None
        authority: Authority | None = None
        async with self.transactions() as repository:
            current_version = await repository.policy_version(write=True)
            try:
                authority = await self.enforcer.load(repository, "admin", token, current_version)
                async with repository.savepoint():
                    self.enforcer.require(authority, "model.manage")
                    if not hmac.compare_digest(context.csrf_token, authority.session.csrf_token):
                        raise AuthorizationDenied()
                    if context.expected_version != current_version:
                        raise RbacConflict()
                    yield repository, authority
                    self.enforcer.require(authority, "model.manage")
            except (
                AuthenticationDenied,
                AuthorizationDenied,
                RbacConflict,
                ModelConflict,
                ModelNotFound,
            ) as error:
                failure = error
                result = (
                    AuditResult.FAILED
                    if isinstance(error, (RbacConflict, ModelConflict, ModelNotFound))
                    else AuditResult.DENIED
                )
                await repository.audit(
                    security_event(
                        AuditContext(context.request_id, context.trace_id, context.ip_address),
                        AuditAction.MODEL_CHANGE,
                        result,
                        actor_user_id=authority.session.user.id if authority is not None else None,
                        roles=tuple(item.role for item in authority.roles) if authority is not None else (),
                        object_id=model_id,
                    )
                )
        if failure is not None:
            raise failure

    async def list_models(
        self,
        token: str,
        *,
        provider_id: UUID | None,
        page: int,
        page_size: int,
        name: str | None,
        status: RegistryStatus | None,
        capability: ModelCapability | None,
    ) -> ModelPage:
        if page < 1 or not 1 <= page_size <= 100:
            raise ValueError("Model listing requires bounded pagination")
        async with self.transactions() as repository:
            authority = await self.enforcer.load(
                repository, "admin", token, await repository.policy_version(write=False)
            )
            self.enforcer.require(authority, "model.read")
            if provider_id is not None and await repository.provider(provider_id) is None:
                raise ModelNotFound()
            result = await repository.models(
                provider_id=provider_id,
                page=page,
                page_size=page_size,
                name=name,
                status=status,
                capability=capability,
            )
            self.enforcer.require(authority, "model.read")
            return result

    async def get_model(self, token: str, model_id: UUID) -> RegisteredModel:
        async with self.transactions() as repository:
            authority = await self.enforcer.load(
                repository, "admin", token, await repository.policy_version(write=False)
            )
            self.enforcer.require(authority, "model.read")
            model = await repository.model(model_id)
            self.enforcer.require(authority, "model.read")
            if model is None:
                raise ModelNotFound()
            return model

    async def create_model(
        self,
        token: str,
        context: ModelMutationContext,
        *,
        provider_id: UUID,
        vendor_model_key: str,
        display_name: str,
        capabilities: frozenset[ModelCapability],
        tokenizer_version: str | None,
        max_input_tokens: int,
        context_window: int | None,
        max_output_tokens: int | None,
        embedding_dimension: int | None,
        max_batch_size: int | None,
        rpm_limit: int | None,
        tpm_limit: int | None,
        max_concurrency: int | None,
        status: RegistryStatus,
        is_default: bool,
        weight: Decimal,
    ) -> RegisteredModel:
        async with self._write(token, context, None) as (repository, authority):
            if await repository.provider(provider_id, lock=True) is None:
                raise ModelNotFound()
            if is_default and await repository.has_active_default():
                raise ModelConflict()
            now = datetime.now(UTC)
            model = RegisteredModel.model_validate(
                {
                    "id": uuid4(),
                    "provider_id": provider_id,
                    "config_version": str(uuid4()),
                    "vendor_model_key": vendor_model_key,
                    "display_name": display_name,
                    "status": status,
                    "capabilities": capabilities,
                    "tokenizer_version": tokenizer_version,
                    "max_input_tokens": max_input_tokens,
                    "context_window": context_window,
                    "max_output_tokens": max_output_tokens,
                    "embedding_dimension": embedding_dimension,
                    "max_batch_size": max_batch_size,
                    "rpm_limit": rpm_limit,
                    "tpm_limit": tpm_limit,
                    "max_concurrency": max_concurrency,
                    "is_default": is_default,
                    "weight": weight,
                    "created_at": now,
                    "updated_at": now,
                }
            )
            await repository.create_model(model)
            await repository.audit(self._success_event(context, authority, None, model))
        return model

    async def update_model(
        self,
        token: str,
        context: ModelMutationContext,
        model_id: UUID,
        *,
        expected_config_version: UUID,
        changes: dict[str, object],
    ) -> RegisteredModel:
        async with self._write(token, context, model_id) as (repository, authority):
            current = await repository.model(model_id, lock=True)
            if current is None:
                raise ModelNotFound()
            if current.config_version != str(expected_config_version):
                raise ModelConflict()
            proposed_default = changes.get("is_default", current.is_default)
            if proposed_default and not current.is_default and await repository.has_active_default():
                raise ModelConflict()
            updated = RegisteredModel.model_validate(
                current.model_dump(mode="python")
                | changes
                | {"config_version": str(uuid4()), "updated_at": datetime.now(UTC)}
            )
            await repository.update_model(updated)
            await repository.audit(self._success_event(context, authority, current, updated))
        return updated

    async def delete_model(
        self,
        token: str,
        context: ModelMutationContext,
        model_id: UUID,
        expected_config_version: UUID,
    ) -> None:
        async with self._write(token, context, model_id) as (repository, authority):
            current = await repository.model(model_id, lock=True)
            if current is None:
                raise ModelNotFound()
            if current.config_version != str(expected_config_version):
                raise ModelConflict()
            archived = RegisteredModel.model_validate(
                current.model_dump(mode="python")
                | {
                    "status": RegistryStatus.DISABLED,
                    "is_default": False,
                    "config_version": str(uuid4()),
                    "updated_at": datetime.now(UTC),
                }
            )
            await repository.archive_model(archived)
            await repository.audit(self._success_event(context, authority, current, None))

    def _success_event(
        self,
        context: ModelMutationContext,
        authority: Authority,
        before: RegisteredModel | None,
        after: RegisteredModel | None,
    ) -> AuditEvent:
        target = after if after is not None else before
        return security_event(
            AuditContext(context.request_id, context.trace_id, context.ip_address),
            AuditAction.MODEL_CHANGE,
            AuditResult.SUCCEEDED,
            actor_user_id=authority.session.user.id,
            roles=tuple(item.role for item in authority.roles),
            object_id=target.id if target is not None else None,
            before=self._snapshot(before) if before is not None else None,
            after=self._snapshot(after) if after is not None else None,
        )
