"""Load current registry and session/KB policy facts for a server-selected call scope."""

from dataclasses import dataclass
from uuid import UUID

from app.modules.iam.domain.rbac import AuthorizationDenied
from app.modules.iam.domain.sessions import Application, AuthenticationDenied
from app.modules.model_gateway.application.facade import ModelCallAuthority
from app.modules.model_gateway.application.invocation import ModelCallRefusedError
from app.modules.model_gateway.domain.contracts import (
    ChatRequest,
    ModelCallFacts,
    ModelErrorCode,
    ModelOperation,
    ModelRequest,
    PreparedModelCall,
)
from app.modules.model_gateway.domain.model_registry import ModelRegistryTransaction
from app.modules.model_gateway.domain.runtime import ModelTokenMeter
from app.modules.policy.application.enforcement import PolicyEnforcer


@dataclass(frozen=True)
class ModelCallScope:
    """Application/KB selected by the business use case, never from a model request body."""

    application: Application
    kb_id: UUID | None = None

    def __post_init__(self) -> None:
        if self.application not in ("chat", "admin") or self.application == "chat" and self.kb_id is None:
            raise ValueError("Chat model calls require a server-selected KB")


class ProductionModelCallFactsSource:
    def __init__(
        self,
        transactions: ModelRegistryTransaction,
        enforcer: PolicyEnforcer,
        meter: ModelTokenMeter,
        scope: ModelCallScope,
        *,
        allowed_hosts: frozenset[str],
        max_request_bytes: int = 1_048_576,
    ) -> None:
        self.transactions = transactions
        self.enforcer = enforcer
        self.meter = meter
        self.scope = scope
        self.allowed_hosts = frozenset(host.lower().rstrip(".") for host in allowed_hosts)
        self.max_request_bytes = max_request_bytes

    async def resolve(self, token: str, request: ModelRequest) -> ModelCallAuthority:
        try:
            return await self._resolve(token, request)
        except (AuthenticationDenied, AuthorizationDenied):
            raise ModelCallRefusedError(ModelErrorCode.ACCESS_DENIED) from None

    async def _resolve(self, token: str, request: ModelRequest) -> ModelCallAuthority:
        if len(request.model_dump_json().encode()) > self.max_request_bytes:
            raise ModelCallRefusedError(ModelErrorCode.INVALID_REQUEST)
        async with self.transactions() as repository:
            version = await repository.policy_version(write=False)
            authority = await self.enforcer.load(repository, self.scope.application, token, version)
            if self.scope.application == "admin":
                self.enforcer.require(authority, "model.manage")
            else:
                self.enforcer.require(authority, "kb.read", kb_id=self.scope.kb_id)
            model = await repository.model(request.model_id)
            if model is None:
                raise ModelCallRefusedError(ModelErrorCode.ACCESS_DENIED)
            # Chat cannot use registry IDs to select nondefault or background ingestion models.
            if self.scope.application == "chat" and (not isinstance(request, ChatRequest) or not model.is_default):
                raise ModelCallRefusedError(ModelErrorCode.ACCESS_DENIED)
            provider = await repository.provider(model.provider_id)
            if provider is None:
                raise ModelCallRefusedError(ModelErrorCode.PROVIDER_DISABLED)

        measurement = await self.meter.measure(request, model)
        url = provider.base_url
        return ModelCallAuthority(
            context=authority.context,
            facts=ModelCallFacts(
                authorization=authority.snapshot,
                provider=provider,
                model=model,
                allowed_model_ids=frozenset({model.id}),
                allowed_operations=frozenset(
                    {ModelOperation.CHAT}
                    if self.scope.application == "chat"
                    else {ModelOperation.CHAT, ModelOperation.EMBEDDING}
                ),
                measurement=measurement,
                capabilities_verified=provider.provider_type == "openai_compatible",
                endpoint_approved=url.scheme == "https" and (url.host or "").lower().rstrip(".") in self.allowed_hosts,
                # Eligibility only: Facade must acquire the journal's atomic reservation before IO.
                admission_allowed=True,
                max_attempts=1,
            ),
        )

    async def refresh(self, token: str, call: PreparedModelCall) -> ModelCallAuthority:
        return await self.resolve(token, call.request)
