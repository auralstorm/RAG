"""Compose the production, scoped model Facade without exposing an unrestricted HTTP invocation API."""

from app.core.config import Settings
from app.modules.model_gateway.application.execution import ProviderCallResolver
from app.modules.model_gateway.application.facade import (
    AuthenticatedModelGateway,
    ModelCallExecutor,
    ModelGatewayFacade,
)
from app.modules.model_gateway.application.facts import ModelCallScope, ProductionModelCallFactsSource
from app.modules.model_gateway.application.models import ModelRegistryService
from app.modules.model_gateway.domain.contracts import ModelGateway, ModelRequest, ModelResponse
from app.modules.model_gateway.infrastructure.litellm_adapter import LiteLLMAdapter
from app.modules.model_gateway.infrastructure.postgres_runtime import PostgresModelCallJournal
from app.modules.model_gateway.infrastructure.tokenizers import LocalModelTokenMeter


class ProductionModelGateway:
    """Business callers choose a trusted scope; each invocation reloads authority from persistence."""

    def __init__(self, settings: Settings, models: ModelRegistryService, secrets: ProviderCallResolver) -> None:
        path = settings.model_tokenizers_config_ref
        if path is None:
            raise ValueError("Model Gateway requires an installed tokenizer configuration")
        self.models = models
        self.secrets = secrets
        self.meter = LocalModelTokenMeter(path)
        self.allowed_hosts = frozenset(settings.model_provider_allowed_hosts)
        self.executor: ModelCallExecutor = LiteLLMAdapter(allowed_hosts=self.allowed_hosts)
        self.journal = PostgresModelCallJournal(settings)

    async def invoke(self, scope: ModelCallScope, token: str, request: ModelRequest) -> ModelResponse:
        return await self.bind(scope, token).invoke(request)

    def bind(self, scope: ModelCallScope, token: str) -> ModelGateway:
        source = ProductionModelCallFactsSource(
            self.models.transactions,
            self.models.enforcer,
            self.meter,
            scope,
            allowed_hosts=self.allowed_hosts,
        )
        return AuthenticatedModelGateway(
            ModelGatewayFacade(source, self.secrets, self.executor, journal=self.journal),
            token,
        )


def create_model_gateway(
    settings: Settings,
    models: ModelRegistryService | None,
    secrets: ProviderCallResolver | None,
) -> ProductionModelGateway | None:
    if models is None or secrets is None or settings.model_tokenizers_config_ref is None:
        return None
    return ProductionModelGateway(settings, models, secrets)
