"""Authorized Knowledge Base management use cases."""

import hmac
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from ipaddress import IPv4Address, IPv6Address
from uuid import UUID, uuid4

from app.modules.audit.application.recording import security_event
from app.modules.audit.domain.contracts import AuditAction, AuditEvent, AuditResult, AuditSnapshot
from app.modules.audit.domain.recording import AuditContext
from app.modules.iam.domain.rbac import AuthorizationDenied, RbacConflict
from app.modules.iam.domain.sessions import AuthenticationDenied
from app.modules.knowledge_base.domain.contracts import EmbeddingBinding, KnowledgeBase, KnowledgeBaseStatus
from app.modules.knowledge_base.domain.repository import (
    EmbeddingModel,
    KnowledgeBaseConflict,
    KnowledgeBaseNotFound,
    KnowledgeBasePage,
    KnowledgeBaseRecord,
    KnowledgeBaseRepository,
    KnowledgeBaseTransaction,
)
from app.modules.policy.application.enforcement import Authority, PolicyEnforcer


@dataclass(frozen=True)
class KnowledgeBaseMutationContext:
    expected_policy_version: str
    request_id: UUID
    trace_id: str
    csrf_token: str = field(repr=False)
    ip_address: IPv4Address | IPv6Address | None = field(default=None, repr=False)


class KnowledgeBaseService:
    """Manage KB metadata while enforcing current Admin policy and audit atomicity."""

    def __init__(
        self,
        transactions: KnowledgeBaseTransaction,
        enforcer: PolicyEnforcer,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.transactions = transactions
        self.enforcer = enforcer
        self.clock = clock or (lambda: datetime.now(UTC))

    @staticmethod
    def _require_global_manage(authority: Authority) -> None:
        """Require a trusted collection-level permission for create and global management."""
        if "kb.manage" not in authority.snapshot.permission_codes:
            raise AuthorizationDenied()

    async def denied_mutation(self, context: AuditContext, kb_id: UUID | None = None) -> None:
        """Record a failed origin/CSRF-bound mutation before returning its refusal."""
        async with self.transactions() as repository:
            await repository.audit(security_event(context, AuditAction.KB_CHANGE, AuditResult.DENIED, object_id=kb_id))

    @staticmethod
    def _snapshot(record: KnowledgeBaseRecord) -> AuditSnapshot:
        return AuditSnapshot(
            enabled=record.knowledge_base.status is KnowledgeBaseStatus.ACTIVE,
            configuration_id=UUID(record.knowledge_base.embedding.config_version),
        )

    @asynccontextmanager
    async def _write(
        self,
        token: str,
        context: KnowledgeBaseMutationContext,
        kb_id: UUID | None,
    ) -> AsyncGenerator[tuple[KnowledgeBaseRepository, Authority]]:
        failure: (
            AuthenticationDenied
            | AuthorizationDenied
            | RbacConflict
            | KnowledgeBaseConflict
            | KnowledgeBaseNotFound
            | None
        ) = None
        authority: Authority | None = None
        async with self.transactions() as repository:
            policy_version = await repository.policy_version(write=True)
            try:
                authority = await self.enforcer.load(repository, "admin", token, policy_version)
                async with repository.savepoint():
                    self._require_global_manage(authority)
                    if not hmac.compare_digest(context.csrf_token, authority.session.csrf_token):
                        raise AuthorizationDenied()
                    if context.expected_policy_version != policy_version:
                        raise RbacConflict()
                    yield repository, authority
                    self._require_global_manage(authority)
            except (
                AuthenticationDenied,
                AuthorizationDenied,
                RbacConflict,
                KnowledgeBaseConflict,
                KnowledgeBaseNotFound,
            ) as error:
                failure = error
                result = (
                    AuditResult.FAILED
                    if isinstance(error, (RbacConflict, KnowledgeBaseConflict, KnowledgeBaseNotFound))
                    else AuditResult.DENIED
                )
                await repository.audit(
                    security_event(
                        AuditContext(context.request_id, context.trace_id, context.ip_address),
                        AuditAction.KB_CHANGE,
                        result,
                        actor_user_id=authority.session.user.id if authority is not None else None,
                        roles=tuple(item.role for item in authority.roles) if authority is not None else (),
                        object_id=kb_id,
                    )
                )
        if failure is not None:
            raise failure

    def _success_event(
        self,
        context: KnowledgeBaseMutationContext,
        authority: Authority,
        before: KnowledgeBaseRecord | None,
        after: KnowledgeBaseRecord | None,
    ) -> AuditEvent:
        target = after if after is not None else before
        return security_event(
            AuditContext(context.request_id, context.trace_id, context.ip_address),
            AuditAction.KB_CHANGE,
            AuditResult.SUCCEEDED,
            actor_user_id=authority.session.user.id,
            roles=tuple(item.role for item in authority.roles),
            object_id=target.knowledge_base.id if target is not None else None,
            before=self._snapshot(before) if before is not None else AuditSnapshot(enabled=False),
            after=self._snapshot(after) if after is not None else AuditSnapshot(enabled=False),
        )

    async def list_knowledge_bases(
        self,
        token: str,
        *,
        page: int,
        page_size: int,
        name: str | None = None,
        status: KnowledgeBaseStatus | None = None,
    ) -> KnowledgeBasePage:
        if page < 1 or not 1 <= page_size <= 100:
            raise ValueError("Knowledge Base listing requires bounded pagination")
        async with self.transactions() as repository:
            authority = await self.enforcer.load(
                repository, "admin", token, await repository.policy_version(write=False)
            )
            visible_ids: tuple[UUID, ...] | None
            if "kb.manage" in authority.snapshot.permission_codes:
                visible_ids = None
            else:
                allowed: list[UUID] = []
                for kb_id in {grant.kb_id for grant in authority.snapshot.resource_grants}:
                    try:
                        self.enforcer.require(authority, "kb.read", kb_id=kb_id)
                    except AuthorizationDenied:
                        continue
                    allowed.append(kb_id)
                visible_ids = tuple(allowed)
            return await repository.knowledge_bases(
                visible_ids=visible_ids,
                page=page,
                page_size=page_size,
                name=name,
                status=status,
            )

    async def get_knowledge_base(self, token: str, kb_id: UUID) -> KnowledgeBaseRecord:
        async with self.transactions() as repository:
            authority = await self.enforcer.load(
                repository, "admin", token, await repository.policy_version(write=False)
            )
            if "kb.manage" not in authority.snapshot.permission_codes:
                self.enforcer.require(authority, "kb.read", kb_id=kb_id)
            record = await repository.knowledge_base(kb_id)
            if record is None:
                raise KnowledgeBaseNotFound()
            return record

    async def embedding_models(self, token: str) -> tuple[EmbeddingModel, ...]:
        async with self.transactions() as repository:
            authority = await self.enforcer.load(
                repository, "admin", token, await repository.policy_version(write=False)
            )
            self._require_global_manage(authority)
            return await repository.embedding_models()

    async def create_knowledge_base(
        self,
        token: str,
        context: KnowledgeBaseMutationContext,
        *,
        name: str,
        description: str,
        embedding_model_id: UUID,
    ) -> KnowledgeBaseRecord:
        async with self._write(token, context, None) as (repository, authority):
            model = await repository.embedding_model(embedding_model_id, lock=True)
            if model is None:
                raise KnowledgeBaseConflict()
            now = self.clock()
            record = KnowledgeBaseRecord(
                knowledge_base=KnowledgeBase(
                    id=uuid4(),
                    name=name,
                    description=description,
                    status=KnowledgeBaseStatus.ACTIVE,
                    embedding=EmbeddingBinding(
                        embedding_model_id=model.id,
                        config_version=model.config_version,
                        dimensions=model.dimensions,
                    ),
                    active_index_version_id=None,
                    created_by=authority.session.user.id,
                    created_at=now,
                    updated_at=now,
                ),
                embedding_model_name=model.name,
            )
            await repository.create_knowledge_base(record)
            await repository.audit(self._success_event(context, authority, None, record))
        return record

    async def update_knowledge_base(
        self,
        token: str,
        context: KnowledgeBaseMutationContext,
        kb_id: UUID,
        *,
        expected_updated_at: datetime,
        name: str | None,
        description: str | None,
        status: KnowledgeBaseStatus | None,
        embedding_model_id: UUID | None,
    ) -> KnowledgeBaseRecord:
        async with self._write(token, context, kb_id) as (repository, authority):
            current = await repository.knowledge_base(kb_id, lock=True)
            if current is None:
                raise KnowledgeBaseNotFound()
            if current.knowledge_base.updated_at != expected_updated_at:
                raise KnowledgeBaseConflict()
            if current.knowledge_base.status in {KnowledgeBaseStatus.DELETING, KnowledgeBaseStatus.DELETED}:
                raise KnowledgeBaseConflict()
            model = (
                await repository.embedding_model(embedding_model_id, lock=True)
                if embedding_model_id is not None
                else None
            )
            if embedding_model_id is not None and model is None:
                raise KnowledgeBaseConflict()
            if model is not None and current.knowledge_base.active_index_version_id is not None:
                raise KnowledgeBaseConflict()
            now = self.clock()
            kb = KnowledgeBase.model_validate(
                current.knowledge_base.model_dump(mode="python")
                | {
                    "name": name if name is not None else current.knowledge_base.name,
                    "description": description if description is not None else current.knowledge_base.description,
                    "status": status if status is not None else current.knowledge_base.status,
                    "embedding": (
                        EmbeddingBinding(
                            embedding_model_id=model.id,
                            config_version=model.config_version,
                            dimensions=model.dimensions,
                        )
                        if model is not None
                        else current.knowledge_base.embedding
                    ),
                    "updated_at": now,
                }
            )
            updated = KnowledgeBaseRecord(
                knowledge_base=kb,
                embedding_model_name=model.name if model is not None else current.embedding_model_name,
            )
            await repository.update_knowledge_base(updated)
            await repository.audit(self._success_event(context, authority, current, updated))
        return updated

    async def delete_knowledge_base(
        self,
        token: str,
        context: KnowledgeBaseMutationContext,
        kb_id: UUID,
        *,
        expected_updated_at: datetime,
    ) -> None:
        async with self._write(token, context, kb_id) as (repository, authority):
            current = await repository.knowledge_base(kb_id, lock=True)
            if current is None:
                raise KnowledgeBaseNotFound()
            if current.knowledge_base.updated_at != expected_updated_at:
                raise KnowledgeBaseConflict()
            if current.knowledge_base.status in {KnowledgeBaseStatus.DELETING, KnowledgeBaseStatus.DELETED}:
                raise KnowledgeBaseConflict()
            now = self.clock()
            deleting = KnowledgeBaseRecord(
                knowledge_base=KnowledgeBase.model_validate(
                    current.knowledge_base.model_dump(mode="python")
                    | {"status": KnowledgeBaseStatus.DELETING, "updated_at": now}
                ),
                embedding_model_name=current.embedding_model_name,
            )
            await repository.update_knowledge_base(deleting)
            await repository.audit(self._success_event(context, authority, current, deleting))
