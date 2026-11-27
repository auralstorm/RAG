"""Verify document intake against live policy, PostgreSQL and an isolated object store."""

import hashlib
from collections.abc import Generator
from contextlib import contextmanager
from typing import BinaryIO
from urllib.parse import quote

import pytest
from app.adapters.postgres import postgres_conninfo
from app.core import documents as document_core
from app.core.config import Settings
from app.modules.documents.infrastructure.postgres import PostgresDocumentRepository
from psycopg import Connection
from tests.test_rbac_postgres import ORIGIN, RbacFixture
from tests.test_rbac_postgres import rbac as rbac

pytestmark = pytest.mark.infrastructure
pytest_plugins = ("tests.test_rbac_postgres",)
BASE = "/api/v1/admin/knowledge-bases"


class FakeObject:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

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

    def remove_object(self, bucket_name: str, object_name: str) -> None:
        self.objects.pop(object_name, None)


@pytest.fixture
def fake_object_store(monkeypatch: pytest.MonkeyPatch) -> FakeObject:
    store = FakeObject()

    @contextmanager
    def factory(_settings: Settings) -> Generator[FakeObject, None, None]:
        yield store

    monkeypatch.setattr(document_core, "open_s3_client", factory)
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
    job_id = item["ingestion_job"]["id"]
    job = rbac.admin.get(f"{BASE}/{rbac.kb_a}/ingestion-jobs/{job_id}")
    assert job.status_code == 200 and job.json()["status"] == "QUEUED"
    # Audit read-only has document.read and a KB read grant, so it may inspect job status.
    audit_job = rbac.clients["AUDIT_READONLY"].get(f"{BASE}/{rbac.kb_a}/ingestion-jobs/{job_id}")
    assert audit_job.status_code == 200 and audit_job.json()["id"] == job_id
    assert rbac.admin.get(f"{BASE}/{rbac.kb_b}/ingestion-jobs/{job_id}").status_code == 404

    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute("SELECT count(*) FROM documents").fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM document_versions").fetchone() == (1,)
        assert connection.execute("SELECT count(*) FROM ingestion_jobs").fetchone() == (1,)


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
