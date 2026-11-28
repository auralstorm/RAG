"""Persist uploaded document versions and the initial ingestion job intent."""

from alembic import op

revision = "0012_documents_ingestion"
down_revision = "0011_knowledge_bases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create upload facts without claiming that parsing or indexing completed."""
    op.execute(
        """
        CREATE TABLE documents (
            id uuid PRIMARY KEY,
            kb_id uuid NOT NULL REFERENCES knowledge_bases(id) ON DELETE RESTRICT,
            title varchar(512) NOT NULL CHECK (title ~ '\\S'),
            source_type varchar(24) NOT NULL CHECK (source_type IN ('UPLOAD','CONNECTOR')),
            current_version integer NOT NULL CHECK (current_version > 0),
            status varchar(24) NOT NULL CHECK (status IN ('ACTIVE','DELETING','DELETED')),
            acl_policy_id uuid,
            created_by uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            deleted_at timestamptz,
            CHECK (updated_at >= created_at),
            CHECK ((status='DELETED') = (deleted_at IS NOT NULL)),
            CHECK (deleted_at IS NULL OR (deleted_at >= created_at AND deleted_at <= updated_at))
        );
        CREATE INDEX ix_documents_kb_status_updated
            ON documents(kb_id,status,updated_at DESC,id);

        CREATE TABLE document_versions (
            id uuid PRIMARY KEY,
            document_id uuid NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
            kb_id uuid NOT NULL REFERENCES knowledge_bases(id) ON DELETE RESTRICT,
            version integer NOT NULL CHECK (version > 0),
            status varchar(24) NOT NULL CHECK (status IN (
                'UPLOADED','PARSING','PARSED','CHUNKING','EMBEDDING','INDEXING','INDEXED',
                'PUBLISHED','FAILED','DELETING','DELETED'
            )),
            mime_type varchar(128) NOT NULL CHECK (mime_type IN (
                'text/markdown','application/pdf',
                'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
            )),
            file_size bigint NOT NULL CHECK (file_size > 0),
            file_hash char(64) NOT NULL CHECK (file_hash ~ '^[0-9a-f]{64}$'),
            pipeline_version varchar(128) NOT NULL CHECK (pipeline_version ~ '\\S'),
            parser_name varchar(64),
            parser_version varchar(128),
            chunking_config_version varchar(128),
            original_bucket varchar(63) NOT NULL CHECK (original_bucket ~ '^[a-z0-9][a-z0-9.-]*[a-z0-9]$'),
            original_object_key varchar(1024) NOT NULL CHECK (original_object_key ~ '\\S'),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            published_at timestamptz,
            UNIQUE(document_id,version),
            CHECK (updated_at >= created_at),
            CHECK (published_at IS NULL OR (published_at >= created_at AND published_at <= updated_at))
        );
        CREATE INDEX ix_document_versions_kb_status
            ON document_versions(kb_id,status,updated_at DESC,id);
        CREATE UNIQUE INDEX uq_document_versions_kb_hash_active
            ON document_versions(kb_id,file_hash) WHERE status <> 'DELETED';

        CREATE TABLE ingestion_jobs (
            id uuid PRIMARY KEY,
            document_version_id uuid NOT NULL REFERENCES document_versions(id) ON DELETE RESTRICT,
            document_id uuid NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
            kb_id uuid NOT NULL REFERENCES knowledge_bases(id) ON DELETE RESTRICT,
            document_version integer NOT NULL CHECK (document_version > 0),
            job_type varchar(24) NOT NULL CHECK (job_type IN ('INGEST','REPROCESS','REINDEX','DELETE')),
            pipeline_version varchar(128) NOT NULL CHECK (pipeline_version ~ '\\S'),
            terminal_stage varchar(24) NOT NULL CHECK (terminal_stage IN (
                'PARSING','NORMALIZING','CHUNKING','EMBEDDING','INDEXING','VALIDATING','PUBLISHING','DELETING'
            )),
            status varchar(24) NOT NULL CHECK (status IN ('QUEUED','RUNNING','SUCCEEDED','FAILED','CANCELLED','TIMED_OUT')),
            stage varchar(24) NOT NULL CHECK (stage IN (
                'PARSING','NORMALIZING','CHUNKING','EMBEDDING','INDEXING','VALIDATING','PUBLISHING','DELETING'
            )),
            idempotency_key char(64) NOT NULL UNIQUE CHECK (idempotency_key ~ '^[0-9a-f]{64}$'),
            requester_subject_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            trace_id char(32) NOT NULL CHECK (trace_id ~ '^[0-9a-f]{32}$' AND trace_id <> repeat('0',32)),
            retry_count integer NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
            max_retries integer NOT NULL CHECK (max_retries >= 0),
            progress_completed_units integer NOT NULL DEFAULT 0 CHECK (progress_completed_units >= 0),
            progress_total_units integer CHECK (progress_total_units IS NULL OR progress_total_units >= 0),
            failure_code varchar(64),
            failure_message varchar(512),
            failure_retryable boolean,
            failure_outcome_unknown boolean,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            started_at timestamptz,
            finished_at timestamptz,
            UNIQUE(document_version_id,job_type,terminal_stage),
            CHECK (progress_total_units IS NULL OR progress_completed_units <= progress_total_units),
            CHECK ((failure_code IS NULL) = (failure_message IS NULL AND failure_retryable IS NULL AND failure_outcome_unknown IS NULL)),
            CHECK (updated_at >= created_at),
            CHECK (started_at IS NULL OR (started_at >= created_at AND started_at <= updated_at)),
            CHECK (finished_at IS NULL OR (finished_at >= created_at AND finished_at <= updated_at))
        );
        CREATE INDEX ix_ingestion_jobs_kb_created
            ON ingestion_jobs(kb_id,created_at DESC,id);
        CREATE INDEX ix_ingestion_jobs_status_created
            ON ingestion_jobs(status,created_at,id);
        """
    )


def downgrade() -> None:
    """Remove ingestion jobs before their document facts and original references."""
    op.execute(
        """
        DROP TABLE ingestion_jobs;
        DROP TABLE document_versions;
        DROP TABLE documents;
        """
    )
