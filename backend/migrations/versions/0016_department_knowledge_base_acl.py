"""Allow explicit department principals in knowledge-base ACLs."""

from alembic import op

revision = "0016_department_kb_acl"
down_revision = "0015_user_department_directory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE kb_resource_grants
            DROP CONSTRAINT kb_resource_grants_principal_type_check,
            ADD CONSTRAINT ck_kb_resource_grants_principal_type
                CHECK (principal_type IN ('USER','ROLE','ADMIN_USER','EMPLOYEE','DEPARTMENT')),
            ADD COLUMN department_ref uuid GENERATED ALWAYS AS (
                CASE WHEN principal_type='DEPARTMENT' THEN principal_id END
            ) STORED REFERENCES departments(id) ON DELETE RESTRICT;

        CREATE TRIGGER departments_policy
            AFTER INSERT OR UPDATE OR DELETE ON departments
            FOR EACH STATEMENT EXECUTE FUNCTION bump_policy_version();
        CREATE TRIGGER department_memberships_policy
            AFTER INSERT OR UPDATE OR DELETE ON department_memberships
            FOR EACH STATEMENT EXECUTE FUNCTION bump_policy_version();
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM kb_resource_grants WHERE principal_type='DEPARTMENT') THEN
                RAISE EXCEPTION 'Cannot downgrade while department knowledge-base grants exist';
            END IF;
        END $$;
        DROP TRIGGER department_memberships_policy ON department_memberships;
        DROP TRIGGER departments_policy ON departments;
        ALTER TABLE kb_resource_grants
            DROP COLUMN department_ref,
            DROP CONSTRAINT ck_kb_resource_grants_principal_type,
            ADD CONSTRAINT kb_resource_grants_principal_type_check
                CHECK (principal_type IN ('USER','ROLE','ADMIN_USER','EMPLOYEE'));
    """)
