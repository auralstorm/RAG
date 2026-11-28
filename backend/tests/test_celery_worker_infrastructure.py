"""Exercise the durable outbox through PostgreSQL and a real RabbitMQ Celery worker."""

import time
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from threading import Event
from typing import Any, BinaryIO, Literal, cast
from urllib.parse import quote
from uuid import uuid4

import pytest
from app.adapters.postgres import postgres_conninfo
from app.core import documents as document_core
from app.core.config import Settings
from app.modules.documents.domain.contracts import DocumentVersionRef
from app.modules.ingestion.domain.contracts import (
    IngestionFailure,
    IngestionJobClaim,
    IngestionJobType,
    IngestionProgress,
    IngestionStage,
    ingestion_job_key,
)
from app.modules.ingestion.infrastructure.dispatch import IngestionDispatchRepository
from app.workers.celery_app import broker_url, celery_app
from celery.contrib.testing.worker import start_worker
from psycopg import Connection
from psycopg.rows import DictRow
from tests.test_rbac_postgres import ORIGIN, RbacFixture
from tests.test_rbac_postgres import rbac as rbac

pytestmark = pytest.mark.infrastructure
pytest_plugins = ("tests.test_rbac_postgres",)
BASE = "/api/v1/admin/knowledge-bases"


class MemoryObjectStore:
    """Keep the upload test isolated from RustFS while preserving stored bytes."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put_object(
        self,
        _bucket: str,
        object_name: str,
        data: BinaryIO,
        _length: int,
        *,
        content_type: str,
        part_size: int,
    ) -> None:
        assert content_type == "text/markdown" and part_size >= 5_242_880
        self.objects[object_name] = data.read()

    def stat_object(self, _bucket: str, object_name: str) -> object:
        return type("Stat", (), {"size": len(self.objects[object_name])})()

    def remove_object(self, _bucket: str, object_name: str) -> None:
        self.objects.pop(object_name, None)


@pytest.fixture
def memory_object_store(monkeypatch: pytest.MonkeyPatch) -> MemoryObjectStore:
    store = MemoryObjectStore()

    @contextmanager
    def factory(_settings: Settings) -> Generator[MemoryObjectStore, None, None]:
        yield store

    monkeypatch.setattr(document_core, "open_document_object_store", factory)
    return store


def upload(rbac: RbacFixture) -> str:
    response = rbac.admin.post(
        f"{BASE}/{rbac.kb_a}/documents",
        headers={
            "Origin": ORIGIN,
            "X-CSRF-Token": rbac.csrf["SUPER_ADMIN"],
            "X-File-Name": quote("worker.md", safe=""),
            "Content-Type": "text/markdown",
            "Content-Length": "8",
        },
        content=b"# worker",
    )
    assert response.status_code == 201, response.text
    return response.json()["item"]["ingestion_job"]["id"]


def test_worker_claim_is_fenced_and_retry_adds_one_durable_generation(
    rbac: RbacFixture, memory_object_store: MemoryObjectStore
) -> None:
    job_id = upload(rbac)
    repository = IngestionDispatchRepository(rbac.auth.settings)
    initial = repository.claim_outbox(limit=10, lease_seconds=30)
    assert len(initial) == 1
    first_message = initial[0]
    assert first_message.job_id.hex == job_id.replace("-", "")
    assert repository.mark_published(first_message)

    first_claim = repository.claim_job(first_message.job_id, 0, lease_seconds=60)
    assert first_claim is not None
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute(
            "SELECT status FROM document_versions WHERE id=(SELECT document_version_id FROM ingestion_jobs WHERE id=%s)",
            (first_message.job_id,),
        ).fetchone() == ("PARSING",)
    progress = IngestionProgress(completed_units=1, total_units=3)
    assert repository.record_progress(first_claim, progress)
    assert repository.record_progress(first_claim, progress)
    with pytest.raises(ValueError, match="cannot move backwards"):
        repository.record_progress(first_claim, IngestionProgress(completed_units=0, total_units=3))
    assert repository.claim_job(first_message.job_id, 0, lease_seconds=60) is None
    assert repository.heartbeat(first_claim, lease_seconds=60)

    # Simulate a dead worker after its broker delivery was acknowledged. The
    # periodic recovery scan must fence the old lease and create generation one.
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        connection.execute(
            "UPDATE ingestion_jobs SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s",
            (first_message.job_id,),
        )
    assert not repository.heartbeat(first_claim, lease_seconds=60)
    assert not repository.record_progress(first_claim, IngestionProgress(completed_units=2, total_units=3))
    assert (
        repository.fail_claim(
            first_claim,
            IngestionFailure(
                code="LATE_WORKER",
                message="An expired lease cannot be renewed or completed.",
                retryable=False,
                outcome_unknown=False,
            ),
        )
        == "STALE"
    )
    assert repository.recover_expired_jobs() == (first_message.job_id,)
    assert (
        repository.fail_claim(
            first_claim,
            IngestionFailure(
                code="STALE_WORKER",
                message="A stale worker cannot overwrite recovery.",
                retryable=False,
                outcome_unknown=False,
            ),
        )
        == "STALE"
    )

    recovered_message = repository.claim_outbox(limit=10, lease_seconds=30)
    assert len(recovered_message) == 1 and recovered_message[0].generation == 1
    assert repository.mark_published(recovered_message[0])
    recovered_claim = repository.claim_job(first_message.job_id, 1, lease_seconds=60)
    assert recovered_claim is not None
    transient = IngestionFailure(
        code="SYNTHETIC_TRANSIENT",
        message="Synthetic retryable failure",
        retryable=True,
        outcome_unknown=False,
    )
    assert repository.fail_claim(recovered_claim, transient) == "RETRIED"
    assert repository.fail_claim(recovered_claim, transient) == "STALE"

    retried_message = repository.claim_outbox(limit=10, lease_seconds=30)
    assert len(retried_message) == 1 and retried_message[0].generation == 2
    assert repository.mark_published(retried_message[0])
    final_claim = repository.claim_job(first_message.job_id, 2, lease_seconds=60)
    assert final_claim is not None
    permanent = IngestionFailure(
        code="SYNTHETIC_PERMANENT",
        message="Synthetic terminal failure",
        retryable=False,
        outcome_unknown=False,
    )
    assert repository.fail_claim(final_claim, permanent) == "FAILED"

    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute(
            "SELECT status,retry_count,failure_code FROM ingestion_jobs WHERE id=%s",
            (first_message.job_id,),
        ).fetchone() == ("FAILED", 2, "SYNTHETIC_PERMANENT")
        assert connection.execute(
            "SELECT progress_completed_units,progress_total_units FROM ingestion_jobs WHERE id=%s",
            (first_message.job_id,),
        ).fetchone() == (1, 3)
        assert connection.execute(
            "SELECT status FROM document_versions WHERE id=(SELECT document_version_id FROM ingestion_jobs WHERE id=%s)",
            (first_message.job_id,),
        ).fetchone() == ("FAILED",)
        assert connection.execute(
            "SELECT status,generation FROM ingestion_dispatch_outbox WHERE job_id=%s ORDER BY generation",
            (first_message.job_id,),
        ).fetchall() == [("PUBLISHED", 0), ("PUBLISHED", 1), ("PUBLISHED", 2)]
        assert connection.execute(
            "SELECT sequence_no,event_type FROM ingestion_job_events WHERE job_id=%s ORDER BY sequence_no",
            (first_message.job_id,),
        ).fetchall() == [
            (1, "STARTED"),
            (2, "PROGRESS"),
            (3, "RETRY_SCHEDULED"),
            (4, "STARTED"),
            (5, "RETRY_SCHEDULED"),
            (6, "STARTED"),
            (7, "FAILED"),
        ]
        assert connection.execute(
            "SELECT progress_completed_units,progress_total_units FROM ingestion_job_events WHERE job_id=%s AND event_type='PROGRESS'",
            (first_message.job_id,),
        ).fetchone() == (1, 3)


def test_worker_advances_stages_and_version_facts_in_one_transaction(
    rbac: RbacFixture,
    memory_object_store: MemoryObjectStore,
) -> None:
    job_id = upload(rbac)
    document_response = rbac.admin.get(f"{BASE}/{rbac.kb_a}/documents?page=1&page_size=20")
    assert document_response.status_code == 200, document_response.text
    item = document_response.json()["items"][0]
    version_ref = DocumentVersionRef.model_validate(
        {
            key: item["version"][key]
            for key in ("schema_version", "document_version_id", "document_id", "kb_id", "document_version")
        }
    )
    key = ingestion_job_key(
        version_ref,
        item["version"]["pipeline_version"],
        IngestionJobType.INGEST,
        IngestionStage.CHUNKING,
    )
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        connection.execute(
            "UPDATE ingestion_jobs SET terminal_stage='CHUNKING',idempotency_key=%s WHERE id=%s",
            (key, job_id),
        )

    repository = IngestionDispatchRepository(rbac.auth.settings)
    message = repository.claim_outbox(limit=10, lease_seconds=30)[0]
    assert repository.mark_published(message)
    claim = repository.claim_job(message.job_id, 0, lease_seconds=60)
    assert claim is not None
    with pytest.raises(ValueError, match="parser binding"):
        repository.advance_stage(claim)

    parsed = repository.advance_stage(claim, parser_name="test-parser", parser_version="1.0")
    assert parsed is not None and not parsed.succeeded and parsed.next_claim is not None
    assert parsed.next_claim.stage is IngestionStage.NORMALIZING

    chunking = repository.advance_stage(parsed.next_claim, chunking_config_version="chunk-v1")
    assert chunking is not None and not chunking.succeeded and chunking.next_claim is not None
    assert chunking.next_claim.stage is IngestionStage.CHUNKING

    assert (
        repository.fail_claim(
            chunking.next_claim,
            IngestionFailure(
                code="SYNTHETIC_TRANSIENT",
                message="Synthetic retryable chunking failure",
                retryable=True,
                outcome_unknown=False,
            ),
        )
        == "RETRIED"
    )
    retry_message = repository.claim_outbox(limit=10, lease_seconds=30)[0]
    assert repository.mark_published(retry_message)
    retried_claim = repository.claim_job(retry_message.job_id, retry_message.generation, lease_seconds=60)
    assert retried_claim is not None and retried_claim.stage is IngestionStage.CHUNKING
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute(
            "SELECT status FROM document_versions WHERE id=%s",
            (version_ref.document_version_id,),
        ).fetchone() == ("CHUNKING",)

    completed = repository.advance_stage(retried_claim)
    assert completed is not None and completed.succeeded and completed.next_claim is None
    assert repository.advance_stage(claim) is None

    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute(
            "SELECT status,stage,lease_token,lease_expires_at FROM ingestion_jobs WHERE id=%s",
            (job_id,),
        ).fetchone() == ("SUCCEEDED", "CHUNKING", None, None)
        assert connection.execute(
            "SELECT status,parser_name,parser_version,chunking_config_version FROM document_versions WHERE id=%s",
            (version_ref.document_version_id,),
        ).fetchone() == ("CHUNKING", "test-parser", "1.0", "chunk-v1")
        assert connection.execute(
            "SELECT sequence_no,stage,event_type FROM ingestion_job_events WHERE job_id=%s ORDER BY sequence_no",
            (job_id,),
        ).fetchall() == [
            (1, "PARSING", "STARTED"),
            (2, "PARSING", "STAGE_SUCCEEDED"),
            (3, "NORMALIZING", "STAGE_SUCCEEDED"),
            (4, "CHUNKING", "RETRY_SCHEDULED"),
            (5, "CHUNKING", "STARTED"),
            (6, "CHUNKING", "STAGE_SUCCEEDED"),
            (7, "CHUNKING", "SUCCEEDED"),
        ]


def test_lease_recovery_holds_the_job_lock_through_the_retry_transition(
    rbac: RbacFixture,
    memory_object_store: MemoryObjectStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A heartbeat racing recovery cannot renew a lease after expiry was selected."""
    job_id = upload(rbac)
    repository = IngestionDispatchRepository(rbac.auth.settings)
    message = repository.claim_outbox(limit=10, lease_seconds=30)[0]
    assert repository.mark_published(message)
    claim = repository.claim_job(message.job_id, 0, lease_seconds=60)
    assert claim is not None
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        connection.execute(
            "UPDATE ingestion_jobs SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=%s",
            (job_id,),
        )

    transition_entered = Event()
    heartbeat_entered = Event()
    release_transition = Event()
    original_transition = getattr(repository, "_fail_claim_in_transaction")  # noqa: B009
    original_heartbeat = repository.heartbeat

    def pause_after_recovery_locks_job(
        connection: Connection[DictRow],
        job: IngestionJobClaim,
        failure: IngestionFailure,
        *,
        require_expired: bool,
    ) -> Literal["RETRIED", "FAILED", "STALE"]:
        transition_entered.set()
        if not release_transition.wait(timeout=5):
            raise TimeoutError("Test did not release the locked recovery transition")
        return original_transition(
            connection,
            job,
            failure,
            require_expired=require_expired,
        )

    def signal_heartbeat(worker_claim: IngestionJobClaim, *, lease_seconds: int) -> bool:
        heartbeat_entered.set()
        return original_heartbeat(worker_claim, lease_seconds=lease_seconds)

    monkeypatch.setattr(repository, "_fail_claim_in_transaction", pause_after_recovery_locks_job)
    monkeypatch.setattr(repository, "heartbeat", signal_heartbeat)

    with ThreadPoolExecutor(max_workers=2) as executor:
        recovery = executor.submit(repository.recover_expired_jobs)
        assert transition_entered.wait(timeout=5)
        heartbeat = executor.submit(repository.heartbeat, claim, lease_seconds=60)
        assert heartbeat_entered.wait(timeout=5)
        assert not heartbeat.result(timeout=5), "An expired worker cannot renew its lease"
        competing_recovery = executor.submit(repository.recover_expired_jobs)
        assert competing_recovery.result(timeout=5) == (), "A second scanner must skip the locked job"
        release_transition.set()
        assert recovery.result(timeout=5) == (message.job_id,)


def test_exhausted_dispatch_marks_job_and_uploaded_version_failed(
    rbac: RbacFixture,
    memory_object_store: MemoryObjectStore,
) -> None:
    job_id = upload(rbac)
    repository = IngestionDispatchRepository(rbac.auth.settings)
    message = repository.claim_outbox(limit=10, lease_seconds=30)[0]

    assert repository.reschedule_publish(
        message,
        error_code="BROKER_PUBLISH_FAILED",
        max_attempts=1,
        retry_delay_seconds=0,
    )

    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute(
            "SELECT status,failure_code FROM ingestion_jobs WHERE id=%s",
            (job_id,),
        ).fetchone() == ("FAILED", "TASK_DISPATCH_FAILED")
        assert connection.execute(
            "SELECT status FROM document_versions WHERE id=(SELECT document_version_id FROM ingestion_jobs WHERE id=%s)",
            (job_id,),
        ).fetchone() == ("FAILED",)
        assert connection.execute(
            "SELECT status FROM ingestion_dispatch_outbox WHERE job_id=%s",
            (job_id,),
        ).fetchone() == ("DEAD",)


def test_claim_rejects_published_version_without_mutating_its_history(
    rbac: RbacFixture,
    memory_object_store: MemoryObjectStore,
) -> None:
    """A stale queued job must never turn a published version into a failure."""
    job_id = upload(rbac)
    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        connection.execute(
            """UPDATE document_versions
               SET status='PUBLISHED',parser_name='integration-fixture',parser_version=%s,
                   chunking_config_version=%s,published_at=clock_timestamp(),
                   updated_at=clock_timestamp()+interval '1 millisecond'
               WHERE id=(SELECT document_version_id FROM ingestion_jobs WHERE id=%s)""",
            (str(uuid4()), str(uuid4()), job_id),
        )
        published_row = connection.execute(
            "SELECT published_at FROM document_versions WHERE id=(SELECT document_version_id FROM ingestion_jobs WHERE id=%s)",
            (job_id,),
        ).fetchone()
        assert published_row is not None
        published_at = published_row[0]
        assert isinstance(published_at, datetime)

    repository = IngestionDispatchRepository(rbac.auth.settings)
    message = repository.claim_outbox(limit=10, lease_seconds=30)[0]
    assert repository.mark_published(message)

    assert repository.claim_job(message.job_id, 0, lease_seconds=60) is None

    with Connection.connect(postgres_conninfo(rbac.auth.settings)) as connection:
        assert connection.execute(
            "SELECT status,failure_code FROM ingestion_jobs WHERE id=%s",
            (job_id,),
        ).fetchone() == ("FAILED", "DOCUMENT_VERSION_STATE_CONFLICT")
        assert connection.execute(
            "SELECT status,published_at FROM document_versions WHERE id=(SELECT document_version_id FROM ingestion_jobs WHERE id=%s)",
            (job_id,),
        ).fetchone() == ("PUBLISHED", published_at)
        assert connection.execute(
            "SELECT event_type FROM ingestion_job_events WHERE job_id=%s ORDER BY sequence_no",
            (job_id,),
        ).fetchall() == [("FAILED",)]


def test_committed_outbox_reaches_celery_worker_and_duplicate_delivery_is_a_noop(
    rbac: RbacFixture,
    memory_object_store: MemoryObjectStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use test-profile PostgreSQL and RabbitMQ; no in-memory Celery/eager shortcut."""
    from app.workers import tasks

    settings = rbac.auth.settings
    monkeypatch.setattr(tasks, "load_settings", lambda: settings)
    celery_app.conf.update(
        broker_url=broker_url(settings),
        task_always_eager=False,
        task_default_queue="ingestion",
    )
    job_id = upload(rbac)

    worker_context = cast(Any, start_worker)(
        celery_app,
        pool="solo",
        concurrency=1,
        queues=("ingestion",),
        perform_ping_check=False,
    )
    with worker_context:
        assert cast(Any, tasks.dispatch_due_outbox).run() == 1
        deadline = time.monotonic() + 15
        status = "QUEUED"
        while time.monotonic() < deadline:
            with Connection.connect(postgres_conninfo(settings)) as connection:
                row = connection.execute(
                    """SELECT j.status,j.failure_code,v.status
                       FROM ingestion_jobs j JOIN document_versions v ON v.id=j.document_version_id
                       WHERE j.id=%s""",
                    (job_id,),
                ).fetchone()
            assert row is not None
            status = str(row[0])
            if status == "FAILED":
                assert row[1] == "INGESTION_PIPELINE_NOT_CONFIGURED"
                assert row[2] == "FAILED"
                break
            time.sleep(0.1)
        assert status == "FAILED"

        # A redelivered copy cannot claim a terminal job or append another start event.
        celery_app.send_task(
            "app.workers.tasks.execute_ingestion_job",
            args=[job_id, 0],
            queue="ingestion",
            retry=False,
        )
        time.sleep(0.5)

    with Connection.connect(postgres_conninfo(settings)) as connection:
        assert connection.execute(
            "SELECT count(*) FROM ingestion_job_events WHERE job_id=%s AND event_type='STARTED'",
            (job_id,),
        ).fetchone() == (1,)
        assert connection.execute(
            "SELECT status FROM ingestion_dispatch_outbox WHERE job_id=%s AND generation=0",
            (job_id,),
        ).fetchone() == ("PUBLISHED",)
