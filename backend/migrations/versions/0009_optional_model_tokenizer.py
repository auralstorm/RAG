"""Make tokenizer metadata and historical token reservations optional for hosted calls."""

from alembic import op

revision = "0009_optional_model_tokenizer"
down_revision = "0008_model_call_journal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE models ALTER COLUMN tokenizer_version DROP NOT NULL")
    op.execute("ALTER TABLE model_call_logs ALTER COLUMN reserved_tokens DROP NOT NULL")


def downgrade() -> None:
    # SET NOT NULL deliberately refuses newer rows with unknown/absent values.
    # Never fabricate token reservations, overwrite immutable snapshots or delete logs.
    op.execute("ALTER TABLE models ALTER COLUMN tokenizer_version SET NOT NULL")
    op.execute("ALTER TABLE model_call_logs ALTER COLUMN reserved_tokens SET NOT NULL")
