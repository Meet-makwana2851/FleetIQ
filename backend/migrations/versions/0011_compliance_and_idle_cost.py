"""Add vehicle compliance expiry columns and tenant fixed_cost_per_idle_day_inr."""

import sqlalchemy as sa
from alembic import op


revision = "0011_compliance_and_idle_cost"
down_revision = "0010_settings_reset_market"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("master_vehicles", sa.Column("insurance_expiry", sa.Date(), nullable=True))
    op.add_column("master_vehicles", sa.Column("fitness_expiry", sa.Date(), nullable=True))
    op.add_column("master_vehicles", sa.Column("permit_expiry", sa.Date(), nullable=True))
    op.add_column("master_vehicles", sa.Column("puc_expiry", sa.Date(), nullable=True))
    op.add_column(
        "tenant_settings",
        sa.Column("fixed_cost_per_idle_day_inr", sa.Numeric(14, 2), nullable=False, server_default="0"),
    )


def downgrade():
    op.drop_column("tenant_settings", "fixed_cost_per_idle_day_inr")
    op.drop_column("master_vehicles", "puc_expiry")
    op.drop_column("master_vehicles", "permit_expiry")
    op.drop_column("master_vehicles", "fitness_expiry")
    op.drop_column("master_vehicles", "insurance_expiry")
