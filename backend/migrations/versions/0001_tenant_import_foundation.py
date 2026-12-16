"""Create the complete FleetIQ baseline schema."""

from alembic import op
from app.db import Base
from app import models  # noqa: F401

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    # Create every table from the current SQLAlchemy models.
    Base.metadata.create_all(bind=bind)

    # Enable and force RLS on every table containing tenant_id.
    for table in Base.metadata.sorted_tables:
        if "tenant_id" not in table.columns:
            continue
        table_name = table.name
        op.execute(f'ALTER TABLE "{table_name}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table_name}" FORCE ROW LEVEL SECURITY')

        if table_name == "companies":
            op.execute(
                """CREATE POLICY tenant_isolation ON "companies" USING (
                    tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR
                    EXISTS (
                        SELECT 1 FROM memberships m
                        WHERE m.tenant_id = companies.tenant_id
                          AND m.user_id = NULLIF(current_setting('app.user_id', true), '')::uuid
                    )
                ) WITH CHECK (
                    tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
                )"""
            )
        elif table_name == "memberships":
            op.execute(
                """CREATE POLICY tenant_isolation ON "memberships" USING (
                    tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR
                    user_id = NULLIF(current_setting('app.user_id', true), '')::uuid
                ) WITH CHECK (
                    tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid
                )"""
            )
        else:
            op.execute(
                f'''CREATE POLICY tenant_isolation ON "{table_name}"
                USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)'''
            )


def downgrade():
    bind = op.get_bind()
    for table in reversed(Base.metadata.sorted_tables):
        if "tenant_id" not in table.columns:
            continue
        table_name = table.name
        op.execute(f'DROP POLICY IF EXISTS tenant_isolation ON "{table_name}"')
        op.execute(f'ALTER TABLE "{table_name}" DISABLE ROW LEVEL SECURITY')
    Base.metadata.drop_all(bind=bind)
