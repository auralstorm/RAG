"""Record model call reservations, safe outcomes and provider usage without request content."""

from alembic import op

revision = "0008_model_call_journal"
down_revision = "0007_model_registry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE model_call_logs (
            reservation_id uuid PRIMARY KEY,
            request_id uuid NOT NULL UNIQUE,
            trace_id varchar(32) NOT NULL CHECK (trace_id ~ '^[0-9a-f]{32}$' AND trace_id <> repeat('0',32)),
            model_id uuid NOT NULL,
            config_version varchar(128) NOT NULL,
            provider_id uuid NOT NULL,
            provider_config_version varchar(128) NOT NULL,
            actor_ref varchar(70) NOT NULL CHECK (actor_ref ~ '^actor_[0-9a-f]{64}$'),
            purpose varchar(16) NOT NULL CHECK (purpose IN ('chat','admin')),
            operation varchar(16) NOT NULL CHECK (operation IN ('chat','embedding','rerank')),
            request_sha256 varchar(64) NOT NULL CHECK (request_sha256 ~ '^[0-9a-f]{64}$'),
            reserved_tokens bigint NOT NULL CHECK (reserved_tokens > 0),
            admission_limits jsonb NOT NULL CHECK (jsonb_typeof(admission_limits)='object'),
            status varchar(16) NOT NULL CHECK (status IN ('RUNNING','SUCCEEDED','FAILED','CANCELLED','UNKNOWN')),
            error_code varchar(32),
            outcome_unknown boolean NOT NULL DEFAULT false,
            usage jsonb CHECK (usage IS NULL OR jsonb_typeof(usage)='object'),
            started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            lease_expires_at timestamptz NOT NULL,
            finished_at timestamptz,
            elapsed_ms double precision CHECK (elapsed_ms IS NULL OR elapsed_ms >= 0),
            FOREIGN KEY (model_id,config_version) REFERENCES model_config_versions(model_id,config_version),
            FOREIGN KEY (provider_id,provider_config_version) REFERENCES provider_config_versions(provider_id,config_version),
            CHECK (lease_expires_at > started_at),
            CHECK ((status='RUNNING') = (finished_at IS NULL)),
            CHECK (status <> 'SUCCEEDED' OR (error_code IS NULL AND NOT outcome_unknown))
        );
        CREATE INDEX ix_model_calls_rate ON model_call_logs(model_id,started_at);
        CREATE INDEX ix_model_calls_leases ON model_call_logs(model_id,lease_expires_at)
            WHERE status='RUNNING' OR outcome_unknown;
    """)


def downgrade() -> None:
    op.execute("DROP TABLE model_call_logs")
