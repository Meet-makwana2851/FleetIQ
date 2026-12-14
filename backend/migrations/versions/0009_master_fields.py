"""Add service tracking and driver license fields to master_vehicles and master_drivers."""

import sqlalchemy as sa
from alembic import op


revision = "0009_master_fields"
down_revision = "0008_user_sessions"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("master_vehicles", sa.Column("last_service_date", sa.Date(), nullable=True))
    op.add_column("master_vehicles", sa.Column("last_service_odometer_km", sa.Numeric(16, 3), nullable=True))
    op.add_column("master_drivers", sa.Column("phone", sa.String(length=40), nullable=True))
    op.add_column("master_drivers", sa.Column("license_number", sa.String(length=80), nullable=True))
    op.add_column("master_drivers", sa.Column("license_expiry", sa.Date(), nullable=True))


def downgrade():
    op.drop_column("master_drivers", "license_expiry")
    op.drop_column("master_drivers", "license_number")
    op.drop_column("master_drivers", "phone")
    op.drop_column("master_vehicles", "last_service_odometer_km")
    op.drop_column("master_vehicles", "last_service_date")
