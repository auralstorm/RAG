"""Document-version state transitions shared by application and persistence adapters."""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from app.modules.documents.domain.contracts import DocumentVersion, DocumentVersionRef, DocumentVersionStatus

VERSION_TRANSITIONS = {
    DocumentVersionStatus.UPLOADED: {
        DocumentVersionStatus.PARSING,
        DocumentVersionStatus.FAILED,
        DocumentVersionStatus.DELETING,
    },
    DocumentVersionStatus.PARSING: {
        DocumentVersionStatus.PARSED,
        DocumentVersionStatus.FAILED,
        DocumentVersionStatus.DELETING,
    },
    DocumentVersionStatus.PARSED: {
        DocumentVersionStatus.CHUNKING,
        DocumentVersionStatus.FAILED,
        DocumentVersionStatus.DELETING,
    },
    DocumentVersionStatus.CHUNKING: {
        DocumentVersionStatus.EMBEDDING,
        DocumentVersionStatus.FAILED,
        DocumentVersionStatus.DELETING,
    },
    DocumentVersionStatus.EMBEDDING: {
        DocumentVersionStatus.INDEXING,
        DocumentVersionStatus.FAILED,
        DocumentVersionStatus.DELETING,
    },
    DocumentVersionStatus.INDEXING: {
        DocumentVersionStatus.INDEXED,
        DocumentVersionStatus.FAILED,
        DocumentVersionStatus.DELETING,
    },
    DocumentVersionStatus.INDEXED: {
        DocumentVersionStatus.PUBLISHED,
        DocumentVersionStatus.FAILED,
        DocumentVersionStatus.DELETING,
    },
    DocumentVersionStatus.PUBLISHED: {DocumentVersionStatus.DELETING},
    DocumentVersionStatus.FAILED: {DocumentVersionStatus.PARSING, DocumentVersionStatus.DELETING},
    DocumentVersionStatus.DELETING: {DocumentVersionStatus.DELETED},
    DocumentVersionStatus.DELETED: set[DocumentVersionStatus](),
}


def _time(now: datetime, previous: datetime) -> datetime:
    if now.tzinfo is None or now.utcoffset() is None or now < previous:
        raise ValueError("Lifecycle changes require a nondecreasing timezone-aware server clock")
    return now.astimezone(UTC)


class DeletionTarget(StrEnum):
    """Persisted evidence targets that must be absent before deleting a version."""

    ORIGINAL = "original"
    PARSED_ARTIFACTS = "parsed_artifacts"
    CHUNKS = "chunks"
    SEARCH = "search"
    CACHE = "cache"
    ASSOCIATED_DATA = "associated_data"


@dataclass(frozen=True, slots=True)
class VerifiedDeletionCleanup:
    """Trusted cleanup evidence that each recorded target is absent for this version."""

    version: DocumentVersionRef
    absent_targets: frozenset[DeletionTarget]
    verified_at: datetime


def advance_document_version[VersionT: DocumentVersion](
    version: VersionT,
    target: DocumentVersionStatus,
    *,
    now: datetime,
    cleanup: VerifiedDeletionCleanup | None = None,
    parser_name: str | None = None,
    parser_version: str | None = None,
    chunking_config_version: str | None = None,
) -> VersionT:
    """Validate one legal lifecycle transition and return its immutable successor.

    Processing failures can mark an uploaded or in-progress version failed. A retry
    from FAILED restarts parsing and discards parser/chunking evidence from the
    abandoned attempt; published history can only move into deletion.
    """
    if target not in VERSION_TRANSITIONS[version.status]:
        raise ValueError("Illegal document-version state transition")
    at = _time(now, version.updated_at)
    if target is DocumentVersionStatus.DELETED:
        reference = DocumentVersionRef.model_validate(version.model_dump(include=set(DocumentVersionRef.model_fields)))
        if cleanup is None or cleanup.version != reference or cleanup.absent_targets != frozenset(DeletionTarget):
            raise ValueError("Deletion requires verified cleanup of every target for this document version")
        _time(cleanup.verified_at, version.updated_at)
        _time(at, cleanup.verified_at)
    data = {**version.model_dump(), "status": target, "updated_at": at}
    if (parser_name is None) != (parser_version is None):
        raise ValueError("Parser name and version must be recorded together")
    if parser_name is not None and parser_version is not None:
        data.update(parser_name=parser_name, parser_version=parser_version)
    if chunking_config_version is not None:
        data["chunking_config_version"] = chunking_config_version
    if version.status is DocumentVersionStatus.FAILED and target is DocumentVersionStatus.PARSING:
        data.update(parser_name=None, parser_version=None, chunking_config_version=None)
        if "parsed_artifact" in data:
            data["parsed_artifact"] = None
    if target is DocumentVersionStatus.PUBLISHED:
        data["published_at"] = at
    return type(version).model_validate(data)
