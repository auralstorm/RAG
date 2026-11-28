"""Persist owner-bound Chat conversations with soft deletion."""

from alembic import op

revision = "0010_conversations"
down_revision = "0009_optional_model_tokenizer"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the metadata table used by current Chat conversation routes."""
    op.execute("""
        CREATE TABLE conversations (
            id uuid PRIMARY KEY,
            owner_subject_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            title varchar(256) NOT NULL CHECK (title ~ '\\S'),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            deleted_at timestamptz,
            CHECK (updated_at >= created_at),
            CHECK (deleted_at IS NULL OR (deleted_at >= created_at AND deleted_at <= updated_at))
        );
        CREATE INDEX ix_conversations_owner_updated
            ON conversations(owner_subject_id,updated_at DESC,id) WHERE deleted_at IS NULL;
    """)


def downgrade() -> None:
    """Remove only conversation metadata created by this revision."""
    op.execute("DROP TABLE conversations")
