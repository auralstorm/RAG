"""Track browser multipart uploads without exposing storage identifiers as facts."""

from alembic import op

revision = "0014_document_upload_sessions"
down_revision = "0013_ingestion_dispatch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Persist upload ownership and recovery state before issuing temporary part URLs."""
    op.execute(
        """
        CREATE TABLE document_upload_sessions (
            id uuid PRIMARY KEY,
            kb_id uuid NOT NULL REFERENCES knowledge_bases(id) ON DELETE RESTRICT,
            requester_user_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            idempotency_key uuid NOT NULL,
            trace_id char(32) NOT NULL CHECK (trace_id ~ '^[0-9a-f]{32}$' AND trace_id <> repeat('0',32)),
            title varchar(512) NOT NULL CHECK (title ~ '\\S'),
            mime_type varchar(128) NOT NULL CHECK (mime_type IN (
                'text/markdown','application/pdf',
                'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
            )),
            file_size bigint NOT NULL CHECK (file_size > 0),
            file_hash char(64) NOT NULL CHECK (file_hash ~ '^[0-9a-f]{64}$'),
            document_id uuid NOT NULL,
            document_version_id uuid NOT NULL,
            document_version integer NOT NULL CHECK (document_version > 0),
            expected_current_version integer CHECK (
                expected_current_version IS NULL OR expected_current_version > 0
            ),
            object_key varchar(1024),
            storage_upload_id varchar(1024),
            status varchar(16) NOT NULL CHECK (status IN (
                'UPLOADING','COMPLETING','ABORTING','COMPLETED','ABORTED','FAILED','EXPIRED'
            )),
            part_size_bytes integer NOT NULL CHECK (part_size_bytes >= 5242880),
            part_count integer NOT NULL CHECK (part_count BETWEEN 1 AND 10000),
            completion_parts jsonb CHECK (
                completion_parts IS NULL OR jsonb_typeof(completion_parts)='array'
            ),
            result_document_version_id uuid REFERENCES document_versions(id) ON DELETE RESTRICT,
            result_duplicate boolean NOT NULL DEFAULT false,
            expires_at timestamptz NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE(requester_user_id,idempotency_key),
            CHECK (expected_current_version IS NULL OR document_version=expected_current_version+1),
            CHECK ((status IN ('UPLOADING','COMPLETING','ABORTING')) = (object_key IS NOT NULL AND storage_upload_id IS NOT NULL)),
            CHECK ((status='COMPLETING') = (completion_parts IS NOT NULL)),
            CHECK ((status='COMPLETED') = (result_document_version_id IS NOT NULL)),
            CHECK (NOT result_duplicate OR status='COMPLETED'),
            CHECK (updated_at >= created_at),
            CHECK (expires_at > created_at)
        );
        CREATE INDEX ix_document_upload_sessions_expired
            ON document_upload_sessions(expires_at,id) WHERE status='UPLOADING';
        """
    )


def downgrade() -> None:
    """Remove upload-session facts without touching completed document versions."""
    op.execute("DROP TABLE document_upload_sessions")
