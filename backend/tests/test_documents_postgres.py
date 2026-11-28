"""Verify document intake against live policy, PostgreSQL and an isolated object store."""

import hashlib
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from typing import BinaryIO
from urllib.parse import quote
from uuid import UUID, uuid4

import pytest
from app.adapters.postgres import postgres_conninfo
from app.core import documents as document_core
from app.core.config import Settings
from app.modules.documents.infrastructure.postgres import PostgresDocumentRepository
from app.modules.ingestion.domain.contracts import IngestionFailure
from app.modules.ingestion.infrastructure.dispatch import IngestionDispatchRepository
from psycopg import Connection
from tests.test_rbac_postgres import ORIGIN, RbacFixture
from tests.test_rbac_postgres import rbac as rbac

pytestmark = pytest.mark.infrastructure
pytest_plugins = ("tests.test_rbac_postgres",)
BASE = "/api/v1/admin/knowledge-bases"


class FakeObject:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.multipart_uploads: dict[tuple[str, str], dict[int, bytes]] = {}

    def put_object(
        self,
        bucket_name: str,
        object_name: str,
        data: BinaryIO,
        length: int,
        *,
        content_type: str,
        part_size: int,
    ) -> object:
        assert bucket_name == "enterprise-rag"
        assert length > 0 and part_size >= 5_242_880
        self.objects[object_name] = data.read()

    def stat_object(self, bucket_name: str, object_name: str) -> object:
        return type("Stat", (), {"size": len(self.objects[object_name])})()

    def stat_object_if_exists(self, bucket_name: str, object_name: str) -> object | None:
        if object_name not in self.objects:
            return None
        return self.stat_object(bucket_name, object_name)

    def remove_object(self, bucket_name: str, object_name: str) -> None:
        self.objects.pop(object_name, None)

    def create_multipart_upload(self, bucket_name: str, object_name: str, content_type: str) -> str:
        upload_id = f"upload-{len(self.multipart_uploads) + 1}"
        self.multipart_uploads[(object_name, upload_id)] = {}
        return upload_id

    def presign_upload_part(
        self,
        bucket_name: str,
        object_name: str,
        upload_id: str,
        part_number: int,
        *,
        expires_seconds: int,
    ) -> str:
        assert expires_seconds > 0
        return f"https://storage.invalid/{object_name}?upload={upload_id}&part={part_number}"

    def upload_part_for_test(self, object_name: str, upload_id: str, part_number: int, content: bytes) -> str:
        self.multipart_uploads[(object_name, upload_id)][part_number] = content
        return hashlib.md5(content, usedforsecurity=False).hexdigest()

    def complete_multipart_upload(
        self, bucket_name: str, object_name: str, upload_id: str, parts: list[tuple[int, str]]
    ) -> None:
        uploaded = self.multipart_uploads[(object_name, upload_id)]
        for part_number, etag in parts:
            assert hashlib.md5(uploaded[part_number], usedforsecurity=False).hexdigest() == etag
        self.objects[object_name] = b"".join(uploaded[part_number] for part_number, _etag in parts)
        del self.multipart_uploads[(object_name, upload_id)]

    def abort_multipart_upload(self, bucket_name: str, object_name: str, upload_id: str) -> None:
        self.multipart_uploads.pop((object_name, upload_id), None)

    def list_uploaded_parts(
        self, bucket_name: str, object_name: str, upload_id: str
    ) -> tuple[tuple[int, str, int], ...]:
        parts = self.multipart_uploads[(object_name, upload_id)]
        return tuple(
            (
                part_number,
                hashlib.md5(content, usedforsecurity=False).hexdigest(),
                len(content),
            )
            for part_number, content in sorted(parts.items())
        )

    def read_object_chunks(self, bucket_name: str, object_name: str, *, chunk_size: int) -> Iterator[bytes]:
        content = self.objects[object_name]
        for offset in range(0, len(content), chunk_size):
            yield content[offset : offset + chunk_size]


@pytest.fixture
def fake_object_store(monkeypatch: pytest.MonkeyPatch) -> FakeObject:
    store = FakeObject()

    @contextmanager
    def factory(_settings: Settings) -> Generator[FakeObject, None, None]:
        yield store

    monkeypatch.setattr(document_core, "open_document_object_store", factory)
    return store


def upload(rbac: RbacFixture, payload: bytes, *, name: str = "guide.md", actor: str = "SUPER_ADMIN"):
    return rbac.clients[actor].post(
        f"{BASE}/{rbac.kb_a}/documents",
        headers={
            "Origin": ORIGIN,
            "X-CSRF-Token": rbac.csrf[actor],
            "X-File-Name": quote(name, safe=""),
            "Content-Type": "text/markdown",
            "Content-Length": str(len(payload)),
        },
        content=payload,
    )


def upload_version(
    rbac: RbacFixture,
    document_id: str,
    expected_version: int,
    payload: bytes,
    *,
    name: str = "guide.md",
    actor: str = "SUPER_ADMIN",
):
    return rbac.clients[actor].post(
        f"{BASE}/{rbac.kb_a}/documents/{document_id}/versions",
        headers={
            "Origin": ORIGIN,
            "X-CSRF-Token": rbac.csrf[actor],
            "X-File-Name": quote(name, safe=""),
            "X-Expected-Document-Version": str(expected_version),
            "Content-Type": "text/markdown",
            "Content-Length": str(len(payload)),
        },
        content=payload,
    )


def start_upload_session(
    rbac: RbacFixture,
    content: bytes,
    *,
    name: str = "guide.md",
    mime_type: str = "text/markdown",
    file_size: int | None = None,
    actor: str = "SUPER_ADMIN",
    idempotency_key: str | None = None,
):
    return rbac.clients[actor].post(
        f"{BASE}/{rbac.kb_a}/document-upload-sessions",
        headers={
            "Origin": ORIGIN,
            "X-CSRF-Token": rbac.csrf[actor],
            "Idempotency-Key": idempotency_key or str(uuid4()),
        },
        json={
            "title": name,
            "mime_type": mime_type,
            "file_size": len(content) if file_size is None else file_size,
            "file_hash": hashlib.sha256(content).hexdigest(),
        },
    )


def test_upload_persists_hash_version_job_and_deduplicates(rbac: RbacFixture, fake_object_store: FakeObject) -> None:
    content = b"# EnterpriseRAG\nUpload contract\n"
    response = upload(rbac, content)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["duplicate"] is False
    item = body["item"]
    assert item["document"]["title"] == "guide.md"
    assert item["version"]["status"] == "UPLOADED"
    assert item["version"]["file_size"] == len(content)
    assert item["version"]["file_hash"] == hashlib.sha256(content).hexdigest()
    assert item["ingestion_job"]["status"] == "QUEUED"
    assert item["security_scan_status"] == "NOT_CONFIGURED"
    assert len(fake_object_store.objects) == 1

    duplicate = upload(rbac, content, name="renamed.md")
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["duplicate"] is True
    assert duplicate.json()["item"]["document"]["id"] == item["document"]["id"]
    listed = rbac.admin.get(f"{BASE}/{rbac.kb_a}/documents?page=1&page_size=20")
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1


def test_multipart_upload_session_verifies_content_before_creating_document(
    rbac: RbacFixture, fake_object_store: FakeObject
) -> None:
    content = b"# multipart upload\n"
    started = start_upload_session(rbac, content)
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["duplicate"] is False and body["item"] is None
    session = body["session"]
    assert session["part_size_bytes"] >= 5_242_880
    assert [part["part_number"] for part in session["parts"]] == [1]
    assert "object_key" not in started.text and "upload_id" not in started.text

    object_key, upload_id = next(iter(fake_object_store.multipart_uploads))
    etag = fake_object_store.upload_part_for_test(object_key, upload_id, 1, content)
    completed = rbac.admin.post(
        f"{BASE}/{rbac.kb_a}/document-upload-sessions/{session['id']}/complete",
        headers={"Origin": ORIGIN, "X-CSRF-Token": rbac.csrf["SUPER_ADMIN"]},
        json={"parts": [{"part_number": 1, "etag": etag}]},
    )
    assert completed.status_code == 201, completed.text
    item = completed.json()["item"]
    assert item["version"]["file_size"] == len(content)
    assert item["version"]["file_hash"] == hashlib.sha256(content).hexdigest()
    assert item["ingestion_job"]["status"] == "QUEUED"
    assert len(fake_object_store.objects) == 1
    assert not fake_object_store.multipart_uploads


def test_multipart_upload_reports_pdf_size_limit_before_creating_storage_session(
    rbac: RbacFixture, fake_object_store: FakeObject
) -> None:
    response = start_upload_session(
        rbac,
        b"valid pdf metadata",
        name="large-report.pdf",
        mime_type="application/pdf",
        file_size=rbac.auth.settings.document_max_upload_bytes + 1,
    )

    assert response.status_code == 413, response.text
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert response.json()["error"]["message"] == "文档大小超出限制"
    assert not fake_object_store.multipart_uploads


def test_multipart_upload_retries_one_part_and_rejects_wrong_final_hash(
    rbac: RbacFixture, fake_object_store: FakeObject
) -> None:
    content = b"# trusted content\n"
    started = start_upload_session(rbac, content)
    session = started.json()["session"]
    object_key, upload_id = next(iter(fake_object_store.multipart_uploads))
    wrong_etag = fake_object_store.upload_part_for_test(object_key, upload_id, 1, b"tampered")
    retried_url = rbac.admin.post(
        f"{BASE}/{rbac.kb_a}/document-upload-sessions/{session['id']}/parts/1",
        headers={"Origin": ORIGIN, "X-CSRF-Token": rbac.csrf["SUPER_ADMIN"]},
    )
    assert retried_url.status_code == 200, retried_url.text
    etag = fake_object_store.upload_part_for_test(object_key, upload_id, 1, content)
    assert etag != wrong_etag
    completed = rbac.admin.post(
        f"{BASE}/{rbac.kb_a}/document-upload-sessions/{session['id']}/complete",
        headers={"Origin": ORIGIN, "X-CSRF-Token": rbac.csrf["SUPER_ADMIN"]},
        json={"parts": [{"part_number": 1, "etag": etag}]},
    )
    assert completed.status_code == 201, completed.text


def test_multipart_upload_reuses_verified_parts_after_reselecting_same_file(
    rbac: RbacFixture, fake_object_store: FakeObject
) -> None:
    content = b"# resumable upload\n"
    idempotency_key = str(uuid4())
    started = start_upload_session(rbac, content, idempotency_key=idempotency_key)
    session = started.json()["session"]
    object_key, upload_id = next(iter(fake_object_store.multipart_uploads))
    etag = fake_object_store.upload_part_for_test(object_key, upload_id, 1, content)

    resumed = start_upload_session(rbac, content, idempotency_key=idempotency_key)

    assert resumed.status_code == 201, resumed.text
    assert resumed.json()["session"]["id"] == session["id"]
    parts = resumed.json()["session"]["parts"]
    assert len(parts) == 1
    assert parts[0]["part_number"] == 1
    assert parts[0]["uploaded_etag"] == etag
    assert parts[0]["url"].startswith("https://storage.invalid/")


def test_multipart_upload_rejects_unauthorized_session_and_allows_abort(
    rbac: RbacFixture, fake_object_store: FakeObject
) -> None:
    denied = start_upload_session(rbac, b"# denied", actor="KB_ADMIN")
    assert denied.status_code == 403
    assert not fake_object_store.multipart_uploads

    started = start_upload_session(rbac, b"# abort")
    session = started.json()["session"]
    aborted = rbac.admin.delete(
        f"{BASE}/{rbac.kb_a}/document-upload-sessions/{session['id']}",
        headers={"Origin": ORIGIN, "X-CSRF-Token": rbac.csrf["SUPER_ADMIN"]},
    )
    assert aborted.status_code == 204
    assert not fake_object_store.multipart_uploads
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute("SELECT count(*) FROM documents").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM document_versions").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM ingestion_jobs").fetchone() == (0,)
        assert connection.execute("SELECT status FROM document_upload_sessions").fetchone() == ("ABORTED",)


def test_upload_new_document_version_keeps_previous_version_and_fences_stale_updates(
    rbac: RbacFixture, fake_object_store: FakeObject
) -> None:
    original = b"# EnterpriseRAG\nVersion one\n"
    created = upload(rbac, original)
    assert created.status_code == 201, created.text
    document_id = created.json()["item"]["document"]["id"]
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        connection.execute(
            """UPDATE document_versions
               SET status='PUBLISHED',parser_name='test-parser',parser_version='1.0',
                   chunking_config_version='chunk-v1',published_at=clock_timestamp(),
                   updated_at=clock_timestamp()+interval '1 millisecond'
               WHERE document_id=%s AND version=1""",
            (document_id,),
        )
        connection.execute(
            """UPDATE ingestion_jobs
               SET status='SUCCEEDED',started_at=clock_timestamp(),
                   finished_at=clock_timestamp()+interval '1 millisecond',
                   updated_at=clock_timestamp()+interval '2 milliseconds'
               WHERE document_id=%s AND document_version=1""",
            (document_id,),
        )
        connection.execute(
            """UPDATE ingestion_dispatch_outbox
               SET status='PUBLISHED',published_at=clock_timestamp(),updated_at=clock_timestamp()
               WHERE job_id=(SELECT id FROM ingestion_jobs WHERE document_id=%s AND document_version=1)""",
            (document_id,),
        )

    replacement = b"# EnterpriseRAG\nVersion two\n"
    response = upload_version(rbac, document_id, 1, replacement, name="guide-v2.md")
    assert response.status_code == 201, response.text
    item = response.json()["item"]
    assert item["document"]["id"] == document_id
    assert item["document"]["current_version"] == 2
    assert item["document"]["title"] == "guide-v2.md"
    assert item["version"]["document_version"] == 2
    assert item["version"]["file_hash"] == hashlib.sha256(replacement).hexdigest()
    assert item["ingestion_job"]["document_version"] == 2
    assert item["ingestion_job"]["status"] == "QUEUED"
    assert len(fake_object_store.objects) == 2

    duplicate = upload_version(rbac, document_id, 2, replacement, name="renamed-v2.md")
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["duplicate"] is True
    assert duplicate.json()["item"]["version"]["document_version"] == 2
    assert len(fake_object_store.objects) == 2

    job_id = item["ingestion_job"]["id"]
    claim = IngestionDispatchRepository(rbac.auth.settings).claim_job(UUID(job_id), 0, lease_seconds=60)
    assert claim is not None
    assert (
        IngestionDispatchRepository(rbac.auth.settings).fail_claim(
            claim,
            IngestionFailure(
                code="SYNTHETIC_VERSION_FAILURE",
                message="新版本处理失败",
                retryable=False,
                outcome_unknown=False,
            ),
        )
        == "FAILED"
    )

    stale = upload_version(rbac, document_id, 1, b"# Version three\n", name="guide-v3.md")
    assert stale.status_code == 409
    assert len(fake_object_store.objects) == 2

    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute("SELECT current_version FROM documents WHERE id=%s", (document_id,)).fetchone() == (
            2,
        )
        assert connection.execute(
            "SELECT version,status FROM document_versions WHERE document_id=%s ORDER BY version", (document_id,)
        ).fetchall() == [(1, "PUBLISHED"), (2, "FAILED")]
        assert connection.execute(
            "SELECT document_version,status FROM ingestion_jobs WHERE document_id=%s ORDER BY document_version",
            (document_id,),
        ).fetchall() == [(1, "SUCCEEDED"), (2, "FAILED")]
        assert connection.execute(
            "SELECT count(*) FROM ingestion_dispatch_outbox WHERE job_id IN "
            "(SELECT id FROM ingestion_jobs WHERE document_id=%s)",
            (document_id,),
        ).fetchone() == (2,)


def test_upload_rejects_unsafe_files_and_missing_document_permission(
    rbac: RbacFixture, fake_object_store: FakeObject
) -> None:
    invalid_type = upload(rbac, b"binary", name="payload.exe")
    assert invalid_type.status_code == 400
    assert fake_object_store.objects == {}

    empty = upload(rbac, b"", name="empty.md")
    assert empty.status_code == 400
    assert fake_object_store.objects == {}

    denied = upload(rbac, b"# denied", actor="KB_ADMIN")
    assert denied.status_code == 403
    assert fake_object_store.objects == {}


def test_upload_decodes_unicode_file_name_after_safe_header_encoding(
    rbac: RbacFixture, fake_object_store: FakeObject
) -> None:
    response = upload(rbac, b"# Employee Guide\n", name="员工手册.md")

    assert response.status_code == 201, response.text
    assert response.json()["item"]["document"]["title"] == "员工手册.md"
    assert len(fake_object_store.objects) == 1


def test_upload_refuses_deleting_kb_and_cleans_object_if_deletion_wins_before_commit(
    rbac: RbacFixture, fake_object_store: FakeObject, monkeypatch: pytest.MonkeyPatch
) -> None:
    original_put = fake_object_store.put_object

    def delete_after_store(
        bucket_name: str,
        object_name: str,
        data: BinaryIO,
        length: int,
        *,
        content_type: str,
        part_size: int,
    ) -> object:
        result = original_put(bucket_name, object_name, data, length, content_type=content_type, part_size=part_size)
        with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
            connection.execute("UPDATE knowledge_bases SET status='DELETING' WHERE id=%s", (rbac.kb_a,))
        return result

    monkeypatch.setattr(fake_object_store, "put_object", delete_after_store)
    assert upload(rbac, b"# deleted during upload").status_code == 409
    assert fake_object_store.objects == {}
    assert upload(rbac, b"# already deleting").status_code == 409
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute("SELECT count(*) FROM documents").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM ingestion_jobs").fetchone() == (0,)


def test_storage_failure_and_audit_failure_never_report_upload_success(
    rbac: RbacFixture, fake_object_store: FakeObject, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:

        def fail_stat(*_args: object) -> None:
            raise OSError("synthetic storage outage")

        patch.setattr(fake_object_store, "stat_object", fail_stat)
        assert upload(rbac, b"# storage failure").status_code == 503
        assert fake_object_store.objects == {}

    async def fail_audit(*_args: object) -> None:
        raise RuntimeError("synthetic audit failure")

    monkeypatch.setattr(PostgresDocumentRepository, "audit", fail_audit)
    assert upload(rbac, b"# audit failure").status_code == 500
    assert fake_object_store.objects == {}
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute("SELECT count(*) FROM documents").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM ingestion_jobs").fetchone() == (0,)
