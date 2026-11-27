"""LiteLLM execution adapter with bounded endpoints and stable platform result mapping."""

import time
from collections.abc import AsyncIterator, Callable, Mapping
from typing import Any, Literal, Protocol, cast

import httpx
import litellm
from app.modules.model_gateway.domain.contracts import (
    ChatOutput,
    ChatRequest,
    EmbeddingOutput,
    EmbeddingVector,
    ModelErrorCode,
    ModelFailure,
    ModelResponse,
    ModelStreamEvent,
    ModelUsage,
    PreparedModelCall,
    RerankRequest,
    UsageSource,
)
from app.modules.model_gateway.domain.runtime import ModelExecutionError
from litellm.exceptions import (
    APIConnectionError,
    APIError,
    AuthenticationError,
    BadRequestError,
    RateLimitError,
    Timeout,
)
from litellm.llms.custom_httpx.http_handler import AsyncHTTPHandler  # type: ignore[reportMissingTypeStubs]
from pydantic import SecretStr


class LiteLLMCalls(Protocol):
    async def acompletion(self, **kwargs: Any) -> Any: ...

    async def aembedding(self, **kwargs: Any) -> Any: ...


class CallHandler(Protocol):
    async def close(self) -> None: ...


class EndpointRejectedError(RuntimeError):
    """A stored Provider endpoint is not part of the trusted egress allowlist."""


def _get(value: object, name: str, default: object = None) -> object:
    if isinstance(value, Mapping):
        mapping = cast(Mapping[str, object], value)
        return mapping.get(name, default)
    return getattr(value, name, default)


def _items(value: object) -> tuple[object, ...]:
    if isinstance(value, (list, tuple)):
        return tuple(cast(Any, value))
    return ()


def _finish_reason(value: object) -> Literal["stop", "length", "content_filter"] | None:
    if value in ("stop", "length", "content_filter"):
        return value
    return None


def _usage(value: object) -> ModelUsage:
    input_tokens = _get(value, "prompt_tokens")
    output_tokens = _get(value, "completion_tokens")
    total_tokens = _get(value, "total_tokens")
    known = [item for item in (input_tokens, output_tokens, total_tokens) if isinstance(item, int) and item >= 0]
    if not known:
        return ModelUsage(
            input_tokens=None,
            output_tokens=None,
            total_tokens=None,
            source=UsageSource.UNAVAILABLE,
        )
    return ModelUsage(
        input_tokens=input_tokens if isinstance(input_tokens, int) and input_tokens >= 0 else None,
        output_tokens=output_tokens if isinstance(output_tokens, int) and output_tokens >= 0 else None,
        total_tokens=total_tokens if isinstance(total_tokens, int) and total_tokens >= 0 else None,
        source=UsageSource.REPORTED,
    )


def _failure(error: Exception) -> ModelFailure:
    if isinstance(error, RateLimitError):
        return ModelFailure(code=ModelErrorCode.RATE_LIMITED, retryable=True, outcome_unknown=False)
    if isinstance(error, AuthenticationError):
        return ModelFailure(code=ModelErrorCode.AUTHENTICATION_FAILED, retryable=False, outcome_unknown=False)
    if isinstance(error, BadRequestError):
        return ModelFailure(code=ModelErrorCode.INVALID_REQUEST, retryable=False, outcome_unknown=False)
    if isinstance(error, Timeout):
        return ModelFailure(code=ModelErrorCode.DEADLINE_EXCEEDED, retryable=False, outcome_unknown=True)
    if isinstance(error, APIConnectionError):
        return ModelFailure(code=ModelErrorCode.UNAVAILABLE, retryable=False, outcome_unknown=True)
    if isinstance(error, APIError):
        return ModelFailure(code=ModelErrorCode.UNAVAILABLE, retryable=False, outcome_unknown=True)
    if isinstance(error, (httpx.TimeoutException, TimeoutError)):
        return ModelFailure(code=ModelErrorCode.DEADLINE_EXCEEDED, retryable=False, outcome_unknown=True)
    if isinstance(error, httpx.TransportError):
        return ModelFailure(code=ModelErrorCode.UNAVAILABLE, retryable=False, outcome_unknown=True)
    return ModelFailure(code=ModelErrorCode.UNAVAILABLE, retryable=False, outcome_unknown=True)


class LiteLLMAdapter:
    """Execute one already-authorized call; retry, admission and current-policy checks stay in Application."""

    def __init__(
        self,
        *,
        allowed_hosts: frozenset[str],
        client: LiteLLMCalls = litellm,
        handler_factory: Callable[[float, str | None], CallHandler] | None = None,
    ) -> None:
        self.allowed_hosts = frozenset(host.lower().rstrip(".") for host in allowed_hosts)
        self.client = client
        self.handler_factory = handler_factory or self._handler

    @staticmethod
    def _handler(timeout: float, proxy_url: str | None) -> CallHandler:
        proxy_transport = httpx.AsyncHTTPTransport(proxy=proxy_url, retries=0) if proxy_url else None
        direct_transport = httpx.AsyncHTTPTransport(retries=0) if proxy_url is None else proxy_transport
        return AsyncHTTPHandler(
            timeout=timeout,
            transport=direct_transport,
            follow_redirects=False,
        )

    def _validate_endpoint(self, call: PreparedModelCall) -> str:
        provider = call.provider
        url = provider.base_url
        hostname = (url.host or "").lower().rstrip(".")
        if (
            provider.provider_type != "openai_compatible"
            or url.scheme != "https"
            or not hostname
            or hostname not in self.allowed_hosts
            or provider.credential_ref is None
            or provider.credential_ref.environment != call.context.environment
        ):
            raise EndpointRejectedError()
        return str(url).rstrip("/")

    @staticmethod
    def _proxy_url(proxy_url: SecretStr | None) -> str | None:
        if proxy_url is None:
            return None
        parsed = httpx.URL(proxy_url.get_secret_value())
        if parsed.scheme not in {"http", "https"} or not parsed.host or parsed.query or parsed.fragment:
            raise EndpointRejectedError()
        return str(parsed)

    @staticmethod
    def _response(
        call: PreparedModelCall,
        output: ChatOutput | EmbeddingOutput,
        usage: ModelUsage,
        elapsed_ms: float,
    ) -> ModelResponse:
        return ModelResponse(
            request_id=call.request.request_id,
            trace_id=call.request.trace_id,
            model_id=call.request.model_id,
            config_version=call.request.config_version,
            output=output,
            usage=usage,
            elapsed_ms=elapsed_ms,
        )

    @staticmethod
    def _chat_result(call: PreparedModelCall, result: object, elapsed_ms: float) -> ModelResponse:
        request = call.request
        if not isinstance(request, ChatRequest):
            raise ModelExecutionError(
                ModelFailure(code=ModelErrorCode.CAPABILITY_UNSUPPORTED, retryable=False, outcome_unknown=False)
            )
        choices = _get(result, "choices", ())
        choice_items = _items(choices)
        choice = choice_items[0] if choice_items else None
        message = _get(choice, "message") if choice is not None else None
        content = _get(message, "content") if message is not None else None
        finish_reason = _get(choice, "finish_reason") if choice is not None else None
        if not isinstance(content, str):
            content = ""
        mapped_reason = _finish_reason(finish_reason)
        if mapped_reason is None:
            raise ModelExecutionError(
                ModelFailure(code=ModelErrorCode.INVALID_RESPONSE, retryable=False, outcome_unknown=False)
            )
        try:
            output = ChatOutput(content=content, finish_reason=mapped_reason)
            return LiteLLMAdapter._response(call, output, _usage(_get(result, "usage")), elapsed_ms)
        except ValueError:
            raise ModelExecutionError(
                ModelFailure(code=ModelErrorCode.INVALID_RESPONSE, retryable=False, outcome_unknown=False)
            ) from None

    async def invoke(
        self,
        call: PreparedModelCall,
        *,
        credential: SecretStr,
        proxy_url: SecretStr | None = None,
    ) -> ModelResponse:
        endpoint = self._validate_endpoint(call)
        proxy = self._proxy_url(proxy_url)
        if isinstance(call.request, RerankRequest):
            raise ModelExecutionError(
                ModelFailure(code=ModelErrorCode.CAPABILITY_UNSUPPORTED, retryable=False, outcome_unknown=False)
            )
        handler = self.handler_factory(call.timeout_seconds, proxy)
        started = time.perf_counter()
        try:
            if isinstance(call.request, ChatRequest):
                request = call.request
                result = await self.client.acompletion(
                    model=f"openai/{call.model.vendor_model_key}",
                    messages=[message.model_dump(exclude={"schema_version"}) for message in request.messages],
                    max_tokens=request.max_output_tokens,
                    temperature=request.temperature,
                    stream=False,
                    response_format={"type": "json_object"} if request.response_format == "json_object" else None,
                    api_base=endpoint,
                    api_key=credential.get_secret_value(),
                    timeout=call.timeout_seconds,
                    max_retries=0,
                    num_retries=0,
                    client=handler,
                )
                return self._chat_result(call, result, (time.perf_counter() - started) * 1000)

            request = call.request
            result = await self.client.aembedding(
                model=f"openai/{call.model.vendor_model_key}",
                input=list(request.texts),
                api_base=endpoint,
                api_key=credential.get_secret_value(),
                timeout=call.timeout_seconds,
                max_retries=0,
                num_retries=0,
                client=handler,
            )
            data = _get(result, "data", ())
            vectors: list[EmbeddingVector] = []
            for item in _items(data):
                index = _get(item, "index")
                vector = _get(item, "embedding")
                vector_items = _items(vector)
                if not isinstance(index, int) or not vector_items:
                    raise ModelExecutionError(
                        ModelFailure(code=ModelErrorCode.INVALID_RESPONSE, retryable=False, outcome_unknown=False)
                    )
                numeric_values: list[float] = []
                for number in vector_items:
                    if isinstance(number, bool) or not isinstance(number, (int, float)):
                        raise ModelExecutionError(
                            ModelFailure(code=ModelErrorCode.INVALID_RESPONSE, retryable=False, outcome_unknown=False)
                        )
                    numeric_values.append(float(number))
                vectors.append(EmbeddingVector(index=index, values=tuple(numeric_values)))
            output = EmbeddingOutput(vectors=tuple(vectors))
            return self._response(call, output, _usage(_get(result, "usage")), (time.perf_counter() - started) * 1000)
        except ModelExecutionError:
            raise
        except Exception as error:
            raise ModelExecutionError(_failure(error)) from None
        finally:
            await handler.close()

    async def stream(
        self,
        call: PreparedModelCall,
        *,
        credential: SecretStr,
        proxy_url: SecretStr | None = None,
    ) -> AsyncIterator[ModelStreamEvent]:
        request = call.request
        if not isinstance(request, ChatRequest) or not request.stream:
            raise ModelExecutionError(
                ModelFailure(code=ModelErrorCode.INVALID_REQUEST, retryable=False, outcome_unknown=False)
            )
        endpoint = self._validate_endpoint(call)
        proxy = self._proxy_url(proxy_url)
        handler = self.handler_factory(call.timeout_seconds, proxy)
        started = time.perf_counter()
        sequence = 0
        content: list[str] = []
        finish_reason: Literal["stop", "length", "content_filter"] | None = None
        usage = ModelUsage(
            input_tokens=None,
            output_tokens=None,
            total_tokens=None,
            source=UsageSource.UNAVAILABLE,
        )
        try:
            result = await self.client.acompletion(
                model=f"openai/{call.model.vendor_model_key}",
                messages=[message.model_dump(exclude={"schema_version"}) for message in request.messages],
                max_tokens=request.max_output_tokens,
                temperature=request.temperature,
                stream=True,
                stream_options={"include_usage": True},
                response_format={"type": "json_object"} if request.response_format == "json_object" else None,
                api_base=endpoint,
                api_key=credential.get_secret_value(),
                timeout=call.timeout_seconds,
                max_retries=0,
                num_retries=0,
                client=handler,
            )
            if not hasattr(result, "__aiter__"):
                raise ModelExecutionError(
                    ModelFailure(code=ModelErrorCode.INVALID_RESPONSE, retryable=False, outcome_unknown=True)
                )
            async for chunk in cast(AsyncIterator[object], result):
                choices = _get(chunk, "choices", ())
                choice_items = _items(choices)
                choice = choice_items[0] if choice_items else None
                delta = _get(_get(choice, "delta"), "content") if choice is not None else None
                chunk_finish = _get(choice, "finish_reason") if choice is not None else None
                if isinstance(delta, str) and delta:
                    content.append(delta)
                    sequence += 1
                    yield ModelStreamEvent(
                        request_id=request.request_id,
                        trace_id=request.trace_id,
                        model_id=request.model_id,
                        config_version=request.config_version,
                        sequence_no=sequence,
                        event_type="delta",
                        delta=delta,
                    )
                mapped_finish_reason = _finish_reason(chunk_finish)
                if mapped_finish_reason is not None:
                    finish_reason = mapped_finish_reason
                chunk_usage = _get(chunk, "usage")
                if chunk_usage is not None:
                    usage = _usage(chunk_usage)
            if finish_reason is None:
                raise ModelExecutionError(
                    ModelFailure(code=ModelErrorCode.INVALID_RESPONSE, retryable=False, outcome_unknown=True)
                )
            response = self._response(
                call,
                ChatOutput(content="".join(content), finish_reason=finish_reason),
                usage,
                (time.perf_counter() - started) * 1000,
            )
            sequence += 1
            yield ModelStreamEvent(
                request_id=request.request_id,
                trace_id=request.trace_id,
                model_id=request.model_id,
                config_version=request.config_version,
                sequence_no=sequence,
                event_type="completed",
                response=response,
            )
        except ModelExecutionError as error:
            sequence += 1
            yield ModelStreamEvent(
                request_id=request.request_id,
                trace_id=request.trace_id,
                model_id=request.model_id,
                config_version=request.config_version,
                sequence_no=sequence,
                event_type="failed",
                failure=error.failure,
            )
        except Exception as error:
            sequence += 1
            yield ModelStreamEvent(
                request_id=request.request_id,
                trace_id=request.trace_id,
                model_id=request.model_id,
                config_version=request.config_version,
                sequence_no=sequence,
                event_type="failed",
                failure=_failure(error),
            )
        finally:
            await handler.close()
