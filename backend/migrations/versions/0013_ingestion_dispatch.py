"""Add a durable Celery outbox and worker leases for ingestion jobs."""

from alembic import op

revision = "0013_ingestion_dispatch"
down_revision = "0012_documents_ingestion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Keep dispatch intent transactional and make active worker ownership recoverable."""
    op.execute(
        """
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM ingestion_jobs WHERE status='RUNNING') THEN
                RAISE EXCEPTION 'Reconcile active ingestion jobs before installing worker lease constraints';
            END IF;
        END $$;

        ALTER TABLE ingestion_jobs
            ADD COLUMN lease_token uuid,
            ADD COLUMN lease_expires_at timestamptz;

        ALTER TABLE ingestion_jobs
            ADD CONSTRAINT ck_ingestion_job_lease_matches_running
            CHECK ((status='RUNNING') = (lease_token IS NOT NULL AND lease_expires_at IS NOT NULL));

        CREATE INDEX ix_ingestion_jobs_expired_lease
            ON ingestion_jobs(lease_expires_at,id) WHERE status='RUNNING';

        CREATE TABLE ingestion_dispatch_outbox (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES ingestion_jobs(id) ON DELETE RESTRICT,
            generation integer NOT NULL CHECK (generation >= 0),
            queue_name varchar(32) NOT NULL CHECK (queue_name IN ('ingestion','evaluation','cleanup')),
            status varchar(16) NOT NULL CHECK (status IN ('PENDING','LEASED','PUBLISHED','DEAD')),
            publish_attempts integer NOT NULL DEFAULT 0 CHECK (publish_attempts >= 0),
            available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            lease_token uuid,
            lease_expires_at timestamptz,
            published_at timestamptz,
            last_error_code varchar(64),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE(job_id,generation),
            CHECK ((status='LEASED') = (lease_token IS NOT NULL AND lease_expires_at IS NOT NULL)),
            CHECK ((status='PUBLISHED') = (published_at IS NOT NULL)),
            CHECK (updated_at >= created_at)
        );
        CREATE INDEX ix_ingestion_outbox_due
            ON ingestion_dispatch_outbox(status,available_at,created_at,id);

        -- Jobs uploaded before the outbox migration remain dispatchable after upgrade.
        INSERT INTO ingestion_dispatch_outbox(id,job_id,generation,queue_name,status)
        SELECT gen_random_uuid(),id,retry_count,
               CASE WHEN job_type='DELETE' THEN 'cleanup' ELSE 'ingestion' END,
               'PENDING'
        FROM ingestion_jobs
        WHERE status='QUEUED'
        ON CONFLICT(job_id,generation) DO NOTHING;

        CREATE TABLE ingestion_job_events (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES ingestion_jobs(id) ON DELETE RESTRICT,
            sequence_no integer NOT NULL CHECK (sequence_no > 0),
            stage varchar(24) NOT NULL CHECK (stage IN (
                'PARSING','NORMALIZING','CHUNKING','EMBEDDING','INDEXING','VALIDATING','PUBLISHING','DELETING'
            )),
            event_type varchar(24) NOT NULL CHECK (event_type IN (
                'STARTED','PROGRESS','STAGE_SUCCEEDED','FAILED','RETRY_SCHEDULED','SUCCEEDED','CANCELLED','TIMED_OUT'
            )),
            attempt integer NOT NULL CHECK (attempt > 0),
            progress_completed_units integer,
            progress_total_units integer,
            failure_code varchar(64),
            failure_message varchar(512),
            failure_retryable boolean,
            failure_outcome_unknown boolean,
            occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE(job_id,sequence_no),
            CHECK (progress_completed_units IS NULL OR progress_completed_units >= 0),
            CHECK (progress_total_units IS NULL OR (
                progress_total_units >= 0 AND progress_completed_units IS NOT NULL
                AND progress_total_units >= progress_completed_units
            )),
            CHECK ((failure_code IS NULL) = (
                failure_message IS NULL AND failure_retryable IS NULL AND failure_outcome_unknown IS NULL
            )),
            CHECK (failure_code IS NULL OR failure_code ~ '^[A-Z][A-Z0-9_]{0,63}$'),
            CHECK (NOT (failure_outcome_unknown AND failure_retryable))
        );
        CREATE INDEX ix_ingestion_job_events_job_sequence
            ON ingestion_job_events(job_id,sequence_no);
        """
    )


def downgrade() -> None:
    """Remove dispatch support before reverting the document/job schema."""
    op.execute(
        """
        DROP TABLE ingestion_job_events;
        DROP TABLE ingestion_dispatch_outbox;
        ALTER TABLE ingestion_jobs DROP CONSTRAINT ck_ingestion_job_lease_matches_running;
        ALTER TABLE ingestion_jobs DROP COLUMN lease_expires_at,DROP COLUMN lease_token;
        """
    )
