"""Private ports for token measurement and durable single-attempt admission."""

from dataclasses import dataclass, field
from typing import Literal, Protocol
from uuid import UUID

from app.modules.model_gateway.domain.contracts import (
    ModelErrorCode,
    ModelFailure,
    ModelRequest,
    ModelUsage,
    PreparedModelCall,
    StoredModelConfig,
    TokenMeasurement,
)


class ModelCallRefusedError(ValueError):
    def __init__(self, code: ModelErrorCode) -> None:
        self.code = code
        super().__init__(code.value)


class ModelExecutionError(RuntimeError):
    """Safe provider failure; raw SDK exceptions never cross the execution port."""

    def __init__(self, failure: ModelFailure) -> None:
        self.failure = failure
        super().__init__(failure.code.value)


class ModelRuntimeUnavailable(RuntimeError):
    """Admission or usage persistence cannot be completed safely."""


class ModelTokenMeter(Protocol):
    async def measure(self, request: ModelRequest, model: StoredModelConfig) -> TokenMeasurement: ...


@dataclass(frozen=True)
class ModelCallCompletion:
    status: Literal["SUCCEEDED", "FAILED", "CANCELLED"]
    error_code: ModelErrorCode | None = None
    outcome_unknown: bool = False
    usage: ModelUsage | None = field(default=None, repr=False)


class ModelCallJournal(Protocol):
    """Atomically reserve before external IO and finish without storing prompts or credentials.

    A request ID admits at most one attempt. Expired reservations are never replayed.
    Unknown outcomes retain their concurrency reservation until the original deadline.
    """

    async def reserve(self, call: PreparedModelCall, measurement: TokenMeasurement) -> UUID: ...

    async def finish(self, reservation_id: UUID, completion: ModelCallCompletion) -> None: ...
