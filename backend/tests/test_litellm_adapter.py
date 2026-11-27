"""LiteLLM Adapter maps typed model calls without exposing provider failures."""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from app.modules.model_gateway.application.invocation import (
    prepare_model_call,
    validate_model_response,
    validate_model_stream,
)
from app.modules.model_gateway.domain.contracts import (
    ChatRequest,
    ModelErrorCode,
    ModelOperation,
    PreparedModelCall,
    StoredProvider,
)
from app.modules.model_gateway.infrastructure.litellm_adapter import (
    EndpointRejectedError,
    LiteLLMAdapter,
    ModelExecutionError,
)
from pydantic import HttpUrl, SecretStr
from tests.test_model_gateway_contracts import NOW, scenario


class FakeLiteLLM:
    def __init__(self, *, chat_response: object = None, embedding_response: object = None) -> None:
        self.chat_response = chat_response
        self.embedding_response = embedding_response
        self.chat_calls: list[dict[str, Any]] = []
        self.embedding_calls: list[dict[str, Any]] = []

    async def acompletion(self, **kwargs: Any) -> object:
        self.chat_calls.append(kwargs)
        if isinstance(self.chat_response, Exception):
            raise self.chat_response
        return self.chat_response

    async def aembedding(self, **kwargs: Any) -> object:
        self.embedding_calls.append(kwargs)
        if isinstance(self.embedding_response, Exception):
            raise self.embedding_response
        return self.embedding_response


class FakeHandler:
    def __init__(self) -> None:
        self.closed = False

    async def close(self) -> None:
        self.closed = True


def prepared(operation: ModelOperation) -> PreparedModelCall:
    request, context, facts = scenario(operation)
    provider = StoredProvider.model_validate(
        facts.provider.model_dump(mode="python")
        | {
            "provider_type": "openai_compatible",
            "base_url": HttpUrl("https://dashscope.aliyuncs.com/compatible-mode/v1"),
            "updated_at": NOW,
        }
    )
    current_facts = facts.model_copy(update={"provider": provider})
    return prepare_model_call(request, context, current_facts, now=NOW)


def handler_factory(_timeout: float, _proxy_url: str | None) -> FakeHandler:
    return FakeHandler()


@pytest.mark.anyio
async def test_chat_call_maps_usage_and_removes_contract_metadata_from_vendor_messages() -> None:
    call = prepared(ModelOperation.CHAT)
    provider = FakeLiteLLM(
        chat_response={
            "choices": [{"message": {"content": "answer"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9},
        }
    )
    adapter = LiteLLMAdapter(
        allowed_hosts=frozenset({"dashscope.aliyuncs.com"}),
        client=provider,
        handler_factory=handler_factory,
    )

    response = await adapter.invoke(call, credential=SecretStr("synthetic-key"))
    validate_model_response(call.request, response)
    assert response.output.operation == "chat"
    assert response.usage.total_tokens == 9
    assert provider.chat_calls[0]["model"] == "openai/synthetic/private-vendor-key"
    assert "schema_version" not in provider.chat_calls[0]["messages"][0]
    assert provider.chat_calls[0]["api_key"] == "synthetic-key"
    assert provider.chat_calls[0]["max_retries"] == provider.chat_calls[0]["num_retries"] == 0


@pytest.mark.anyio
async def test_embedding_call_preserves_batch_indices_and_provider_failure_is_safe() -> None:
    call = prepared(ModelOperation.EMBEDDING)
    provider = FakeLiteLLM(
        embedding_response={
            "data": [
                {"index": 1, "embedding": [0, 1, 0]},
                {"index": 0, "embedding": [1, 0, 0]},
            ],
            "usage": {"prompt_tokens": 2, "total_tokens": 2},
        }
    )
    adapter = LiteLLMAdapter(
        allowed_hosts=frozenset({"dashscope.aliyuncs.com"}),
        client=provider,
        handler_factory=handler_factory,
    )

    response = await adapter.invoke(call, credential=SecretStr("synthetic-key"))
    validate_model_response(call.request, response)
    assert response.output.operation == "embedding"
    assert [vector.index for vector in response.output.vectors] == [1, 0]

    failing = FakeLiteLLM(embedding_response=RuntimeError("synthetic-secret provider response"))
    failing_adapter = LiteLLMAdapter(
        allowed_hosts=frozenset({"dashscope.aliyuncs.com"}),
        client=failing,
        handler_factory=handler_factory,
    )
    with pytest.raises(ModelExecutionError) as raised:
        await failing_adapter.invoke(call, credential=SecretStr("synthetic-key"))
    assert raised.value.failure.code is ModelErrorCode.UNAVAILABLE
    assert "synthetic-secret" not in str(raised.value)
    assert "synthetic-secret" not in repr(raised.value.failure)


@pytest.mark.anyio
async def test_stream_adapter_emits_ordered_deltas_and_one_terminal_event() -> None:
    call = prepared(ModelOperation.CHAT)
    assert isinstance(call.request, ChatRequest)
    streaming_call = call.model_copy(update={"request": call.request.model_copy(update={"stream": True})})
    stream_request = streaming_call.request
    assert isinstance(stream_request, ChatRequest)

    async def events() -> AsyncIterator[object]:
        yield {"choices": [{"delta": {"content": "hel"}, "finish_reason": None}]}
        yield {"choices": [{"delta": {"content": "lo"}, "finish_reason": None}]}
        yield {"choices": [{"delta": {}, "finish_reason": "stop"}]}
        yield {"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}}

    class StreamingLiteLLM(FakeLiteLLM):
        async def acompletion(self, **kwargs: Any) -> object:
            self.chat_calls.append(kwargs)
            return events()

    provider = StreamingLiteLLM()
    adapter = LiteLLMAdapter(
        allowed_hosts=frozenset({"dashscope.aliyuncs.com"}),
        client=provider,
        handler_factory=handler_factory,
    )
    stream = tuple([event async for event in adapter.stream(streaming_call, credential=SecretStr("synthetic-key"))])
    validate_model_stream(stream_request, stream, require_terminal=True)
    assert [event.sequence_no for event in stream] == [1, 2, 3]
    assert stream[-1].response is not None
    assert stream[-1].response.usage.total_tokens == 7


@pytest.mark.anyio
async def test_adapter_rejects_unapproved_endpoint_before_calling_sdk() -> None:
    call = prepared(ModelOperation.CHAT)
    provider = FakeLiteLLM(chat_response={})
    adapter = LiteLLMAdapter(
        allowed_hosts=frozenset({"approved.example"}),
        client=provider,
        handler_factory=handler_factory,
    )
    with pytest.raises(EndpointRejectedError):
        await adapter.invoke(call, credential=SecretStr("synthetic-key"))
    assert provider.chat_calls == []
