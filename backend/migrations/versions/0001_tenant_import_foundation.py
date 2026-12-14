"""Create tenant, identity and import foundation."""
from alembic import op
from app.db import Base
from app import models  # noqa: F401

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    for table in ("companies", "memberships", "invitations", "import_batches", "source_rows", "trips", "fuel_transactions", "expenses", "maintenance_records", "capabilities", "audit_events"):
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
    op.execute('''CREATE POLICY tenant_isolation ON companies USING (
        tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid OR
        EXISTS (SELECT 1 FROM memberships m WHERE m.tenant_id = companies.tenant_id AND m.user_id = nullif(current_setting('app.user_id', true), '')::uuid)
        ) WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)''')
    op.execute('''CREATE POLICY tenant_isolation ON memberships USING (
        tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid OR
        user_id = nullif(current_setting('app.user_id', true), '')::uuid
        ) WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)''')
    for table in ("invitations", "import_batches", "source_rows", "trips", "fuel_transactions", "expenses", "maintenance_records", "capabilities", "audit_events"):
        op.execute(f'''CREATE POLICY tenant_isolation ON "{table}"
            USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)''')


def downgrade():
    bind = op.get_bind()
    for table in ("audit_events", "capabilities", "maintenance_records", "expenses", "fuel_transactions", "trips", "source_rows", "import_batches", "invitations", "memberships", "companies"):
        op.execute(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"')
        op.execute(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY')
    Base.metadata.drop_all(bind=bind)
