"""验证 Chat SSE 的终态、身份绑定和正文一致性；不把协议校验当成授权。"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid5

import pytest
from app.modules.conversations.domain.contracts import Citation, Message, MessageRole, MessageStatus
from app.modules.conversations.domain.streaming import (
    ChatAnswerDelta,
    ChatCitation,
    ChatMessageComplete,
    ChatMessageStart,
    ChatRetrievalStatus,
    ChatStreamError,
    ChatStreamErrorCode,
    ChatStreamEvent,
    ChatStreamValidator,
)
from app.modules.model_gateway.domain.contracts import ModelUsage, UsageSource
from app.modules.parsing.domain.contracts import MarkdownSourceLocation
from pydantic import TypeAdapter, ValidationError

CONVERSATION = UUID(int=1)
MESSAGE = UUID(int=2)
TRACE = "a" * 32
BASE: dict[str, Any] = {"conversation_id": CONVERSATION, "message_id": MESSAGE, "trace_id": TRACE}
USAGE = ModelUsage(input_tokens=None, output_tokens=None, total_tokens=None, source=UsageSource.UNAVAILABLE)


def citation() -> Citation:
    return Citation(
        kb_id=UUID(int=3),
        document_id=UUID(int=4),
        document_version_id=UUID(int=5),
        document_version=1,
        citation_id=uuid5(MESSAGE, "1"),
        chunk_id=UUID(int=6),
        citation_order=1,
        title="合成文档",
        locations=(MarkdownSourceLocation(char_start=0, char_end=2),),
        heading_path=(),
        excerpt="证据",
    )


def complete(sequence: int = 4, status: MessageStatus = MessageStatus.COMPLETED) -> ChatMessageComplete:
    message = Message(
        id=MESSAGE,
        conversation_id=CONVERSATION,
        sequence=2,
        role=MessageRole.ASSISTANT,
        status=status,
        created_at=datetime(2026, 11, 27, tzinfo=UTC),
        trace_id=TRACE,
        content="答案 [[cite:1]]" if status is MessageStatus.COMPLETED else None,
        citations=(citation(),) if status is MessageStatus.COMPLETED else (),
    )
    return ChatMessageComplete(**BASE, sequence_no=sequence, message=message, usage=USAGE)


def validator() -> ChatStreamValidator:
    return ChatStreamValidator(CONVERSATION, MESSAGE, TRACE)


def test_complete_answer_requires_explicit_terminal_and_matching_citations() -> None:
    stream = validator()
    events: tuple[ChatStreamEvent, ...] = (
        ChatMessageStart(**BASE, sequence_no=1),
        ChatAnswerDelta(**BASE, sequence_no=2, delta="答案 [[cite:1]]"),
        ChatCitation(**BASE, sequence_no=3, citation=citation()),
        complete(),
    )
    for event in events:
        # 生成制品的判别字段必须能正确往返，前端据此区分事件载荷。
        parsed = TypeAdapter(ChatStreamEvent).validate_json(event.model_dump_json())
        assert parsed == event
        stream.accept(parsed)
    stream.finish()
    with pytest.raises(ValueError, match="lifecycle"):
        stream.accept(ChatMessageStart(**BASE, sequence_no=5))


@pytest.mark.parametrize("count", [0, 1, 2])
def test_eof_never_implies_success(count: int) -> None:
    stream = validator()
    events = [ChatMessageStart(**BASE, sequence_no=1), ChatAnswerDelta(**BASE, sequence_no=2, delta="部分")]
    for event in events[:count]:
        stream.accept(event)
    with pytest.raises(ValueError, match="without a terminal"):
        stream.finish()


@pytest.mark.parametrize(
    "change",
    [{"conversation_id": UUID(int=9)}, {"message_id": UUID(int=9)}, {"trace_id": "b" * 32}, {"sequence_no": 3}],
)
def test_stream_rejects_foreign_generation_or_sequence_gaps(change: dict[str, Any]) -> None:
    stream = validator()
    stream.accept(ChatMessageStart(**BASE, sequence_no=1))
    event = ChatAnswerDelta.model_validate(BASE | {"sequence_no": 2, "delta": "内容"} | change)
    with pytest.raises(ValueError, match="lifecycle"):
        stream.accept(event)


@pytest.mark.parametrize("status", [MessageStatus.CANCELLED, MessageStatus.REFUSED])
def test_non_answer_terminal_invalidates_partial_content(status: MessageStatus) -> None:
    stream = validator()
    stream.accept(ChatMessageStart(**BASE, sequence_no=1))
    stream.accept(ChatAnswerDelta(**BASE, sequence_no=2, delta="必须丢弃的部分内容"))
    stream.accept(complete(3, status))
    stream.finish()


def test_permission_error_is_terminal_and_does_not_include_provider_details() -> None:
    stream = validator()
    stream.accept(ChatMessageStart(**BASE, sequence_no=1))
    stream.accept(ChatStreamError(**BASE, sequence_no=2, code=ChatStreamErrorCode.ACCESS_DENIED, retryable=False))
    stream.finish()
    with pytest.raises(ValidationError):
        TypeAdapter(ChatStreamEvent).validate_python(
            BASE
            | {
                "event_type": "error",
                "sequence_no": 2,
                "code": "ACCESS_DENIED",
                "retryable": False,
                "provider_response": "private-body",
            }
        )


def test_wrong_citation_and_inconsistent_final_answer_are_rejected() -> None:
    with pytest.raises(ValidationError):
        ChatCitation.model_validate(BASE | {"message_id": UUID(int=8), "sequence_no": 2, "citation": citation()})
    stream = validator()
    stream.accept(ChatMessageStart(**BASE, sequence_no=1))
    stream.accept(ChatAnswerDelta(**BASE, sequence_no=2, delta="被截断"))
    with pytest.raises(ValueError, match="match the published"):
        stream.accept(complete(3))


def test_progress_cannot_be_published_after_answer_and_unknown_versions_are_rejected() -> None:
    stream = validator()
    stream.accept(ChatMessageStart(**BASE, sequence_no=1))
    stream.accept(ChatRetrievalStatus(**BASE, sequence_no=2, stage="validating"))
    stream.accept(ChatAnswerDelta(**BASE, sequence_no=3, delta=" "))
    with pytest.raises(ValueError, match="precede answer"):
        stream.accept(ChatRetrievalStatus(**BASE, sequence_no=4, stage="generating"))
    with pytest.raises(ValidationError):
        TypeAdapter(ChatStreamEvent).validate_python(
            BASE | {"event_type": "message_start", "sequence_no": 1, "schema_version": "2.0"}
        )


def test_answer_publication_is_bounded() -> None:
    stream = validator()
    stream.accept(ChatMessageStart(**BASE, sequence_no=1))
    # 每个事件合法不代表整个回答无限大；累计上限避免长连接耗尽内存。
    for sequence in range(2, 18):
        stream.accept(ChatAnswerDelta(**BASE, sequence_no=sequence, delta="x" * 65536))
    with pytest.raises(ValueError, match="publication limit"):
        stream.accept(ChatAnswerDelta(**BASE, sequence_no=18, delta="x"))


def test_citation_orders_preserve_existing_noncontiguous_evidence_numbers() -> None:
    # 既有 Message 允许仅引用第 2 条证据，流协议不能重新编号或强制从 1 开始。
    source = citation().model_copy(update={"citation_order": 2, "citation_id": uuid5(MESSAGE, "2")})
    terminal = complete()
    message = Message.model_validate(
        terminal.message.model_dump() | {"content": "答案 [[cite:2]]", "citations": (source,)}
    )
    stream = validator()
    stream.accept(ChatMessageStart(**BASE, sequence_no=1))
    stream.accept(ChatAnswerDelta(**BASE, sequence_no=2, delta="答案 [[cite:2]]"))
    stream.accept(ChatCitation(**BASE, sequence_no=3, citation=source))
    stream.accept(ChatMessageComplete(**BASE, sequence_no=4, message=message, usage=USAGE))
    stream.finish()
