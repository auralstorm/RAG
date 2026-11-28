"""LiteLLM Adapter maps typed model calls without exposing provider failures."""

from collections.abc import AsyncIterator
from typing import Any

import httpx2 as httpx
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
    ResponseObserver,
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
        for observer in kwargs["client"]._client.event_hooks.get("response", []):
            await observer(httpx.Response(200, json=self.chat_response))
        return self.chat_response

    async def aembedding(self, **kwargs: Any) -> object:
        self.embedding_calls.append(kwargs)
        if isinstance(self.embedding_response, Exception):
            raise self.embedding_response
        for observer in kwargs["client"]._client.event_hooks.get("response", []):
            await observer(httpx.Response(200, json=self.embedding_response))
        return self.embedding_response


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


def handler_factory(_timeout: float, _proxy_url: str | None, observer: ResponseObserver | None) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=_timeout, event_hooks={"response": [observer]} if observer is not None else None)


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


@pytest.mark.anyio
@pytest.mark.parametrize("operation", [ModelOperation.CHAT, ModelOperation.EMBEDDING])
@pytest.mark.parametrize(
    "upstream_usage,source,counts",
    [
        (None, "UNAVAILABLE", (None, None, None)),
        ({}, "UNAVAILABLE", (None, None, None)),
        ({"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9}, "REPORTED", (7, 2, 9)),
        ({"prompt_tokens": 7, "total_tokens": 7}, "REPORTED", (7, None, 7)),
        ({"total_tokens": 3}, "REPORTED", (None, None, 3)),
        ({"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, "REPORTED", (0, 0, 0)),
    ],
)
async def test_real_sdk_preserves_only_raw_upstream_usage(
    operation: ModelOperation, upstream_usage: object, source: str, counts: tuple[int | None, ...]
) -> None:
    """Exercise the installed SDK over HTTP, including its missing-field zero defaults."""
    requests: list[httpx.Request] = []

    def reply(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        payload: dict[str, object] = {
            "id": "synthetic-completion",
            "created": 1,
            "model": "synthetic",
            "object": "chat.completion",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "answer"}, "finish_reason": "stop"}],
        }
        if operation is ModelOperation.EMBEDDING:
            payload = {
                "object": "list",
                "model": "synthetic",
                "data": [
                    {"object": "embedding", "index": 0, "embedding": [1.0, 0.0, 0.0]},
                    {"object": "embedding", "index": 1, "embedding": [0.0, 1.0, 0.0]},
                ],
            }
        if upstream_usage is not None:
            payload["usage"] = upstream_usage
        return httpx.Response(200, json=payload)

    def factory(timeout: float, proxy: str | None, observer: ResponseObserver | None) -> httpx.AsyncClient:
        assert proxy is None and observer is not None
        return httpx.AsyncClient(
            timeout=timeout,
            transport=httpx.MockTransport(reply),
            event_hooks={"response": [observer]},
            follow_redirects=False,
        )

    call = prepared(operation)
    adapter = LiteLLMAdapter(allowed_hosts=frozenset({"dashscope.aliyuncs.com"}), handler_factory=factory)
    result = await adapter.invoke(call, credential=SecretStr("synthetic-key"))
    assert len(requests) == 1
    assert requests[0].url.path.endswith("/chat/completions" if operation is ModelOperation.CHAT else "/embeddings")
    assert result.usage.source.value == source
    assert (result.usage.input_tokens, result.usage.output_tokens, result.usage.total_tokens) == counts


@pytest.mark.anyio
@pytest.mark.parametrize(
    "invalid",
    [
        "invalid",
        {"prompt_tokens": -1},
        {"prompt_tokens": True},
        {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 1},
    ],
)
async def test_invalid_raw_usage_is_a_safe_response_error(invalid: object) -> None:
    provider = FakeLiteLLM(
        chat_response={
            "choices": [{"message": {"content": "private-answer"}, "finish_reason": "stop"}],
            "usage": invalid,
        }
    )
    adapter = LiteLLMAdapter(
        allowed_hosts=frozenset({"dashscope.aliyuncs.com"}), client=provider, handler_factory=handler_factory
    )
    with pytest.raises(ModelExecutionError) as caught:
        await adapter.invoke(prepared(ModelOperation.CHAT), credential=SecretStr("synthetic-key"))
    assert caught.value.failure.code is ModelErrorCode.INVALID_RESPONSE
    assert "private-answer" not in str(caught.value)


@pytest.mark.anyio
async def test_invalid_answer_retains_reported_usage_on_failure() -> None:
    provider = FakeLiteLLM(
        chat_response={
            "choices": [{"message": {"content": ""}, "finish_reason": "length"}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9},
        }
    )
    adapter = LiteLLMAdapter(
        allowed_hosts=frozenset({"dashscope.aliyuncs.com"}), client=provider, handler_factory=handler_factory
    )
    with pytest.raises(ModelExecutionError) as caught:
        await adapter.invoke(prepared(ModelOperation.CHAT), credential=SecretStr("synthetic-key"))
    assert caught.value.failure.code is ModelErrorCode.INVALID_RESPONSE
    assert caught.value.failure.usage is not None
    assert caught.value.failure.usage.source.value == "REPORTED"
    assert caught.value.failure.usage.total_tokens == 9


@pytest.mark.anyio
async def test_real_sdk_rate_limit_preserves_raw_error_usage_without_retrying() -> None:
    requests: list[httpx.Request] = []

    def reply(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            429,
            json={
                "error": {"message": "private-provider-body", "type": "rate_limit_error", "code": "rate_limit"},
                "usage": {"prompt_tokens": 7, "total_tokens": 7},
            },
        )

    def factory(timeout: float, proxy: str | None, observer: ResponseObserver | None) -> httpx.AsyncClient:
        assert observer is not None
        return httpx.AsyncClient(
            timeout=timeout,
            transport=httpx.MockTransport(reply),
            event_hooks={"response": [observer]},
            follow_redirects=False,
        )

    adapter = LiteLLMAdapter(allowed_hosts=frozenset({"dashscope.aliyuncs.com"}), handler_factory=factory)
    with pytest.raises(ModelExecutionError) as caught:
        await adapter.invoke(prepared(ModelOperation.CHAT), credential=SecretStr("synthetic-key"))
    assert len(requests) == 1
    assert caught.value.failure.code is ModelErrorCode.RATE_LIMITED
    assert caught.value.failure.usage is not None
    assert caught.value.failure.usage.input_tokens == caught.value.failure.usage.total_tokens == 7
    assert caught.value.failure.usage.output_tokens is None
    assert "private-provider-body" not in repr(caught.value.failure)
