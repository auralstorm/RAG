"""Add user directory gender and enterprise department membership facts."""

from alembic import op

revision = "0015_user_department_directory"
down_revision = "0014_document_upload_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE users ADD COLUMN gender varchar(16)
            CHECK (gender IS NULL OR gender IN ('male','female','undisclosed'));

        CREATE UNIQUE INDEX uq_platform_identity_per_user
            ON identities(user_id)
            WHERE provider_key='platform' AND issuer='urn:enterprise-rag:platform' AND deleted_at IS NULL;

        CREATE TABLE departments (
            id uuid PRIMARY KEY,
            name varchar(128) NOT NULL CHECK (name ~ '\\S'),
            parent_id uuid REFERENCES departments(id) ON DELETE RESTRICT,
            description varchar(500) NOT NULL DEFAULT '',
            status varchar(16) NOT NULL CHECK (status IN ('ACTIVE','DISABLED')),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            deleted_at timestamptz,
            CHECK (updated_at >= created_at),
            CHECK (deleted_at IS NULL OR (deleted_at >= created_at AND status='DISABLED')),
            CHECK (parent_id IS NULL OR parent_id <> id)
        );
        CREATE UNIQUE INDEX uq_departments_root_name
            ON departments (lower(name)) WHERE parent_id IS NULL AND deleted_at IS NULL;
        CREATE UNIQUE INDEX uq_departments_parent_name
            ON departments (parent_id, lower(name)) WHERE parent_id IS NOT NULL AND deleted_at IS NULL;
        CREATE INDEX ix_departments_parent ON departments(parent_id) WHERE deleted_at IS NULL;
        CREATE INDEX ix_departments_status ON departments(status) WHERE deleted_at IS NULL;
        CREATE TRIGGER departments_updated
            BEFORE UPDATE ON departments
            FOR EACH ROW EXECUTE FUNCTION set_iam_updated_at();

        CREATE TABLE department_memberships (
            department_id uuid NOT NULL REFERENCES departments(id) ON DELETE RESTRICT,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            duty varchar(16) NOT NULL CHECK (duty IN ('MEMBER','LEAD','DEPUTY')),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (department_id,user_id)
        );
        CREATE INDEX ix_department_memberships_user ON department_memberships(user_id,department_id);
        CREATE INDEX ix_department_memberships_department ON department_memberships(department_id,duty,user_id);
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE department_memberships;
        DROP TABLE departments;
        DROP INDEX uq_platform_identity_per_user;
        ALTER TABLE users DROP COLUMN gender;
    """)
