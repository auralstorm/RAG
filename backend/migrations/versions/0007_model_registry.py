"""Persist versioned ModelConfig records tied to Providers."""

from alembic import op

revision = "0007_model_registry"
down_revision = "0006_provider_registry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(r"""
        CREATE TABLE models (
            id uuid PRIMARY KEY,
            provider_id uuid NOT NULL REFERENCES providers(id) ON DELETE RESTRICT,
            vendor_model_key varchar(256) NOT NULL CHECK (vendor_model_key ~ '\S'),
            display_name varchar(128) NOT NULL CHECK (display_name ~ '\S'),
            status varchar(24) NOT NULL CHECK (status IN ('ACTIVE','DISABLED')),
            capabilities text[] NOT NULL CHECK (
                cardinality(capabilities) > 0 AND
                capabilities <@ ARRAY['chat','streaming','embedding','reranker','tool_call','json_mode']::text[]
            ),
            tokenizer_version varchar(128) NOT NULL CHECK (tokenizer_version ~ '\S'),
            max_input_tokens integer NOT NULL CHECK (max_input_tokens > 0),
            context_window integer,
            max_output_tokens integer,
            embedding_dimension integer,
            max_batch_size integer,
            rpm_limit integer,
            tpm_limit integer,
            max_concurrency integer,
            is_default boolean NOT NULL DEFAULT false,
            weight numeric(9,3) NOT NULL DEFAULT 1 CHECK (weight > 0),
            config_version varchar(128) NOT NULL CHECK (config_version ~ '^[0-9a-f-]{36}$'),
            deleted_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CHECK (updated_at >= created_at),
            CHECK (
                ('chat' = ANY(capabilities)) = (context_window IS NOT NULL AND max_output_tokens IS NOT NULL)
            ),
            CHECK (
                ('embedding' = ANY(capabilities)) = (embedding_dimension IS NOT NULL)
            ),
            CHECK (
                (('embedding' = ANY(capabilities)) OR ('reranker' = ANY(capabilities))) =
                (max_batch_size IS NOT NULL)
            ),
            CHECK (context_window IS NULL OR (context_window > 0 AND max_input_tokens <= context_window)),
            CHECK (max_output_tokens IS NULL OR (max_output_tokens > 0 AND max_output_tokens <= context_window)),
            CHECK (embedding_dimension IS NULL OR embedding_dimension > 0),
            CHECK (max_batch_size IS NULL OR max_batch_size > 0),
            CHECK (rpm_limit IS NULL OR rpm_limit > 0),
            CHECK (tpm_limit IS NULL OR tpm_limit > 0),
            CHECK (max_concurrency IS NULL OR max_concurrency > 0)
        );
        CREATE UNIQUE INDEX uq_models_provider_vendor_key
            ON models(provider_id,lower(vendor_model_key)) WHERE deleted_at IS NULL;
        CREATE UNIQUE INDEX uq_models_active_default
            ON models((is_default)) WHERE deleted_at IS NULL AND status='ACTIVE' AND is_default;
        CREATE INDEX ix_models_provider_status ON models(provider_id,status,id) WHERE deleted_at IS NULL;

        CREATE TABLE model_config_versions (
            model_id uuid NOT NULL REFERENCES models(id) ON DELETE RESTRICT,
            config_version varchar(128) NOT NULL CHECK (config_version ~ '^[0-9a-f-]{36}$'),
            configuration jsonb NOT NULL CHECK (jsonb_typeof(configuration)='object'),
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (model_id,config_version)
        );
        CREATE FUNCTION reject_model_version_changes() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Model configuration versions are immutable';
        END;
        $$;
        CREATE TRIGGER immutable_model_versions BEFORE UPDATE OR DELETE ON model_config_versions
            FOR EACH ROW EXECUTE FUNCTION reject_model_version_changes();
    """)


def downgrade() -> None:
    """Drop ModelConfig metadata and immutable history."""
    op.execute("DROP TABLE model_config_versions; DROP FUNCTION reject_model_version_changes(); DROP TABLE models;")
