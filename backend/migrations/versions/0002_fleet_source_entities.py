"""Add tenant-scoped source tables for all 14 fleet schema entities."""
from alembic import op
from app.db import Base
from app import models  # noqa: F401
from app.source_schema import ENTITY_IMPORT_ORDER

revision = "0002_fleet_source_entities"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None


def upgrade():
    # create_all is additive here: 0001 already created the foundation tables.
    Base.metadata.create_all(bind=op.get_bind())
    for entity in ENTITY_IMPORT_ORDER:
        table = f"fleet_{entity}"
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f'''CREATE POLICY tenant_isolation ON "{table}"
            USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)''')


def downgrade():
    for entity in reversed(ENTITY_IMPORT_ORDER):
        table = f"fleet_{entity}"
        op.execute(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"')
        op.drop_table(table)
