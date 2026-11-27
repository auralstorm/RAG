"""V1.0 Chat SSE 公共事件；校验协议一致性，不授予正文或引用访问权。"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from app.core.contracts import TraceId, VersionedContract
from app.modules.conversations.domain.contracts import Citation, Message, MessageRole, MessageStatus
from app.modules.model_gateway.domain.contracts import ModelUsage


class ChatEventEnvelope(VersionedContract):
    """一次生成的关联字段；sequence_no 仅表示本连接顺序，不是持久恢复游标。"""

    conversation_id: UUID
    message_id: UUID
    trace_id: TraceId
    sequence_no: int = Field(ge=1, strict=True)


class ChatMessageStart(ChatEventEnvelope):
    """服务端已创建本次助手消息；不表示已经生成或交付回答。"""

    event_type: Literal["message_start"] = "message_start"


class ChatRetrievalStatus(ChatEventEnvelope):
    """只发布固定阶段名，不携带问题、片段正文、索引名或供应商信息。"""

    event_type: Literal["retrieval_status"] = "retrieval_status"
    stage: Literal["retrieving", "reranking", "generating", "validating"]


class ChatAnswerDelta(ChatEventEnvelope):
    """已经通过服务端正文发布检查的分段；允许空白 Token，不允许空段。"""

    event_type: Literal["answer_delta"] = "answer_delta"
    delta: str = Field(min_length=1, max_length=65536, repr=False)


class ChatCitation(ChatEventEnvelope):
    """当前可访问且绑定本消息的引用；客户端仍需等待完成事件确认回答。"""

    event_type: Literal["citation"] = "citation"
    citation: Citation = Field(repr=False)

    @model_validator(mode="after")
    def require_message_citation(self) -> Self:
        if self.citation.citation_id != uuid5(self.message_id, str(self.citation.citation_order)):
            raise ValueError("Citation must belong to the streamed message")
        return self


class ChatMessageComplete(ChatEventEnvelope):
    """服务端确认的终态；取消和拒答没有正文，不能将先前分段当作成功结果。"""

    event_type: Literal["message_complete"] = "message_complete"
    message: Message = Field(repr=False)
    usage: ModelUsage

    @model_validator(mode="after")
    def require_matching_terminal(self) -> Self:
        if (
            self.message.id != self.message_id
            or self.message.conversation_id != self.conversation_id
            or self.message.trace_id != self.trace_id
            or self.message.role is not MessageRole.ASSISTANT
            or self.message.status not in {MessageStatus.COMPLETED, MessageStatus.REFUSED, MessageStatus.CANCELLED}
        ):
            raise ValueError("Completion requires this assistant message in a confirmed terminal state")
        return self


class ChatStreamErrorCode(StrEnum):
    AUTHENTICATION_REQUIRED = "AUTHENTICATION_REQUIRED"
    ACCESS_DENIED = "ACCESS_DENIED"
    RATE_LIMITED = "RATE_LIMITED"
    DEADLINE_EXCEEDED = "DEADLINE_EXCEEDED"
    INVALID_RESPONSE = "INVALID_RESPONSE"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ChatStreamError(ChatEventEnvelope):
    """安全错误终态；retryable 供界面解释，绝不授权自动重放生成请求。"""

    event_type: Literal["error"] = "error"
    code: ChatStreamErrorCode
    retryable: bool = Field(strict=True)


type ChatStreamEvent = Annotated[
    ChatMessageStart | ChatRetrievalStatus | ChatAnswerDelta | ChatCitation | ChatMessageComplete | ChatStreamError,
    Field(discriminator="event_type"),
]


@dataclass
class ChatStreamValidator:
    """增量校验一个连接的顺序与最终一致性；调用方必须另外执行当前授权检查。

    EOF 只能由 finish() 判定：缺失终态属于中断。错误、取消、拒答使此前
    正文和引用失效。这里不持久化消息、不执行取消，也不提供断线续传。
    """

    conversation_id: UUID
    message_id: UUID
    trace_id: str
    _next: int = 1
    _terminal: bool = False
    _deltas: list[str] = field(default_factory=list[str], repr=False)
    _citations: list[Citation] = field(default_factory=list[Citation], repr=False)
    _answer_bytes: int = 0

    def accept(self, event: ChatStreamEvent) -> None:
        """接收已完成 DTO 校验的事件；跨消息、缺号、重复或终态后事件均拒绝。"""
        if (
            self._terminal
            or event.conversation_id != self.conversation_id
            or event.message_id != self.message_id
            or event.trace_id != self.trace_id
            or event.sequence_no != self._next
            or (self._next == 1) != isinstance(event, ChatMessageStart)
        ):
            raise ValueError("Chat stream identity, order or lifecycle mismatch")
        if isinstance(event, ChatRetrievalStatus) and (self._deltas or self._citations):
            raise ValueError("Generation progress must precede answer publication")
        if isinstance(event, ChatAnswerDelta):
            size = self._answer_bytes + len(event.delta.encode("utf-8"))
            if size > 1024 * 1024:
                raise ValueError("Streamed answer exceeds the publication limit")
            self._deltas.append(event.delta)
            self._answer_bytes = size
        elif isinstance(event, ChatCitation):
            if (
                len(self._citations) >= 100
                or (self._citations and event.citation.citation_order <= self._citations[-1].citation_order)
                or any(item.chunk_id == event.citation.chunk_id for item in self._citations)
            ):
                raise ValueError("Streamed citations must be unique and ordered")
            self._citations.append(event.citation)
        elif isinstance(event, ChatMessageComplete):
            if event.message.status is MessageStatus.COMPLETED and (
                event.message.content != "".join(self._deltas) or event.message.citations != tuple(self._citations)
            ):
                raise ValueError("Completion must match the published answer and citations")
            self._terminal = True
        elif isinstance(event, ChatStreamError):
            self._terminal = True
        if self._terminal:
            # 终态后不再持有回答副本；错误/取消的界面清理由业务消费者负责。
            self._deltas.clear()
            self._citations.clear()
        self._next += 1

    def finish(self) -> None:
        """连接关闭时必须调用；只有显式终态能证明协议完成。"""
        if not self._terminal:
            raise ValueError("Chat stream ended without a terminal event")
