"""Add ml_predictions and intelligence_recommendations tables with RLS."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0006_intelligence_predictions"
down_revision = "0005_master_and_vehicle_daily"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ml_predictions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.tenant_id"), nullable=False, index=True),
        sa.Column("model_type", sa.String(length=50), nullable=False),
        sa.Column("tier", sa.String(length=40), nullable=False),
        sa.Column("target_period", sa.String(length=20), nullable=False),
        sa.Column("predicted_value", sa.Numeric(18, 2), nullable=False),
        sa.Column("lower_bound", sa.Numeric(18, 2), nullable=True),
        sa.Column("upper_bound", sa.Numeric(18, 2), nullable=True),
        sa.Column("confidence_note", sa.Text(), nullable=False),
        sa.Column("data_points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_table(
        "intelligence_recommendations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.tenant_id"), nullable=False, index=True),
        sa.Column("insight_type", sa.String(length=50), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("estimated_contribution_inr", sa.Numeric(18, 2), nullable=True),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    for table in ("ml_predictions", "intelligence_recommendations"):
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(
            f'''CREATE POLICY tenant_isolation ON "{table}"
            USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)'''
        )


def downgrade():
    for table in ("intelligence_recommendations", "ml_predictions"):
        op.execute(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"')
        op.execute(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY')
        op.drop_table(table)
