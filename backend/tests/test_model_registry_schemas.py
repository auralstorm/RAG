"""Model management DTOs enforce capability limits before persistence."""

from uuid import UUID

import pytest
from app.modules.model_gateway.api.model_schemas import CreateModel, UpdateModel
from app.modules.model_gateway.domain.contracts import ModelCapability
from pydantic import ValidationError


def test_create_model_requires_chat_limits_and_rejects_false_confirmation() -> None:
    payload = {
        "expected_policy_version": "policy-1",
        "confirm": True,
        "vendor_model_key": "vendor-model-v1",
        "display_name": "Chat model",
        "capabilities": ["chat", "streaming"],
        "tokenizer_version": str(UUID(int=10)),
        "max_input_tokens": 1000,
        "context_window": 4096,
        "max_output_tokens": 1024,
    }
    created = CreateModel.model_validate(payload)
    assert created.capabilities == {
        ModelCapability.CHAT,
        ModelCapability.STREAMING,
    }
    assert created.status.value == "ACTIVE"
    assert CreateModel.model_validate(payload | {"status": "DISABLED"}).status.value == "DISABLED"
    with pytest.raises(ValidationError):
        CreateModel.model_validate(payload | {"context_window": None})
    with pytest.raises(ValidationError):
        CreateModel.model_validate(payload | {"confirm": False})


def test_update_model_can_change_a_chat_profile_to_embedding() -> None:
    update = UpdateModel.model_validate(
        {
            "expected_policy_version": "policy-1",
            "expected_config_version": UUID(int=20),
            "confirm": True,
            "capabilities": ["embedding"],
            "context_window": None,
            "max_output_tokens": None,
            "embedding_dimension": 1024,
            "max_batch_size": 20,
        }
    )
    assert update.capabilities == {ModelCapability.EMBEDDING}

    with pytest.raises(ValidationError):
        UpdateModel.model_validate(
            {
                "expected_policy_version": "policy-1",
                "expected_config_version": UUID(int=20),
                "confirm": True,
                "capabilities": ["embedding"],
                "embedding_dimension": 1024,
                "max_batch_size": 20,
            }
        )
