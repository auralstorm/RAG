"""Admin-only ModelConfig DTOs; runtime routing metadata never enters public model contracts."""

from decimal import Decimal
from typing import Literal, Self
from uuid import UUID

from app.api.schemas.common import HttpContract, PaginationQuery
from app.core.contracts import UtcTimestamp
from app.modules.model_gateway.domain.contracts import ModelCapability, ModelConfig, RegistryStatus
from app.modules.policy.domain.contracts import PolicyVersion
from pydantic import Field, model_validator


class ModelQuery(PaginationQuery):
    provider_id: UUID | None = None
    name: str | None = Field(default=None, max_length=128)
    status: RegistryStatus | None = None
    capability: ModelCapability | None = None


class ModelAdminView(ModelConfig):
    """Model management projection; visible only to principals with model.read."""

    vendor_model_key: str = Field(min_length=1, max_length=256, pattern=r"\S", repr=False)
    created_at: UtcTimestamp
    updated_at: UtcTimestamp


class ModelMutation(HttpContract):
    expected_policy_version: PolicyVersion
    confirm: Literal[True]


class ModelVersionMutation(ModelMutation):
    expected_config_version: UUID


class CreateModel(ModelMutation):
    vendor_model_key: str = Field(min_length=1, max_length=256, pattern=r"\S", repr=False)
    display_name: str = Field(min_length=1, max_length=128, pattern=r"\S")
    capabilities: frozenset[ModelCapability] = Field(min_length=1)
    tokenizer_version: str | None = Field(default=None, min_length=1, max_length=128, pattern=r"\S")
    max_input_tokens: int = Field(gt=0, strict=True)
    context_window: int | None = Field(default=None, gt=0, strict=True)
    max_output_tokens: int | None = Field(default=None, gt=0, strict=True)
    embedding_dimension: int | None = Field(default=None, gt=0, strict=True)
    max_batch_size: int | None = Field(default=None, gt=0, strict=True)
    rpm_limit: int | None = Field(default=None, gt=0, strict=True)
    tpm_limit: int | None = Field(default=None, gt=0, strict=True)
    max_concurrency: int | None = Field(default=None, gt=0, strict=True)
    status: RegistryStatus = RegistryStatus.ACTIVE
    is_default: bool = Field(default=False, strict=True)
    weight: Decimal = Field(default=Decimal("1"), gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def require_capability_limits(self) -> Self:
        ModelConfig.model_validate(
            {
                "id": UUID(int=1),
                "provider_id": UUID(int=2),
                "config_version": str(UUID(int=3)),
                "display_name": self.display_name,
                "status": RegistryStatus.ACTIVE,
                "capabilities": self.capabilities,
                "tokenizer_version": self.tokenizer_version,
                "max_input_tokens": self.max_input_tokens,
                "context_window": self.context_window,
                "max_output_tokens": self.max_output_tokens,
                "embedding_dimension": self.embedding_dimension,
                "max_batch_size": self.max_batch_size,
                "rpm_limit": self.rpm_limit,
                "tpm_limit": self.tpm_limit,
                "max_concurrency": self.max_concurrency,
                "is_default": self.is_default,
                "weight": self.weight,
                "schema_version": "1.0",
            }
        )
        return self


class UpdateModel(ModelVersionMutation):
    vendor_model_key: str | None = Field(default=None, min_length=1, max_length=256, pattern=r"\S", repr=False)
    display_name: str | None = Field(default=None, min_length=1, max_length=128, pattern=r"\S")
    status: RegistryStatus | None = None
    capabilities: frozenset[ModelCapability] | None = Field(default=None, min_length=1)
    tokenizer_version: str | None = Field(default=None, min_length=1, max_length=128, pattern=r"\S")
    max_input_tokens: int | None = Field(default=None, gt=0, strict=True)
    context_window: int | None = Field(default=None, gt=0, strict=True)
    max_output_tokens: int | None = Field(default=None, gt=0, strict=True)
    embedding_dimension: int | None = Field(default=None, gt=0, strict=True)
    max_batch_size: int | None = Field(default=None, gt=0, strict=True)
    rpm_limit: int | None = Field(default=None, gt=0, strict=True)
    tpm_limit: int | None = Field(default=None, gt=0, strict=True)
    max_concurrency: int | None = Field(default=None, gt=0, strict=True)
    is_default: bool | None = Field(default=None, strict=True)
    weight: Decimal | None = Field(default=None, gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def require_valid_update(self) -> Self:
        changed = self.model_fields_set - {"expected_policy_version", "expected_config_version", "confirm"}
        nullable = {"context_window", "max_output_tokens", "embedding_dimension", "max_batch_size", "tokenizer_version"}
        if not changed or any(getattr(self, field) is None and field not in nullable for field in changed):
            raise ValueError("Model update must include non-null changed fields")
        candidate = self.model_dump(exclude_unset=True)
        allowed = set(ModelConfig.model_fields) - {"schema_version", "id", "provider_id", "config_version"}
        current = {
            "id": UUID(int=1),
            "provider_id": UUID(int=2),
            "config_version": str(UUID(int=3)),
            "display_name": "Model",
            "status": RegistryStatus.ACTIVE,
            "capabilities": frozenset({ModelCapability.CHAT}),
            "tokenizer_version": str(UUID(int=4)),
            "max_input_tokens": 1,
            "context_window": 2,
            "max_output_tokens": 1,
            "embedding_dimension": None,
            "max_batch_size": None,
            "rpm_limit": None,
            "tpm_limit": None,
            "max_concurrency": None,
            "is_default": False,
            "weight": Decimal("1"),
        }
        current.update({key: value for key, value in candidate.items() if key in allowed})
        ModelConfig.model_validate(current)
        return self


class ModelPageResponse(HttpContract):
    items: list[ModelAdminView]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)

    @model_validator(mode="after")
    def require_page_bounds(self) -> Self:
        if len(self.items) > self.page_size or len(self.items) > self.total:
            raise ValueError("Model page exceeds its declared bounds")
        return self
