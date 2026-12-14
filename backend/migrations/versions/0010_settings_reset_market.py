"""Add tenant_settings, password_reset_tokens, email_verified, and external market tables."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0010_settings_reset_market"
down_revision = "0009_master_fields"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.create_table(
        "tenant_settings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.tenant_id"), nullable=False, unique=True, index=True),
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="INR"),
        sa.Column("retention_uploads_days", sa.Integer(), nullable=False, server_default="365"),
        sa.Column("retention_errors_days", sa.Integer(), nullable=False, server_default="180"),
        sa.Column("retention_predictions_days", sa.Integer(), nullable=False, server_default="365"),
        sa.Column("retention_audit_days", sa.Integer(), nullable=False, server_default="730"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.execute('ALTER TABLE "tenant_settings" ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE "tenant_settings" FORCE ROW LEVEL SECURITY')
    op.execute(
        '''CREATE POLICY tenant_isolation ON "tenant_settings"
        USING (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)'''
    )
    op.create_table(
        "password_reset_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True, index=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_table(
        "market_data_sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("publisher", sa.String(length=200), nullable=False),
        sa.Column("dataset_name", sa.String(length=200), nullable=False, unique=True),
        sa.Column("licence", sa.String(length=200), nullable=False),
        sa.Column("methodology_notes", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_table(
        "market_corridor_flows",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("market_data_sources.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("origin_state", sa.String(length=120), nullable=False),
        sa.Column("destination_state", sa.String(length=120), nullable=False),
        sa.Column("reporting_period", sa.String(length=40), nullable=False),
        sa.Column("consignment_count", sa.Integer(), nullable=False),
        sa.Column("charged_weight_tonnes", sa.Numeric(16, 2), nullable=False),
        sa.Column("declared_value_inr", sa.Numeric(18, 2), nullable=False),
        sa.Column("original_unit", sa.String(length=60), nullable=False),
        sa.Column("normalized_unit", sa.String(length=60), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )


def downgrade():
    op.drop_table("market_corridor_flows")
    op.drop_table("market_data_sources")
    op.drop_table("password_reset_tokens")
    op.execute('DROP POLICY IF EXISTS tenant_isolation ON "tenant_settings"')
    op.execute('ALTER TABLE "tenant_settings" DISABLE ROW LEVEL SECURITY')
    op.drop_table("tenant_settings")
    op.drop_column("users", "email_verified")
