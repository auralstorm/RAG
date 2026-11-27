"""Measure with explicitly installed, checksummed tokenizer artifacts; never download or guess."""

import asyncio
import hashlib
from dataclasses import dataclass
from pathlib import Path

from app.modules.model_gateway.domain.contracts import (
    ChatRequest,
    EmbeddingRequest,
    ModelErrorCode,
    ModelRequest,
    StoredModelConfig,
    TokenMeasurement,
    model_request_hash,
)
from app.modules.model_gateway.domain.runtime import ModelCallRefusedError
from jinja2 import StrictUndefined, TemplateError
from jinja2.sandbox import ImmutableSandboxedEnvironment
from pydantic import BaseModel, ConfigDict, Field
from tokenizers import Tokenizer


class TokenizerProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    path: Path
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    # Trusted model-specific serialization, including roles and generation prefix.
    chat_template: str | None = Field(default=None, min_length=1)


class TokenizerConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    profiles: dict[str, TokenizerProfile] = Field(min_length=1)


@dataclass(frozen=True)
class InstalledTokenizer:
    tokenizer: Tokenizer
    chat_template: str | None


class LocalModelTokenMeter:
    """Version labels must exactly match registry tokenizer_version; chat templates are mandatory for Chat."""

    def __init__(self, configuration_path: Path) -> None:
        config = TokenizerConfiguration.model_validate_json(configuration_path.read_bytes())
        self.profiles: dict[str, InstalledTokenizer] = {}
        for version, profile in config.profiles.items():
            path = profile.path if profile.path.is_absolute() else configuration_path.parent / profile.path
            artifact = path.read_bytes()
            if hashlib.sha256(artifact).hexdigest() != profile.sha256:
                raise ValueError("Installed tokenizer checksum does not match its trusted profile")
            tokenizer = Tokenizer.from_str(artifact.decode())
            # Limits are enforced on the complete input; artifact-level truncation must not hide it.
            tokenizer.no_truncation()
            tokenizer.no_padding()
            self.profiles[version] = InstalledTokenizer(tokenizer, profile.chat_template)

    async def measure(self, request: ModelRequest, model: StoredModelConfig) -> TokenMeasurement:
        profile = self.profiles.get(model.tokenizer_version) if model.tokenizer_version else None
        if profile is None:
            raise ModelCallRefusedError(ModelErrorCode.CONFIG_MISMATCH)
        return await asyncio.to_thread(self._measure, profile, request, model)

    @staticmethod
    def _measure(profile: InstalledTokenizer, request: ModelRequest, model: StoredModelConfig) -> TokenMeasurement:
        if isinstance(request, ChatRequest):
            if profile.chat_template is None:
                raise ModelCallRefusedError(ModelErrorCode.CONFIG_MISMATCH)
            try:
                template = ImmutableSandboxedEnvironment(autoescape=False, undefined=StrictUndefined).from_string(
                    profile.chat_template
                )
                rendered = template.render(
                    messages=[{"role": message.role, "content": message.content} for message in request.messages],
                    add_generation_prompt=True,
                )
            except TemplateError:
                raise ModelCallRefusedError(ModelErrorCode.CONFIG_MISMATCH) from None
            texts = (rendered,)
            add_special_tokens = False  # The chat template owns BOS/EOS and generation tokens.
        elif isinstance(request, EmbeddingRequest):
            texts = request.texts
            add_special_tokens = True
        else:
            raise ModelCallRefusedError(ModelErrorCode.CAPABILITY_UNSUPPORTED)
        counts = tuple(len(profile.tokenizer.encode(text, add_special_tokens=add_special_tokens).ids) for text in texts)
        if any(count <= 0 for count in counts):
            raise ModelCallRefusedError(ModelErrorCode.INVALID_REQUEST)
        assert model.tokenizer_version is not None
        return TokenMeasurement(
            request_sha256=model_request_hash(request),
            tokenizer_version=model.tokenizer_version,
            input_tokens=counts,
        )
