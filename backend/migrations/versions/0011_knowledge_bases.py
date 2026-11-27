"""Persist Knowledge Bases and bind KB access grants to real resources."""

from alembic import op

revision = "0011_knowledge_bases"
down_revision = "0010_conversations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create KB metadata, then reject orphan grants before adding their FK."""
    op.execute("""
        CREATE TABLE knowledge_bases (
            id uuid PRIMARY KEY,
            name varchar(200) NOT NULL CHECK (name ~ '\\S'),
            description varchar(4000) NOT NULL DEFAULT '',
            status varchar(24) NOT NULL CHECK (status IN ('ACTIVE','DISABLED','DELETING','DELETED')),
            embedding_model_id uuid NOT NULL REFERENCES models(id) ON DELETE RESTRICT,
            embedding_config_version varchar(128) NOT NULL CHECK (embedding_config_version ~ '\\S'),
            embedding_dimensions integer NOT NULL CHECK (embedding_dimensions > 0),
            active_index_version_id uuid,
            created_by uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            deleted_at timestamptz,
            CHECK (updated_at >= created_at),
            CHECK ((status='DELETED') = (deleted_at IS NOT NULL)),
            CHECK (deleted_at IS NULL OR (deleted_at >= created_at AND deleted_at <= updated_at))
        );
        CREATE INDEX ix_knowledge_bases_status_updated
            ON knowledge_bases(status,updated_at DESC,id);

        DO $$ BEGIN
            IF EXISTS (
                SELECT 1 FROM kb_resource_grants grant_row
                LEFT JOIN knowledge_bases kb ON kb.id=grant_row.kb_id
                WHERE kb.id IS NULL
            ) THEN
                RAISE EXCEPTION 'Cannot add KB grant foreign key while orphan grants exist; reconcile grants first';
            END IF;
        END $$;
        ALTER TABLE kb_resource_grants
            ADD CONSTRAINT fk_kb_resource_grants_knowledge_base
            FOREIGN KEY(kb_id) REFERENCES knowledge_bases(id) ON DELETE RESTRICT;
    """)


def downgrade() -> None:
    """Remove KB metadata only after dependants have been removed explicitly."""
    op.execute("""
        ALTER TABLE kb_resource_grants DROP CONSTRAINT fk_kb_resource_grants_knowledge_base;
        DROP TABLE knowledge_bases;
    """)
