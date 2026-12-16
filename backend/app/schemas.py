from uuid import UUID
from pydantic import BaseModel, EmailStr, Field


class RegisterIn(BaseModel):
    company_name: str = Field(min_length=2, max_length=200)
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    password: str = Field(min_length=12, max_length=200)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class InviteIn(BaseModel):
    email: EmailStr
    role: str = Field(pattern="^(admin|manager|analyst|viewer)$")


class InviteAcceptIn(BaseModel):
    token: str = Field(min_length=24, max_length=200)


class MappingIn(BaseModel):
    dataset_type: str = Field(pattern="^(trips|fuel|expenses|maintenance|fleet_customers|fleet_delivery_events|fleet_driver_monthly_metrics|fleet_drivers|fleet_facilities|fleet_fuel_purchases|fleet_loads|fleet_maintenance_records|fleet_routes|fleet_safety_incidents|fleet_trailers|fleet_trips|fleet_truck_utilization_metrics|fleet_trucks)$")
    # Keys are canonical names; values are the exact source headers.
    column_map: dict[str, str]
    units: dict[str, str] = {}


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    refresh_token: str | None = None


class RefreshIn(BaseModel):
    refresh_token: str | None = None


class RoleUpdateIn(BaseModel):
    role: str = Field(pattern="^(owner|admin|manager|analyst|viewer)$")


class TenantOut(BaseModel):
    id: UUID
    name: str
    role: str


class RowCorrectionIn(BaseModel):
    values: dict[str, str | int | float | None]


class ApprovalIn(BaseModel):
    decision: str = Field(pattern="^(approved|rejected|returned)$")
    idempotency_key: str = Field(min_length=4, max_length=120)
    comments: str | None = Field(default=None, max_length=1000)


class QuoteIn(BaseModel):
    origin: str = Field(min_length=1, max_length=200)
    destination: str = Field(min_length=1, max_length=200)
    distance_km: float = Field(gt=0, le=20000)
    target_margin_pct: float = Field(ge=0, le=80, default=18.0)
    fuel_price_inr_per_l: float | None = Field(default=None, gt=0, le=500)
    toll_and_driver_inr: float = Field(ge=0, default=0.0)
    has_return_load: bool = False


class AdvisorIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)


class BookingIn(BaseModel):
    booking_code: str = Field(min_length=2, max_length=80)
    customer_name: str = Field(min_length=2, max_length=200)
    origin: str = Field(min_length=1, max_length=200)
    destination: str = Field(min_length=1, max_length=200)
    distance_km: float = Field(gt=0, le=20000)
    offered_rate_inr: float = Field(gt=0, le=10000000)
    target_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class VehicleUpdateIn(BaseModel):
    vehicle_type: str | None = Field(default=None, max_length=100)
    capacity_kg: float | None = Field(default=None, gt=0, le=200000)
    status: str | None = Field(default=None, pattern="^(active|maintenance|inactive)$")
    last_service_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    insurance_expiry: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    fitness_expiry: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    permit_expiry: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    puc_expiry: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class DriverUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    license_number: str | None = Field(default=None, max_length=80)
    license_expiry: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    employment_status: str | None = Field(default=None, pattern="^(active|inactive|on_leave)$")


class TenantSettingIn(BaseModel):
    timezone: str | None = Field(default=None, min_length=2, max_length=64)
    currency: str | None = Field(default=None, pattern="^(INR)$")
    retention_uploads_days: int | None = Field(default=None, ge=30, le=3650)
    retention_errors_days: int | None = Field(default=None, ge=30, le=3650)
    retention_predictions_days: int | None = Field(default=None, ge=30, le=3650)
    retention_audit_days: int | None = Field(default=None, ge=90, le=3650)
    fixed_cost_per_idle_day_inr: float | None = Field(default=None, ge=0, le=1000000)


class WhatIfIn(BaseModel):
    action: str = Field(pattern="^(add_trucks|drop_lane)$")
    truck_count: int = Field(default=1, ge=1, le=100)
    lane_origin: str | None = Field(default=None, max_length=200)
    lane_destination: str | None = Field(default=None, max_length=200)


class PasswordResetRequestIn(BaseModel):
    email: EmailStr


class PasswordResetConfirmIn(BaseModel):
    token: str = Field(min_length=16, max_length=200)
    new_password: str = Field(min_length=12, max_length=200)


class EmailVerifyConfirmIn(BaseModel):
    token: str = Field(min_length=16, max_length=500)
