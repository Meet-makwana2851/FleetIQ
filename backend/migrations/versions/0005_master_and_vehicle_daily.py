"""Add master entities, vehicle status events, and fact_vehicle_daily with RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0005_master_and_vehicle_daily"
down_revision = "0004_review_and_jobs"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "master_vehicles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.tenant_id"), nullable=False, index=True),
        sa.Column("registration_number", sa.String(length=64), nullable=False),
        sa.Column("vehicle_type", sa.String(length=100), nullable=True),
        sa.Column("capacity_kg", sa.Numeric(14, 2), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "registration_number", name="uq_master_vehicle_reg"),
    )
    op.create_table(
        "master_drivers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.tenant_id"), nullable=False, index=True),
        sa.Column("driver_code", sa.String(length=200), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("employment_status", sa.String(length=30), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "driver_code", name="uq_master_driver_code"),
    )
    op.create_table(
        "master_customers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.tenant_id"), nullable=False, index=True),
        sa.Column("customer_code", sa.String(length=200), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("gstin", sa.String(length=20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "customer_code", name="uq_master_customer_code"),
    )
    op.create_table(
        "vehicle_status_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.tenant_id"), nullable=False, index=True),
        sa.Column("vehicle_reg", sa.String(length=64), nullable=False, index=True),
        sa.Column("event_date", sa.Date(), nullable=False, index=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("source_type", sa.String(length=30), nullable=False),
        sa.Column("source_ref_id", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('occupied', 'idle', 'maintenance')", name="ck_vehicle_event_status"),
    )
    op.create_table(
        "fact_vehicle_daily",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.tenant_id"), nullable=False, index=True),
        sa.Column("vehicle_reg", sa.String(length=64), nullable=False, index=True),
        sa.Column("fact_date", sa.Date(), nullable=False, index=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("trip_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("distance_km", sa.Numeric(16, 3), nullable=False, server_default="0"),
        sa.Column("revenue_inr", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("fuel_litres", sa.Numeric(16, 3), nullable=False, server_default="0"),
        sa.Column("maintenance_cost_inr", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.UniqueConstraint("tenant_id", "vehicle_reg", "fact_date", name="uq_fact_vehicle_daily"),
        sa.CheckConstraint("status IN ('occupied', 'idle', 'maintenance')", name="ck_fact_vehicle_status"),
    )
    for table in ("master_vehicles", "master_drivers", "master_customers", "vehicle_status_events", "fact_vehicle_daily"):
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(
            f'''CREATE POLICY tenant_isolation ON "{table}"
            USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)'''
        )


def downgrade():
    for table in ("fact_vehicle_daily", "vehicle_status_events", "master_customers", "master_drivers", "master_vehicles"):
        op.execute(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"')
        op.execute(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY')
        op.drop_table(table)
