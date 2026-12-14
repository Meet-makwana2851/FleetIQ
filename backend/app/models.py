import uuid
from datetime import date, datetime, timezone
from sqlalchemy import Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, ForeignKeyConstraint, Integer, Numeric, String, Table, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base
from app.source_schema import ENTITY_FIELD_SETS, ENTITY_KEYS, ENTITY_FOREIGN_KEYS, ENTITY_IMPORT_ORDER, ENTITY_DATE_FIELDS, ENTITY_DATETIME_FIELDS, ENTITY_NUMERIC_FIELDS, ENTITY_BOOLEAN_FIELDS


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (CheckConstraint("id = tenant_id", name="ck_company_id_is_tenant"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", name="uq_membership_tenant_user"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(30), nullable=False, default="viewer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class Invitation(Base):
    __tablename__ = "invitations"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    invited_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class ImportBatch(Base):
    __tablename__ = "import_batches"
    __table_args__ = (UniqueConstraint("tenant_id", "id", name="uq_import_tenant_id"), UniqueConstraint("tenant_id", "file_sha256", name="uq_import_tenant_file_hash"))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="profiled")
    dataset_type: Mapped[str | None] = mapped_column(String(50))
    column_map: Mapped[dict | None] = mapped_column(JSONB)
    profile: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class SourceRow(Base):
    __tablename__ = "source_rows"
    __table_args__ = (UniqueConstraint("tenant_id", "id", name="uq_source_tenant_id"), UniqueConstraint("tenant_id", "batch_id", "row_number", name="uq_source_row_lineage"), ForeignKeyConstraint(["tenant_id", "batch_id"], ["import_batches.tenant_id", "import_batches.id"], name="fk_source_batch_same_tenant"))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_values: Mapped[dict] = mapped_column(JSONB, nullable=False)
    normalized_values: Mapped[dict | None] = mapped_column(JSONB)
    validation_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    validation_errors: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    corrections: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (ForeignKeyConstraint(["tenant_id", "batch_id"], ["import_batches.tenant_id", "import_batches.id"], name="fk_job_batch_same_tenant"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    job_type: Mapped[str] = mapped_column(String(50), nullable=False)
    queue_name: Mapped[str] = mapped_column(String(50), nullable=False, default="ingestion")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    result: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False)


class ImportApproval(Base):
    __tablename__ = "import_approvals"
    __table_args__ = (
        UniqueConstraint("tenant_id", "batch_id", "idempotency_key", name="uq_approval_idempotency"),
        ForeignKeyConstraint(["tenant_id", "batch_id"], ["import_batches.tenant_id", "import_batches.id"], name="fk_approval_batch_same_tenant"),
        CheckConstraint("decision IN ('approved', 'rejected', 'returned')", name="ck_approval_decision"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    reviewed_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    comments: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class TripRecord(Base):
    __tablename__ = "trips"
    __table_args__ = (UniqueConstraint("tenant_id", "trip_id", name="uq_trip_business_id"), UniqueConstraint("tenant_id", "source_row_id", name="uq_trip_source_row"), ForeignKeyConstraint(["tenant_id", "batch_id"], ["import_batches.tenant_id", "import_batches.id"], name="fk_trip_batch_tenant"), ForeignKeyConstraint(["tenant_id", "source_row_id"], ["source_rows.tenant_id", "source_rows.id"], name="fk_trip_source_tenant"))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    source_row_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    trip_id: Mapped[str] = mapped_column(String(200), nullable=False)
    vehicle_id: Mapped[str | None] = mapped_column(String(200))
    driver_id: Mapped[str | None] = mapped_column(String(200))
    customer_id: Mapped[str | None] = mapped_column(String(200))
    origin: Mapped[str | None] = mapped_column(String(300))
    destination: Mapped[str | None] = mapped_column(String(300))
    trip_date: Mapped[date | None] = mapped_column(Date)
    distance_km: Mapped[object | None] = mapped_column(Numeric(16, 3))
    revenue_inr: Mapped[object | None] = mapped_column(Numeric(18, 2))


class FuelTransaction(Base):
    __tablename__ = "fuel_transactions"
    __table_args__ = (UniqueConstraint("tenant_id", "transaction_id", name="uq_fuel_business_id"), UniqueConstraint("tenant_id", "source_row_id", name="uq_fuel_source_row"), ForeignKeyConstraint(["tenant_id", "batch_id"], ["import_batches.tenant_id", "import_batches.id"], name="fk_fuel_batch_tenant"), ForeignKeyConstraint(["tenant_id", "source_row_id"], ["source_rows.tenant_id", "source_rows.id"], name="fk_fuel_source_tenant"))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    source_row_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    transaction_id: Mapped[str | None] = mapped_column(String(200))
    vehicle_id: Mapped[str | None] = mapped_column(String(200))
    trip_id: Mapped[str | None] = mapped_column(String(200))
    fuel_date: Mapped[date | None] = mapped_column(Date)
    litres: Mapped[object] = mapped_column(Numeric(16, 3), nullable=False)
    amount_inr: Mapped[object | None] = mapped_column(Numeric(18, 2))
    odometer_km: Mapped[object | None] = mapped_column(Numeric(16, 3))


class ExpenseRecord(Base):
    __tablename__ = "expenses"
    __table_args__ = (UniqueConstraint("tenant_id", "expense_id", name="uq_expense_business_id"), UniqueConstraint("tenant_id", "source_row_id", name="uq_expense_source_row"), ForeignKeyConstraint(["tenant_id", "batch_id"], ["import_batches.tenant_id", "import_batches.id"], name="fk_expense_batch_tenant"), ForeignKeyConstraint(["tenant_id", "source_row_id"], ["source_rows.tenant_id", "source_rows.id"], name="fk_expense_source_tenant"))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    source_row_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    expense_id: Mapped[str | None] = mapped_column(String(200))
    trip_id: Mapped[str | None] = mapped_column(String(200))
    vehicle_id: Mapped[str | None] = mapped_column(String(200))
    expense_date: Mapped[date | None] = mapped_column(Date)
    category: Mapped[str | None] = mapped_column(String(200))
    amount_inr: Mapped[object] = mapped_column(Numeric(18, 2), nullable=False)


class MaintenanceRecord(Base):
    __tablename__ = "maintenance_records"
    __table_args__ = (UniqueConstraint("tenant_id", "maintenance_id", name="uq_maintenance_business_id"), UniqueConstraint("tenant_id", "source_row_id", name="uq_maintenance_source_row"), ForeignKeyConstraint(["tenant_id", "batch_id"], ["import_batches.tenant_id", "import_batches.id"], name="fk_maintenance_batch_tenant"), ForeignKeyConstraint(["tenant_id", "source_row_id"], ["source_rows.tenant_id", "source_rows.id"], name="fk_maintenance_source_tenant"))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    source_row_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    maintenance_id: Mapped[str | None] = mapped_column(String(200))
    vehicle_id: Mapped[str | None] = mapped_column(String(200))
    maintenance_date: Mapped[date] = mapped_column(Date, nullable=False)
    category: Mapped[str | None] = mapped_column(String(200))
    amount_inr: Mapped[object | None] = mapped_column(Numeric(18, 2))
    odometer_km: Mapped[object | None] = mapped_column(Numeric(16, 3))


class MasterVehicle(Base):
    __tablename__ = "master_vehicles"
    __table_args__ = (UniqueConstraint("tenant_id", "registration_number", name="uq_master_vehicle_reg"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    registration_number: Mapped[str] = mapped_column(String(64), nullable=False)
    vehicle_type: Mapped[str | None] = mapped_column(String(100))
    capacity_kg: Mapped[object | None] = mapped_column(Numeric(14, 2))
    last_service_date: Mapped[date | None] = mapped_column(Date)
    last_service_odometer_km: Mapped[object | None] = mapped_column(Numeric(16, 3))
    insurance_expiry: Mapped[date | None] = mapped_column(Date)
    fitness_expiry: Mapped[date | None] = mapped_column(Date)
    permit_expiry: Mapped[date | None] = mapped_column(Date)
    puc_expiry: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class MasterDriver(Base):
    __tablename__ = "master_drivers"
    __table_args__ = (UniqueConstraint("tenant_id", "driver_code", name="uq_master_driver_code"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    driver_code: Mapped[str] = mapped_column(String(200), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    license_number: Mapped[str | None] = mapped_column(String(80))
    license_expiry: Mapped[date | None] = mapped_column(Date)
    employment_status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class MasterCustomer(Base):
    __tablename__ = "master_customers"
    __table_args__ = (UniqueConstraint("tenant_id", "customer_code", name="uq_master_customer_code"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    customer_code: Mapped[str] = mapped_column(String(200), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    gstin: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class VehicleStatusEvent(Base):
    __tablename__ = "vehicle_status_events"
    __table_args__ = (CheckConstraint("status IN ('occupied', 'idle', 'maintenance')", name="ck_vehicle_event_status"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    vehicle_reg: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    source_ref_id: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class FactVehicleDaily(Base):
    __tablename__ = "fact_vehicle_daily"
    __table_args__ = (
        UniqueConstraint("tenant_id", "vehicle_reg", "fact_date", name="uq_fact_vehicle_daily"),
        CheckConstraint("status IN ('occupied', 'idle', 'maintenance')", name="ck_fact_vehicle_status"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    vehicle_reg: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    fact_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    trip_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    distance_km: Mapped[object] = mapped_column(Numeric(16, 3), nullable=False, default=0)
    revenue_inr: Mapped[object] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    fuel_litres: Mapped[object] = mapped_column(Numeric(16, 3), nullable=False, default=0)
    maintenance_cost_inr: Mapped[object] = mapped_column(Numeric(18, 2), nullable=False, default=0)


class MlPrediction(Base):
    __tablename__ = "ml_predictions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    model_type: Mapped[str] = mapped_column(String(50), nullable=False)
    tier: Mapped[str] = mapped_column(String(40), nullable=False)
    target_period: Mapped[str] = mapped_column(String(20), nullable=False)
    predicted_value: Mapped[object] = mapped_column(Numeric(18, 2), nullable=False)
    lower_bound: Mapped[object | None] = mapped_column(Numeric(18, 2))
    upper_bound: Mapped[object | None] = mapped_column(Numeric(18, 2))
    confidence_note: Mapped[str] = mapped_column(Text, nullable=False)
    data_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class IntelligenceRecommendation(Base):
    __tablename__ = "intelligence_recommendations"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    insight_type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    estimated_contribution_inr: Mapped[object | None] = mapped_column(Numeric(18, 2))
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class BookingRequest(Base):
    __tablename__ = "booking_requests"
    __table_args__ = (UniqueConstraint("tenant_id", "booking_code", name="uq_booking_tenant_code"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    booking_code: Mapped[str] = mapped_column(String(80), nullable=False)
    customer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    origin: Mapped[str] = mapped_column(String(200), nullable=False)
    destination: Mapped[str] = mapped_column(String(200), nullable=False)
    distance_km: Mapped[object] = mapped_column(Numeric(16, 3), nullable=False)
    offered_rate_inr: Mapped[object] = mapped_column(Numeric(18, 2), nullable=False)
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    assigned_vehicle_reg: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by_session_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class OptimizationRun(Base):
    __tablename__ = "optimization_runs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    run_type: Mapped[str] = mapped_column(String(30), nullable=False)
    total_expected_contribution_inr: Mapped[object] = mapped_column(Numeric(18, 2), nullable=False)
    assignments: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class TenantSetting(Base):
    __tablename__ = "tenant_settings"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), unique=True, nullable=False, index=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    retention_uploads_days: Mapped[int] = mapped_column(Integer, nullable=False, default=365)
    retention_errors_days: Mapped[int] = mapped_column(Integer, nullable=False, default=180)
    retention_predictions_days: Mapped[int] = mapped_column(Integer, nullable=False, default=365)
    retention_audit_days: Mapped[int] = mapped_column(Integer, nullable=False, default=730)
    fixed_cost_per_idle_day_inr: Mapped[object] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class MarketDataSource(Base):
    __tablename__ = "market_data_sources"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    publisher: Mapped[str] = mapped_column(String(200), nullable=False)
    dataset_name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    licence: Mapped[str] = mapped_column(String(200), nullable=False)
    methodology_notes: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


class MarketCorridorFlow(Base):
    __tablename__ = "market_corridor_flows"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("market_data_sources.id", ondelete="CASCADE"), nullable=False, index=True)
    origin_state: Mapped[str] = mapped_column(String(120), nullable=False)
    destination_state: Mapped[str] = mapped_column(String(120), nullable=False)
    reporting_period: Mapped[str] = mapped_column(String(40), nullable=False)
    consignment_count: Mapped[int] = mapped_column(Integer, nullable=False)
    charged_weight_tonnes: Mapped[object] = mapped_column(Numeric(16, 2), nullable=False)
    declared_value_inr: Mapped[object] = mapped_column(Numeric(18, 2), nullable=False)
    original_unit: Mapped[str] = mapped_column(String(60), nullable=False)
    normalized_unit: Mapped[str] = mapped_column(String(60), nullable=False)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False)


ENTITY_TABLES = {}
for entity in ENTITY_IMPORT_ORDER:
    field_columns = []
    for field in sorted(ENTITY_FIELD_SETS[entity]):
        if field in ENTITY_DATE_FIELDS:
            field_type = Date()
        elif field in ENTITY_DATETIME_FIELDS:
            field_type = DateTime(timezone=True)
        elif field in ENTITY_NUMERIC_FIELDS:
            field_type = Numeric(20, 6)
        elif field in ENTITY_BOOLEAN_FIELDS:
            field_type = Boolean()
        else:
            field_type = Text()
        field_columns.append(Column(field, field_type, nullable=field not in ENTITY_KEYS[entity]))
    constraints = [
        ForeignKeyConstraint(["tenant_id", "batch_id"], ["import_batches.tenant_id", "import_batches.id"], name=f"fk_{entity}_batch_tenant"),
        ForeignKeyConstraint(["tenant_id", "source_row_id"], ["source_rows.tenant_id", "source_rows.id"], name=f"fk_{entity}_source_tenant"),
        UniqueConstraint("tenant_id", *ENTITY_KEYS[entity], name=f"uq_{entity}_business_key"),
        UniqueConstraint("tenant_id", "source_row_id", name=f"uq_{entity}_source_row"),
    ]
    for field, parent in ENTITY_FOREIGN_KEYS.get(entity, {}).items():
        parent_key = ENTITY_KEYS[parent][0]
        constraints.append(ForeignKeyConstraint(["tenant_id", field], [f"fleet_{parent}.tenant_id", f"fleet_{parent}.{parent_key}"], name=f"fk_{entity}_{field}"))
    table = Table(
        f"fleet_{entity}", Base.metadata,
        Column("id", UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        Column("tenant_id", UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True),
        Column("batch_id", UUID(as_uuid=True), nullable=False, index=True),
        Column("source_row_id", UUID(as_uuid=True), nullable=False),
        *field_columns,
        *constraints,
    )
    ENTITY_TABLES[entity] = table


class Capability(Base):
    __tablename__ = "capabilities"
    __table_args__ = (UniqueConstraint("tenant_id", "key", name="uq_capability_tenant_key"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc, nullable=False)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.tenant_id"), nullable=False, index=True)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    subject_id: Mapped[str | None] = mapped_column(String(200))
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, nullable=False, index=True)
