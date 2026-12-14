"""Store trip distance and duration fields as numeric values."""

from alembic import op


revision = "0003_trip_source_numeric_fields"
down_revision = "0002_fleet_source_entities"
branch_labels = None
depends_on = None


def upgrade():
    for field in ("actual_distance_miles", "actual_duration_hours", "idle_time_hours"):
        op.execute(
            f'ALTER TABLE "fleet_trips" ALTER COLUMN "{field}" TYPE NUMERIC(20, 6) '
            f'USING NULLIF(BTRIM("{field}"), \'\')::numeric'
        )


def downgrade():
    for field in ("actual_distance_miles", "actual_duration_hours", "idle_time_hours"):
        op.execute(f'ALTER TABLE "fleet_trips" ALTER COLUMN "{field}" TYPE TEXT USING "{field}"::text')
