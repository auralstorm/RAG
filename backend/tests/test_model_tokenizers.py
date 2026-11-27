"""Use a real local tokenizer artifact and explicit Chat serialization, without downloads."""

import hashlib
import json
from pathlib import Path

import pytest
from app.modules.model_gateway.domain.contracts import ModelErrorCode, ModelOperation, model_request_hash
from app.modules.model_gateway.domain.runtime import ModelCallRefusedError
from app.modules.model_gateway.infrastructure.tokenizers import LocalModelTokenMeter
from tests.test_model_gateway_contracts import scenario
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace


def install_tokenizer(
    path: Path,
    *,
    chat_template: str | None = "{% for m in messages %}{{ m.role }} {{ m.content }} {% endfor %}assistant",
) -> Path:
    tokenizer = Tokenizer(WordLevel({"[UNK]": 0, "user": 1, "assistant": 2, "hello": 3}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = Whitespace()
    tokenizer.enable_truncation(1)  # type: ignore[reportUnknownMemberType] -- Installed SDK stub has untyped kwargs.
    artifact = path / "tokenizer.json"
    tokenizer.save(str(artifact))
    config = path / "profiles.json"
    config.write_text(
        json.dumps(
            {
                "profiles": {
                    "tokenizer-v1": {
                        "path": artifact.name,
                        "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                        "chat_template": chat_template,
                    }
                }
            }
        )
    )
    return config


@pytest.mark.anyio
async def test_token_meter_retains_complete_chat_template_and_exact_request_hash(tmp_path: Path) -> None:
    request, _, facts = scenario()
    measured = await LocalModelTokenMeter(install_tokenizer(tmp_path)).measure(request, facts.model)
    assert measured.request_sha256 == model_request_hash(request)
    assert measured.input_tokens == (4,)  # user + Synthetic + prompt + assistant; no artifact truncation.


@pytest.mark.anyio
async def test_token_meter_measures_each_embedding_and_refuses_unknown_versions(tmp_path: Path) -> None:
    request, _, facts = scenario(ModelOperation.EMBEDDING)
    meter = LocalModelTokenMeter(install_tokenizer(tmp_path))
    measured = await meter.measure(request, facts.model)
    assert measured.input_tokens == (1, 1)
    with pytest.raises(ModelCallRefusedError) as caught:
        await meter.measure(request, facts.model.model_copy(update={"tokenizer_version": "not-installed"}))
    assert caught.value.code is ModelErrorCode.CONFIG_MISMATCH


@pytest.mark.anyio
async def test_chat_measurement_requires_model_specific_template(tmp_path: Path) -> None:
    request, _, facts = scenario()
    meter = LocalModelTokenMeter(install_tokenizer(tmp_path, chat_template=None))
    with pytest.raises(ModelCallRefusedError):
        await meter.measure(request, facts.model)


def test_modified_tokenizer_artifact_is_rejected_at_startup(tmp_path: Path) -> None:
    config = install_tokenizer(tmp_path)
    (tmp_path / "tokenizer.json").write_text("{}")
    with pytest.raises(ValueError, match="checksum"):
        LocalModelTokenMeter(config)
