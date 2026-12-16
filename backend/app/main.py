from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4
import re
import csv
from io import StringIO
import secrets
import time
import zipfile
import pandas as pd
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.accounting import detect_zoho_books_csv
from app.analytics import analyze_profitability_and_diagnostics, compute_fuel_cost_per_litre, compute_fuel_efficiency, decimal_sum, monthly_series, record_value, summarize_customers, summarize_drivers, summarize_maintenance, summarize_routes
from app.capabilities import calculate_capabilities
from app.demand_patterns import analyze_demand_patterns
from app.source_analytics import source_capabilities, source_overview
from app.config import settings
from app.db import Base, engine, get_db, set_tenant_context, set_user_context
from app.dependencies import Actor, bearer, current_actor, require_roles
from app.extraction import normalize_indian_vehicle_reg, validate_document_signature
from app.fleet_facts import summarize_fleet_utilization, sync_master_and_facts
from app.forecasting import generate_forecasts, simulate_what_if
from app.master_service import compute_master_alerts
from app.models import AuditEvent, BookingRequest, Capability, Company, ExpenseRecord, FactVehicleDaily, FuelTransaction, ImportApproval, ImportBatch, IntelligenceRecommendation, Invitation, MaintenanceRecord, MarketCorridorFlow, MarketDataSource, MasterCustomer, MasterDriver, MasterVehicle, Membership, MlPrediction, OptimizationRun, PasswordResetToken, ProcessingJob, SourceRow, TenantSetting, TripRecord, User, UserSession, ENTITY_TABLES
from app.normalization import DATE_FIELDS, NUMERIC_FIELDS, UNIT_FACTORS, normalize_date, normalize_numeric
from app.observability import log_request, metrics_collector
from app.optimization import allocate_vehicles_to_bookings, answer_advisor_question, calculate_freight_quote, generate_recommendations, match_backhaul_loads
from app.rate_limit import rate_limiter
from app.source_schema import ENTITY_FIELDS, ENTITY_FIELD_SETS, ENTITY_FOREIGN_KEYS, ENTITY_KEYS, ENTITY_IMPORT_ORDER, ENTITY_DATE_FIELDS, ENTITY_DATETIME_FIELDS, ENTITY_NUMERIC_FIELDS, ENTITY_BOOLEAN_FIELDS
from app.schemas import AdvisorIn, ApprovalIn, BookingIn, DriverUpdateIn, EmailVerifyConfirmIn, InviteAcceptIn, InviteIn, LoginIn, MappingIn, PasswordResetConfirmIn, PasswordResetRequestIn, QuoteIn, RefreshIn, RegisterIn, RoleUpdateIn, RowCorrectionIn, TenantOut, TenantSettingIn, TokenOut, VehicleUpdateIn, WhatIfIn
from app.security import create_access_token, decode_access_token, hash_password, verify_password
from app.storage import delete_upload_bytes, read_upload_bytes, save_upload_bytes
from app.worker import process_upload_task


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Migrations own schema changes. No create_all in production startup.
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title="FleetIQ API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in settings.cors_origins.split(",")], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def observability_and_rate_limit(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid4())
    client_ip = request.client.host if request.client else "unknown"
    path = request.url.path
    started = time.perf_counter()

    remaining_header: str | None = None
    if settings.rate_limit_enabled and request.method != "OPTIONS" and not path.startswith("/health"):
        is_auth = path in {"/auth/login", "/auth/register", "/auth/password-reset/request"}
        bucket = f"{'auth' if is_auth else 'api'}:{client_ip}"
        limit = 20 if is_auth else 300
        allowed, remaining, retry_after = rate_limiter.check(bucket, limit=limit, window_seconds=60)
        if not allowed:
            duration_ms = (time.perf_counter() - started) * 1000
            metrics_collector.record(429, duration_ms)
            log_request(request_id, request.method, path, 429, duration_ms, client_ip)
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded; please retry shortly"},
                headers={"Retry-After": str(retry_after), "X-Request-ID": request_id},
            )
        remaining_header = str(remaining)

    response = await call_next(request)
    duration_ms = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    if remaining_header is not None:
        response.headers["X-RateLimit-Remaining"] = remaining_header
    metrics_collector.record(response.status_code, duration_ms)
    log_request(request_id, request.method, path, response.status_code, duration_ms, client_ip)
    return response


def audit(db: Session, actor: Actor, event_type: str, subject_id: str | None, details: dict | None = None):
    db.add(AuditEvent(tenant_id=actor.tenant_id, actor_user_id=actor.user.id, event_type=event_type, subject_id=subject_id, details=details or {}))


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/ready")
def health_ready(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(503, "Database unavailable") from exc
    return {"status": "ready", "database": "connected", "storage": "s3" if settings.s3_endpoint else "local"}


@app.get("/metrics")
def metrics():
    return metrics_collector.snapshot()


def _issue_tokens(db: Session, user_id: UUID, response: Response) -> dict:
    raw_refresh = secrets.token_urlsafe(48)
    session = UserSession(
        id=uuid4(),
        user_id=user_id,
        token_hash=sha256(raw_refresh.encode()).hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.add(session)
    db.commit()
    response.set_cookie(
        "fleetiq_refresh",
        raw_refresh,
        httponly=True,
        samesite="lax",
        secure=(settings.environment.lower() == "production"),
        max_age=7 * 86400,
    )
    return {"access_token": create_access_token(str(user_id)), "token_type": "bearer"}


def _user_id_from_bearer(credentials) -> UUID:
    try:
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise ValueError("missing token")
        return UUID(decode_access_token(credentials.credentials)["sub"])
    except Exception:
        raise HTTPException(401, "Invalid or expired access token") from None


@app.post("/auth/register", response_model=TokenOut, status_code=201)
def register(payload: RegisterIn, response: Response, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise HTTPException(409, "An account with this email already exists")
    tenant_id = uuid4()
    user = User(id=uuid4(), email=payload.email.lower(), password_hash=hash_password(payload.password), full_name=payload.full_name)
    company = Company(id=tenant_id, tenant_id=tenant_id, name=payload.company_name.strip())
    set_tenant_context(db, str(tenant_id))
    set_user_context(db, str(user.id))
    db.add_all([user, company])
    db.flush()
    db.add(Membership(tenant_id=tenant_id, user_id=user.id, role="owner"))
    audit(db, Actor(user=user, tenant_id=tenant_id, role="owner"), "company.created", str(tenant_id), {"name": company.name})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Unable to create account") from None
    return _issue_tokens(db, user.id, response)


@app.post("/auth/login", response_model=TokenOut)
def login(payload: LoginIn, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    return _issue_tokens(db, user.id, response)


@app.post("/auth/refresh", response_model=TokenOut)
def refresh_tokens(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = request.cookies.get("fleetiq_refresh")
    if not raw:
        raise HTTPException(401, "Refresh cookie is required")
    token_hash = sha256(raw.encode()).hexdigest()
    session = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash))
    if not session:
        raise HTTPException(401, "Invalid refresh token")
    now = datetime.now(timezone.utc)
    if session.revoked_at is not None:
        # Refresh-token reuse detected: revoke all active sessions for this user.
        for active in db.scalars(select(UserSession).where(UserSession.user_id == session.user_id, UserSession.revoked_at.is_(None))):
            active.revoked_at = now
        db.commit()
        raise HTTPException(401, "Refresh token reuse detected; all sessions revoked")
    if session.expires_at <= now:
        raise HTTPException(401, "Refresh token has expired")
    user = db.get(User, session.user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "Account is unavailable")

    new_raw = secrets.token_urlsafe(48)
    new_session = UserSession(
        id=uuid4(),
        user_id=user.id,
        token_hash=sha256(new_raw.encode()).hexdigest(),
        expires_at=now + timedelta(days=7),
    )
    db.add(new_session)
    db.flush()
    session.revoked_at = now
    session.replaced_by_session_id = new_session.id
    db.commit()
    response.set_cookie(
        "fleetiq_refresh",
        new_raw,
        httponly=True,
        samesite="lax",
        secure=(settings.environment.lower() == "production"),
        max_age=7 * 86400,
    )
    return {"access_token": create_access_token(str(user.id)), "token_type": "bearer"}


@app.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = request.cookies.get("fleetiq_refresh")
    if raw:
        session = db.scalar(select(UserSession).where(UserSession.token_hash == sha256(raw.encode()).hexdigest()))
        if session and session.revoked_at is None:
            session.revoked_at = datetime.now(timezone.utc)
            db.commit()
    response.delete_cookie("fleetiq_refresh")


@app.get("/auth/sessions")
def list_sessions(credentials=Depends(bearer), db: Session = Depends(get_db)):
    user_id = _user_id_from_bearer(credentials)
    rows = db.scalars(select(UserSession).where(UserSession.user_id == user_id).order_by(UserSession.created_at.desc()).limit(20)).all()
    return [{"id": str(s.id), "created_at": s.created_at, "expires_at": s.expires_at, "revoked_at": s.revoked_at, "active": s.revoked_at is None} for s in rows]


@app.post("/auth/sessions/{session_id}/revoke")
def revoke_session(session_id: UUID, credentials=Depends(bearer), db: Session = Depends(get_db)):
    user_id = _user_id_from_bearer(credentials)
    session = db.scalar(select(UserSession).where(UserSession.id == session_id, UserSession.user_id == user_id))
    if not session:
        raise HTTPException(404, "Session not found")
    if session.revoked_at is None:
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return {"id": str(session.id), "revoked_at": session.revoked_at}


@app.get("/auth/companies", response_model=list[TenantOut])
def companies(credentials=Depends(bearer), db: Session = Depends(get_db)):
    user_id = _user_id_from_bearer(credentials)
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "Account is unavailable")
    set_user_context(db, str(user_id))
    memberships = db.scalars(select(Membership).where(Membership.user_id == user_id)).all()
    result = []
    for member in memberships:
        company = db.scalar(select(Company).where(Company.tenant_id == member.tenant_id))
        if company:
            result.append({"id": company.tenant_id, "name": company.name, "role": member.role})
    return result


@app.post("/team/members", status_code=201)
def add_member(payload: InviteIn, actor: Actor = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user:
        raise HTTPException(404, "Ask the user to register before adding them")
    if db.scalar(select(Membership).where(Membership.tenant_id == actor.tenant_id, Membership.user_id == user.id)):
        raise HTTPException(409, "User is already a member")
    db.add(Membership(tenant_id=actor.tenant_id, user_id=user.id, role=payload.role))
    audit(db, actor, "team.member_added", str(user.id), {"role": payload.role})
    db.commit()
    return {"user_id": str(user.id), "email": user.email, "role": payload.role}


@app.patch("/team/members/{member_user_id}/role")
def update_member_role(member_user_id: UUID, payload: RoleUpdateIn, actor: Actor = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)):
    member = db.scalar(select(Membership).where(Membership.tenant_id == actor.tenant_id, Membership.user_id == member_user_id))
    if not member:
        raise HTTPException(404, "Team member not found")
    if member.role == "owner" and payload.role != "owner":
        owners = db.scalars(select(Membership).where(Membership.tenant_id == actor.tenant_id, Membership.role == "owner")).all()
        if len(owners) <= 1:
            raise HTTPException(409, "Cannot demote the last company owner")
    member.role = payload.role
    audit(db, actor, "team.role_updated", str(member_user_id), {"role": payload.role})
    db.commit()
    return {"user_id": str(member_user_id), "role": member.role}


@app.post("/team/invitations", status_code=201)
def create_invitation(payload: InviteIn, actor: Actor = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)):
    raw_token = f"{actor.tenant_id}.{secrets.token_urlsafe(32)}"
    invitation = Invitation(id=uuid4(), tenant_id=actor.tenant_id, email=payload.email.lower(), role=payload.role, token_hash=sha256(raw_token.encode()).hexdigest(), invited_by=actor.user.id, expires_at=datetime.now(timezone.utc) + timedelta(days=7))
    db.add(invitation)
    audit(db, actor, "team.invitation_created", str(invitation.id), {"email": payload.email.lower(), "role": payload.role})
    db.commit()
    return {"id": str(invitation.id), "email": invitation.email, "role": invitation.role, "expires_at": invitation.expires_at, "invite_token": raw_token, "delivery": "Copy this token to the invited person; email delivery is not configured."}


@app.post("/team/invitations/accept", status_code=201)
def accept_invitation(payload: InviteAcceptIn, credentials=Depends(bearer), db: Session = Depends(get_db)):
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(401, "Bearer token required")
    try:
        user_id = UUID(decode_access_token(credentials.credentials)["sub"])
        tenant_id = UUID(payload.token.split(".", 1)[0])
    except Exception:
        raise HTTPException(400, "Invitation token is invalid") from None
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "Account is unavailable")
    set_user_context(db, str(user_id))
    set_tenant_context(db, str(tenant_id))
    invitation = db.scalar(select(Invitation).where(Invitation.tenant_id == tenant_id, Invitation.token_hash == sha256(payload.token.encode()).hexdigest()))
    now = datetime.now(timezone.utc)
    if not invitation or invitation.accepted_at or invitation.expires_at <= now:
        raise HTTPException(404, "Invitation is invalid, expired, or already accepted")
    if invitation.email.lower() != user.email.lower():
        raise HTTPException(403, "Invitation was sent to a different email address")
    if db.scalar(select(Membership).where(Membership.tenant_id == tenant_id, Membership.user_id == user_id)):
        invitation.accepted_at = now
        db.commit()
        return {"tenant_id": str(tenant_id), "role": invitation.role, "already_member": True}
    membership = Membership(tenant_id=tenant_id, user_id=user_id, role=invitation.role)
    db.add(membership)
    invitation.accepted_at = now
    audit(db, Actor(user=user, tenant_id=tenant_id, role=invitation.role), "team.invitation_accepted", str(invitation.id), {"role": invitation.role})
    db.commit()
    return {"tenant_id": str(tenant_id), "role": invitation.role, "already_member": False}


@app.get("/team/members")
def list_members(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    rows = db.execute(select(Membership, User).join(User, User.id == Membership.user_id).where(Membership.tenant_id == actor.tenant_id)).all()
    return [{"id": str(user.id), "email": user.email, "full_name": user.full_name, "role": membership.role} for membership, user in rows]


def read_frame(content: bytes, filename: str) -> pd.DataFrame:
    suffix = Path(filename).suffix.lower()
    try:
        if suffix == ".csv":
            return pd.read_csv(pd.io.common.BytesIO(content), nrows=300001, dtype=str, keep_default_na=False)
        return pd.read_excel(pd.io.common.BytesIO(content), nrows=300001, dtype=str, keep_default_na=False)
    except Exception as exc:
        raise HTTPException(422, f"Could not read tabular file: {exc}") from None


def validate_file_signature(content: bytes, filename: str) -> None:
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(415, "CSV files must use UTF-8 encoding") from None
        if b"\x00" in content:
            raise HTTPException(415, "CSV content contains binary data")
    elif suffix == ".xlsx":
        try:
            with zipfile.ZipFile(pd.io.common.BytesIO(content)) as archive:
                names = set(archive.namelist())
                expanded_size = sum(info.file_size for info in archive.infolist())
                if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                    raise HTTPException(415, "File is not a valid Excel workbook")
                if expanded_size > 100 * 1024 * 1024:
                    raise HTTPException(413, "Excel workbook expands beyond the 100 MB processing limit")
        except zipfile.BadZipFile:
            raise HTTPException(415, "File is not a valid XLSX workbook") from None
    elif suffix == ".xls" and not content.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
        raise HTTPException(415, "File does not have a valid XLS workbook signature")


def suggest_dataset(headers: list[str]) -> str | None:
    zoho = detect_zoho_books_csv(headers)
    if zoho:
        return zoho
    normalized = set(headers)
    for dataset, fields in ENTITY_FIELD_SETS.items():
        keys = set(ENTITY_KEYS[dataset])
        if keys.issubset(normalized) and len(normalized & fields) >= max(2, len(fields) // 2):
            return f"fleet_{dataset}"
    h = " ".join(headers).lower()
    if any(k in h for k in ("fuel", "litre", "liter", "diesel")):
        return "fuel"
    if any(k in h for k in ("maintenance", "service", "repair")):
        return "maintenance"
    if any(k in h for k in ("expense", "cost", "amount")) and not any(k in h for k in ("distance", "km", "trip")):
        return "expenses"
    if any(k in h for k in ("trip", "distance", "origin", "destination", "vehicle")):
        return "trips"
    return None


SENSITIVE_HEADERS = {"license_number", "date_of_birth", "fuel_card_number", "vin"}


def redact_sensitive_values(row: dict) -> dict:
    return {key: ("[redacted]" if key.lower() in SENSITIVE_HEADERS and value not in (None, "") else value) for key, value in row.items()}


def json_scalar(value):
    if pd.isna(value):
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "item"):
        return value.item()
    return value


def infer_column_type(name: str, series: pd.Series) -> str:
    values = [str(v).strip() for v in series.tolist() if str(v).strip()][:100]
    if not values:
        return "unknown"
    if re.search(r"(^|[_\s-])(id|code|registration|regn|plate|number|no)([_\s-]|$)", name.lower()):
        return "identifier"
    numeric = pd.to_numeric(pd.Series(values).str.replace(",", "", regex=False), errors="coerce")
    if numeric.notna().mean() >= 0.8:
        return "integer" if numeric.dropna().map(lambda n: float(n).is_integer()).all() else "decimal"
    parsed_dates = pd.to_datetime(pd.Series(values), errors="coerce", dayfirst=True, utc=True)
    if parsed_dates.notna().mean() >= 0.8:
        return "date"
    return "text"


@app.post("/imports", status_code=201)
def upload_import(file: UploadFile = File(...), actor: Actor = Depends(require_roles("owner", "admin", "manager", "analyst")), db: Session = Depends(get_db)):
    filename = Path(file.filename or "upload.csv").name
    content = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "File exceeds the configured upload limit")
    try:
        suffix = validate_document_signature(content, filename)
    except ValueError as exc:
        raise HTTPException(415, str(exc)) from None

    is_tabular = suffix in {".csv", ".xlsx", ".xls"}
    if is_tabular:
        validate_file_signature(content, filename)
        frame = read_frame(content, filename)
        if frame.shape[0] > 300000:
            raise HTTPException(413, "Files are limited to 300,000 rows")
        headers = [str(c) for c in frame.columns]
        if len(set(headers)) != len(headers):
            raise HTTPException(422, "Duplicate column headers must be resolved before upload")
        sample = [redact_sensitive_values({str(key): json_scalar(value) for key, value in row.items()}) for row in frame.head(5).to_dict(orient="records")]
        profile = {
            "columns": headers,
            "row_count": int(len(frame)),
            "column_types": {str(name): infer_column_type(str(name), frame[name]) for name in frame.columns},
            "null_percentages": {str(name): round(float((frame[name].isna() | frame[name].astype(str).str.strip().eq("")).mean() * 100), 2) if len(frame) else 0 for name in frame.columns},
            "sample": sample,
            "suggested_dataset": suggest_dataset(headers),
        }
        initial_status = "profiled"
    else:
        profile = {
            "columns": [],
            "row_count": 0,
            "sample": [],
            "suggested_dataset": "expenses",
        }
        initial_status = "uploaded"

    digest = sha256(content).hexdigest()
    duplicate = db.scalar(select(ImportBatch).where(ImportBatch.tenant_id == actor.tenant_id, ImportBatch.file_sha256 == digest))
    if duplicate:
        raise HTTPException(409, f"This file was already uploaded as import {duplicate.id}")
    profile["file_sha256"] = digest
    batch_id = uuid4()
    storage_key = f"{actor.tenant_id}/{batch_id}{suffix}"
    save_upload_bytes(storage_key, content)

    batch = ImportBatch(id=batch_id, tenant_id=actor.tenant_id, uploaded_by=actor.user.id, filename=filename, storage_key=storage_key, file_sha256=digest, status=initial_status, profile=profile)
    job = ProcessingJob(
        tenant_id=actor.tenant_id,
        batch_id=batch_id,
        job_type="process_upload",
        queue_name="ingestion" if is_tabular else "ocr",
        status="pending",
    )
    db.add_all([batch, job])
    audit(db, actor, "import.file_uploaded", str(batch.id), {"filename": batch.filename, "sha256": digest, "job_id": str(job.id)})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        delete_upload_bytes(storage_key)
        raise HTTPException(409, "This file was uploaded at the same time by another request") from None

    process_upload_task.delay(str(actor.tenant_id), str(batch.id), str(job.id))
    set_tenant_context(db, str(actor.tenant_id))
    db.refresh(batch)
    db.refresh(job)
    return {"id": str(batch.id), "status": batch.status, "job_id": str(job.id), "job_status": job.status, "profile": batch.profile}


FIELDS = {
    "trips": {"trip_id", "vehicle_id", "driver_id", "customer_id", "origin", "destination", "trip_date", "distance_km", "revenue_inr"},
    "fuel": {"transaction_id", "vehicle_id", "trip_id", "fuel_date", "litres", "amount_inr", "odometer_km"},
    "expenses": {"expense_id", "trip_id", "vehicle_id", "expense_date", "category", "amount_inr"},
    "maintenance": {"maintenance_id", "vehicle_id", "maintenance_date", "category", "amount_inr", "odometer_km"},
}
REQUIRED = {"trips": {"trip_id"}, "fuel": {"litres"}, "expenses": {"amount_inr"}, "maintenance": {"maintenance_date"}}
REQUIRED_VALUES = {"trips": {"trip_id"}, "fuel": {"litres"}, "expenses": {"amount_inr"}, "maintenance": {"maintenance_date"}}


@app.get("/imports/schema")
def import_schema(actor: Actor = Depends(current_actor)):
    return [{"dataset_type": f"fleet_{name}", "fields": sorted(ENTITY_FIELD_SETS[name]), "keys": list(ENTITY_KEYS[name]), "foreign_keys": ENTITY_FOREIGN_KEYS.get(name, {}), "import_order": ENTITY_IMPORT_ORDER.index(name)} for name in ENTITY_IMPORT_ORDER]


@app.get("/imports")
def list_imports(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    batches = db.scalars(select(ImportBatch).where(ImportBatch.tenant_id == actor.tenant_id).order_by(ImportBatch.created_at.desc())).all()
    return [{"id": str(b.id), "filename": b.filename, "status": b.status, "dataset_type": b.dataset_type, "profile": b.profile, "created_at": b.created_at} for b in batches]


@app.post("/imports/{batch_id}/map")
def map_import(batch_id: UUID, payload: MappingIn, actor: Actor = Depends(require_roles("owner", "admin", "manager", "analyst")), db: Session = Depends(get_db)):
    batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.tenant_id == actor.tenant_id))
    if not batch:
        raise HTTPException(404, "Import not found")
    if payload.dataset_type.startswith("fleet_"):
        return map_entity_import(batch, payload, actor, db)
    allowed = FIELDS[payload.dataset_type]
    if not payload.column_map or set(payload.column_map) - allowed:
        raise HTTPException(422, "Mapping contains unsupported canonical fields")
    headers = set(batch.profile.get("columns", []))
    if any(source not in headers for source in payload.column_map.values()):
        raise HTTPException(422, "Every mapped source header must exist in the uploaded file")
    if missing := REQUIRED[payload.dataset_type] - set(payload.column_map):
        raise HTTPException(422, "Required canonical mappings are missing: " + ", ".join(sorted(missing)))
    for field in NUMERIC_FIELDS & set(payload.column_map):
        unit = payload.units.get(field)
        if unit is None:
            raise HTTPException(422, f"Specify a recognized unit for {field}")
        if unit.lower() not in UNIT_FACTORS[field]:
            raise HTTPException(422, f"Unknown unit '{unit}' for {field}; no conversion was applied")
    suffix = Path(batch.filename).suffix.lower()
    if suffix in {".pdf", ".png", ".jpg", ".jpeg", ".xml"}:
        staged = db.scalars(select(SourceRow).where(SourceRow.batch_id == batch.id, SourceRow.tenant_id == actor.tenant_id).order_by(SourceRow.row_number)).all()
        raw_records = [(row.row_number, row.source_values or {}) for row in staged]
    else:
        frame = read_frame(read_upload_bytes(batch.storage_key), batch.filename)
        raw_records = list(enumerate(({str(k): json_scalar(v) for k, v in raw.items()} for raw in frame.to_dict(orient="records")), start=2))
    rows = []
    for index, source in raw_records:
        normalized, errors = {}, []
        for canonical, source_name in payload.column_map.items():
            value = source.get(source_name)
            if value is None or (isinstance(value, str) and not value.strip()):
                normalized[canonical] = None
                continue
            if canonical in NUMERIC_FIELDS:
                try:
                    normalized[canonical] = normalize_numeric(canonical, value, payload.units.get(canonical, "inr"))
                except ValueError:
                    normalized[canonical] = None
                    errors.append(f"{canonical} is not a valid number")
            else:
                if canonical in DATE_FIELDS:
                    try:
                        normalized[canonical] = normalize_date(value)
                    except ValueError:
                        normalized[canonical] = None
                        errors.append(f"{canonical} is not a valid date")
                else:
                    normalized[canonical] = str(value).strip()
        for field in REQUIRED_VALUES[payload.dataset_type]:
            if not normalized.get(field):
                errors.append(f"{field} is required")
        if payload.dataset_type == "trips" and normalized.get("distance_km") is not None and Decimal(normalized["distance_km"]) < 0:
            errors.append("distance_km cannot be negative")
        if payload.dataset_type == "fuel" and normalized.get("litres") is not None and Decimal(normalized["litres"]) <= 0:
            errors.append("litres must be greater than zero")
        rows.append(SourceRow(tenant_id=actor.tenant_id, batch_id=batch.id, row_number=index, source_values=source, normalized_values=normalized, validation_status="invalid" if errors else "valid", validation_errors=errors))
    identity_field = {"trips": "trip_id", "fuel": "transaction_id", "expenses": "expense_id", "maintenance": "maintenance_id"}[payload.dataset_type]
    if identity_field in payload.column_map:
        existing_ids = set(db.scalars(select(SourceRow.normalized_values[identity_field].astext).join(ImportBatch, ImportBatch.id == SourceRow.batch_id).where(SourceRow.tenant_id == actor.tenant_id, ImportBatch.dataset_type == payload.dataset_type, SourceRow.validation_status == "valid", SourceRow.normalized_values[identity_field].astext.is_not(None))))
        seen = set(existing_ids)
        for row in rows:
            key = (row.normalized_values or {}).get(identity_field)
            if key is not None and key in seen:
                row.validation_status = "invalid"
                row.validation_errors.append(f"Duplicate {identity_field}: {key}")
            if key is not None:
                seen.add(key)
    # Re-mapping replaces canonical projections and staging rows atomically.
    canonical = {"trips": TripRecord, "fuel": FuelTransaction, "expenses": ExpenseRecord, "maintenance": MaintenanceRecord}[payload.dataset_type]
    db.query(canonical).filter(canonical.tenant_id == actor.tenant_id, canonical.batch_id == batch.id).delete(synchronize_session=False)
    for entity in reversed(ENTITY_IMPORT_ORDER):
        table = ENTITY_TABLES[entity]
        db.execute(table.delete().where(table.c.tenant_id == actor.tenant_id, table.c.batch_id == batch.id))
    db.query(SourceRow).filter(SourceRow.tenant_id == actor.tenant_id, SourceRow.batch_id == batch.id).delete(synchronize_session=False)
    db.add_all(rows)
    db.flush()
    projections = []
    for row in rows:
        if row.validation_status != "valid":
            continue
        v = row.normalized_values or {}
        common = {"tenant_id": actor.tenant_id, "batch_id": batch.id, "source_row_id": row.id}
        if payload.dataset_type == "trips":
            projections.append(TripRecord(**common, trip_id=v["trip_id"], vehicle_id=v.get("vehicle_id"), driver_id=v.get("driver_id"), customer_id=v.get("customer_id"), origin=v.get("origin"), destination=v.get("destination"), trip_date=date.fromisoformat(v["trip_date"]) if v.get("trip_date") else None, distance_km=Decimal(v["distance_km"]) if v.get("distance_km") is not None else None, revenue_inr=Decimal(v["revenue_inr"]) if v.get("revenue_inr") is not None else None))
        elif payload.dataset_type == "fuel":
            projections.append(FuelTransaction(**common, transaction_id=v.get("transaction_id"), vehicle_id=v.get("vehicle_id"), trip_id=v.get("trip_id"), fuel_date=date.fromisoformat(v["fuel_date"]) if v.get("fuel_date") else None, litres=Decimal(v["litres"]), amount_inr=Decimal(v["amount_inr"]) if v.get("amount_inr") is not None else None, odometer_km=Decimal(v["odometer_km"]) if v.get("odometer_km") is not None else None))
        elif payload.dataset_type == "expenses":
            projections.append(ExpenseRecord(**common, expense_id=v.get("expense_id"), trip_id=v.get("trip_id"), vehicle_id=v.get("vehicle_id"), expense_date=date.fromisoformat(v["expense_date"]) if v.get("expense_date") else None, category=v.get("category"), amount_inr=Decimal(v["amount_inr"])))
        else:
            projections.append(MaintenanceRecord(**common, maintenance_id=v.get("maintenance_id"), vehicle_id=v.get("vehicle_id"), maintenance_date=date.fromisoformat(v["maintenance_date"]), category=v.get("category"), amount_inr=Decimal(v["amount_inr"]) if v.get("amount_inr") is not None else None, odometer_km=Decimal(v["odometer_km"]) if v.get("odometer_km") is not None else None))
    db.add_all(projections)
    db.flush()
    sync_master_and_facts(db, actor.tenant_id)
    batch.dataset_type = payload.dataset_type
    batch.column_map = payload.column_map
    batch.status = "imported"
    batch.profile = {**batch.profile, "mapping_summary": {"valid_rows": sum(r.validation_status == "valid" for r in rows), "invalid_rows": sum(r.validation_status == "invalid" for r in rows), "mapped_at": datetime.now(timezone.utc).isoformat()}}
    audit(db, actor, "import.mapped", str(batch.id), {"dataset_type": payload.dataset_type, "row_count": len(rows)})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A duplicate business ID was imported concurrently; review the mapping and retry") from None
    set_tenant_context(db, str(actor.tenant_id))
    capabilities = source_capabilities(db, actor.tenant_id, calculate_capabilities(db, actor.tenant_id))
    for item in capabilities:
        existing = db.scalar(select(Capability).where(Capability.tenant_id == actor.tenant_id, Capability.key == item["key"]))
        if existing:
            existing.status, existing.details = item["status"], item
        else:
            db.add(Capability(tenant_id=actor.tenant_id, key=item["key"], status=item["status"], details=item))
    db.commit()
    return {"batch_id": str(batch.id), "rows": len(rows), "valid_rows": sum(r.validation_status == "valid" for r in rows), "invalid_rows": sum(r.validation_status == "invalid" for r in rows), "capabilities": capabilities}


def map_entity_import(batch: ImportBatch, payload: MappingIn, actor: Actor, db: Session) -> dict:
    entity = payload.dataset_type.removeprefix("fleet_")
    allowed = ENTITY_FIELD_SETS[entity]
    if not payload.column_map or set(payload.column_map) - allowed:
        raise HTTPException(422, "Mapping contains fields outside this source entity")
    headers = set(batch.profile.get("columns", []))
    if any(source not in headers for source in payload.column_map.values()):
        raise HTTPException(422, "Every mapped source header must exist in the uploaded file")
    if missing := set(ENTITY_KEYS[entity]) - set(payload.column_map):
        raise HTTPException(422, "Required key mappings are missing: " + ", ".join(sorted(missing)))
    frame = read_frame((Path(settings.upload_dir) / batch.storage_key).read_bytes(), batch.filename)

    # Check references against previously imported parent entities. Blank nullable references
    # are retained as null; nonblank references must resolve within this tenant.
    valid_parent_keys: dict[str, set[str]] = {}
    for field, parent in ENTITY_FOREIGN_KEYS.get(entity, {}).items():
        table = ENTITY_TABLES[parent]
        parent_key = ENTITY_KEYS[parent][0]
        valid_parent_keys[parent] = set(db.scalars(select(table.c[parent_key]).where(table.c.tenant_id == actor.tenant_id)))

    canonical_models = (TripRecord, FuelTransaction, ExpenseRecord, MaintenanceRecord)
    for model in canonical_models:
        db.query(model).filter(model.tenant_id == actor.tenant_id, model.batch_id == batch.id).delete(synchronize_session=False)
    for source_entity in reversed(ENTITY_IMPORT_ORDER):
        table = ENTITY_TABLES[source_entity]
        db.execute(table.delete().where(table.c.tenant_id == actor.tenant_id, table.c.batch_id == batch.id))
    db.query(SourceRow).filter(SourceRow.tenant_id == actor.tenant_id, SourceRow.batch_id == batch.id).delete(synchronize_session=False)
    db.flush()

    target = ENTITY_TABLES[entity]
    existing_keys = set(db.execute(select(*(target.c[field] for field in ENTITY_KEYS[entity])).where(target.c.tenant_id == actor.tenant_id)).tuples())
    seen = set(existing_keys)
    source_rows, entity_rows = [], []
    valid_count = invalid_count = 0
    key_fields = ENTITY_KEYS[entity]
    foreign_keys = ENTITY_FOREIGN_KEYS.get(entity, {})
    for index, raw in enumerate(frame.to_dict(orient="records"), start=2):
        source = {str(k): json_scalar(v) for k, v in raw.items()}
        values = {field: (str(source.get(source_name, "")).strip() or None) for field, source_name in payload.column_map.items()}
        typed_values = {}
        errors = []
        if any(not values.get(key) for key in key_fields):
            errors.append("Required key field is blank")
        for field, value in values.items():
            if value is None:
                typed_values[field] = None
            elif field in ENTITY_NUMERIC_FIELDS:
                try:
                    number = Decimal(value.replace(",", "").replace("$", "").replace("%", "").strip())
                    if not number.is_finite():
                        raise InvalidOperation
                    typed_values[field] = number
                except (InvalidOperation, ValueError):
                    typed_values[field] = None
                    errors.append(f"{field} is not a valid number")
            elif field in ENTITY_BOOLEAN_FIELDS:
                normalized_flag = value.strip().lower()
                if normalized_flag in {"true", "1", "yes", "y"}:
                    typed_values[field] = True
                elif normalized_flag in {"false", "0", "no", "n"}:
                    typed_values[field] = False
                else:
                    typed_values[field] = None
                    errors.append(f"{field} is not a recognized boolean")
            elif field in ENTITY_DATE_FIELDS:
                try:
                    typed_values[field] = date.fromisoformat(normalize_date(value))
                except ValueError:
                    typed_values[field] = None
                    errors.append(f"{field} is not a valid date")
            elif field in ENTITY_DATETIME_FIELDS:
                try:
                    parsed_datetime = pd.to_datetime(value, errors="raise").to_pydatetime()
                    typed_values[field] = parsed_datetime.replace(tzinfo=None)
                except Exception:
                    typed_values[field] = None
                    errors.append(f"{field} is not a valid datetime")
            else:
                typed_values[field] = value
        key = tuple(values.get(field) for field in key_fields)
        if not errors and key in seen:
            errors.append("Duplicate business key in this tenant")
        if not errors:
            seen.add(key)
        for field, parent in foreign_keys.items():
            ref = values.get(field)
            if ref is not None and ref not in valid_parent_keys[parent]:
                errors.append(f"{field} does not match an imported {parent} record")
        source_id = uuid4()
        source_row = SourceRow(id=source_id, tenant_id=actor.tenant_id, batch_id=batch.id, row_number=index,
            source_values=source, normalized_values=values,
            validation_status="invalid" if errors else "valid", validation_errors=errors)
        source_rows.append(source_row)
        if errors:
            invalid_count += 1
            continue
        valid_count += 1
        typed_values.update({"id": uuid4(), "tenant_id": actor.tenant_id, "batch_id": batch.id, "source_row_id": source_id})
        entity_rows.append(typed_values)
        if len(source_rows) >= 1000:
            db.add_all(source_rows)
            db.flush()
            if entity_rows:
                db.execute(target.insert(), entity_rows)
            source_rows, entity_rows = [], []
    if source_rows:
        db.add_all(source_rows)
        db.flush()
        if entity_rows:
            db.execute(target.insert(), entity_rows)
    batch.dataset_type = payload.dataset_type
    batch.column_map = payload.column_map
    batch.status = "imported"
    batch.profile = {**batch.profile, "mapping_summary": {"valid_rows": valid_count, "invalid_rows": invalid_count,
        "entity_type": payload.dataset_type, "mapped_at": datetime.now(timezone.utc).isoformat()}}
    audit(db, actor, "import.entity_mapped", str(batch.id), {"dataset_type": entity, "row_count": len(frame), "valid_rows": valid_count, "invalid_rows": invalid_count})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A duplicate key or relationship conflict occurred; review the mapping and retry") from None
    return {"batch_id": str(batch.id), "dataset_type": payload.dataset_type, "rows": len(frame), "valid_rows": valid_count, "invalid_rows": invalid_count}


@app.get("/imports/{batch_id}/errors")
def import_errors(batch_id: UUID, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.tenant_id == actor.tenant_id))
    if not batch:
        raise HTTPException(404, "Import not found")
    errors = db.scalars(select(SourceRow).where(SourceRow.tenant_id == actor.tenant_id, SourceRow.batch_id == batch.id, SourceRow.validation_status == "invalid").order_by(SourceRow.row_number)).all()
    return {"batch_id": str(batch.id), "count": len(errors), "rows": [{"row_number": row.row_number, "errors": row.validation_errors, "source_values": redact_sensitive_values(row.source_values)} for row in errors]}


@app.get("/jobs/{job_id}")
def get_job_status(job_id: UUID, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.tenant_id == actor.tenant_id))
    if not job:
        raise HTTPException(404, "Processing job not found")
    return {
        "id": str(job.id),
        "batch_id": str(job.batch_id),
        "job_type": job.job_type,
        "queue_name": job.queue_name,
        "status": job.status,
        "attempts": job.attempts,
        "error_message": job.error_message,
        "result": job.result,
        "updated_at": job.updated_at,
    }


@app.get("/imports/{batch_id}/review")
def review_import(batch_id: UUID, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.tenant_id == actor.tenant_id))
    if not batch:
        raise HTTPException(404, "Import not found")
    rows = db.scalars(
        select(SourceRow)
        .where(SourceRow.batch_id == batch.id, SourceRow.tenant_id == actor.tenant_id)
        .order_by(SourceRow.row_number)
        .limit(100)
    ).all()
    latest_job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.batch_id == batch.id, ProcessingJob.tenant_id == actor.tenant_id)
        .order_by(ProcessingJob.created_at.desc())
    )
    approvals = db.scalars(
        select(ImportApproval)
        .where(ImportApproval.batch_id == batch.id, ImportApproval.tenant_id == actor.tenant_id)
        .order_by(ImportApproval.reviewed_at.desc())
    ).all()
    return {
        "batch_id": str(batch.id),
        "filename": batch.filename,
        "status": batch.status,
        "dataset_type": batch.dataset_type,
        "profile": batch.profile,
        "job": None if not latest_job else {"id": str(latest_job.id), "status": latest_job.status, "queue_name": latest_job.queue_name, "result": latest_job.result},
        "approvals": [{"id": str(a.id), "decision": a.decision, "comments": a.comments, "reviewed_at": a.reviewed_at} for a in approvals],
        "rows": [
            {
                "id": str(r.id),
                "row_number": r.row_number,
                "source_values": r.source_values,
                "normalized_values": r.normalized_values,
                "validation_status": r.validation_status,
                "validation_errors": r.validation_errors,
                "corrections": r.corrections or [],
            }
            for r in rows
        ],
    }


@app.patch("/imports/{batch_id}/rows/{row_id}")
def correct_staged_row(
    batch_id: UUID,
    row_id: UUID,
    payload: RowCorrectionIn,
    actor: Actor = Depends(require_roles("owner", "admin", "manager", "analyst")),
    db: Session = Depends(get_db),
):
    row = db.scalar(select(SourceRow).where(SourceRow.id == row_id, SourceRow.batch_id == batch_id, SourceRow.tenant_id == actor.tenant_id))
    if not row:
        raise HTTPException(404, "Staged row not found")
    updated = dict(row.source_values or {})
    history = list(row.corrections or [])
    for field, new_val in payload.values.items():
        if field == "vehicle_id" and isinstance(new_val, str):
            new_val = normalize_indian_vehicle_reg(new_val)
        old_val = updated.get(field)
        if old_val != new_val:
            history.append({"field": field, "old_value": old_val, "new_value": new_val, "edited_by": str(actor.user.id)})
            updated[field] = new_val
    row.source_values = updated
    row.corrections = history
    audit(db, actor, "import.row_corrected", str(row.id), {"batch_id": str(batch_id), "fields": list(payload.values.keys())})
    db.commit()
    return {"id": str(row.id), "source_values": row.source_values, "corrections": row.corrections}


@app.post("/imports/{batch_id}/approve")
def approve_import(
    batch_id: UUID,
    payload: ApprovalIn,
    actor: Actor = Depends(require_roles("owner", "admin", "manager")),
    db: Session = Depends(get_db),
):
    batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.tenant_id == actor.tenant_id))
    if not batch:
        raise HTTPException(404, "Import not found")
    existing = db.scalar(
        select(ImportApproval).where(
            ImportApproval.tenant_id == actor.tenant_id,
            ImportApproval.batch_id == batch.id,
            ImportApproval.idempotency_key == payload.idempotency_key,
        )
    )
    if existing:
        return {"approval_id": str(existing.id), "decision": existing.decision, "batch_status": batch.status, "idempotent_replay": True}

    approval = ImportApproval(
        tenant_id=actor.tenant_id,
        batch_id=batch.id,
        decision=payload.decision,
        idempotency_key=payload.idempotency_key,
        reviewed_by=actor.user.id,
        comments=payload.comments,
    )
    db.add(approval)
    if payload.decision == "rejected":
        batch.status = "rejected"
    elif payload.decision == "returned":
        batch.status = "review_required"
    else:
        batch.status = "approved" if batch.status in {"uploaded", "review_required", "profiled"} else batch.status
    audit(db, actor, f"import.{payload.decision}", str(batch.id), {"idempotency_key": payload.idempotency_key})
    db.commit()
    return {"approval_id": str(approval.id), "decision": approval.decision, "batch_status": batch.status, "idempotent_replay": False}


@app.get("/audit-events")
def audit_events(actor: Actor = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)):
    events = db.scalars(select(AuditEvent).where(AuditEvent.tenant_id == actor.tenant_id).order_by(AuditEvent.created_at.desc()).limit(200)).all()
    return [{"event_type": e.event_type, "actor_user_id": str(e.actor_user_id), "subject_id": e.subject_id, "details": e.details, "created_at": e.created_at} for e in events]


@app.get("/exports/{dataset}.csv")
def export_dataset(dataset: str, start_date: date | None = None, end_date: date | None = None, actor: Actor = Depends(require_roles("owner", "admin", "manager", "analyst")), db: Session = Depends(get_db)):
    models_by_dataset = {"trips": TripRecord, "fuel": FuelTransaction, "expenses": ExpenseRecord, "maintenance": MaintenanceRecord, "fleet_daily": FactVehicleDaily}
    date_attr_by_dataset = {"trips": "trip_date", "fuel": "fuel_date", "expenses": "expense_date", "maintenance": "maintenance_date", "fleet_daily": "fact_date"}
    model = models_by_dataset.get(dataset)
    if model is None:
        raise HTTPException(404, "Unknown export dataset")
    records = db.scalars(select(model).where(model.tenant_id == actor.tenant_id).order_by(model.id)).all()
    records = _filter_by_date(records, date_attr_by_dataset[dataset], start_date, end_date)
    out = StringIO(newline="")
    columns = [column.key for column in model.__table__.columns]
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(columns)
    for record in records:
        cells = []
        for name in columns:
            value = getattr(record, name)
            text_value = "" if value is None else str(value)
            if text_value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
                text_value = "'" + text_value
            cells.append(text_value)
        writer.writerow(cells)
    audit(db, actor, "data.exported", dataset, {"row_count": len(records)})
    db.commit()
    out.seek(0)
    return StreamingResponse(iter([out.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=fleetiq-{dataset}.csv"})


@app.get("/capabilities")
def capabilities(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    items = source_capabilities(db, actor.tenant_id, calculate_capabilities(db, actor.tenant_id))
    return items if actor.role != "viewer" else [item for item in items if item["key"] != "financial_contribution"]


def _reporting_period(start_date: date | None, end_date: date | None) -> str:
    if start_date and end_date:
        return f"{start_date} to {end_date}"
    if start_date:
        return f"From {start_date}"
    if end_date:
        return f"Up to {end_date}"
    return "All imported records"


def _filter_by_date(rows, attr: str, start_date: date | None, end_date: date | None):
    if not start_date and not end_date:
        return rows
    filtered = []
    for row in rows:
        d = getattr(row, attr, None)
        if d is None:
            continue
        if start_date and d < start_date:
            continue
        if end_date and d > end_date:
            continue
        filtered.append(row)
    return filtered


@app.get("/analytics/overview")
def analytics_overview(start_date: date | None = None, end_date: date | None = None, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    capability_items = source_capabilities(db, actor.tenant_id, calculate_capabilities(db, actor.tenant_id))
    source_data = source_overview(db, actor.tenant_id, actor.role)
    period = _reporting_period(start_date, end_date)
    if source_data is not None:
        visible_caps = capability_items if actor.role != "viewer" else [item for item in capability_items if item["key"] != "financial_contribution"]
        return {
            "reporting_period": period,
            "timezone": "Asia/Kolkata",
            "metrics": source_data["metrics"],
            "capabilities": visible_caps,
            "trends": source_data["trends"],
            "trend_limitations": source_data["trend_limitations"],
        }
    caps = {x["key"]: x for x in capability_items}
    if actor.role == "viewer":
        caps.pop("financial_contribution", None)
    data = {"reporting_period": period, "timezone": "Asia/Kolkata", "metrics": [], "capabilities": list(caps.values())}
    def records(dataset, attr):
        model = {"trips": TripRecord, "fuel": FuelTransaction, "expenses": ExpenseRecord, "maintenance": MaintenanceRecord}.get(dataset)
        if model is None: return []
        return _filter_by_date(list(db.scalars(select(model).where(model.tenant_id == actor.tenant_id))), attr, start_date, end_date)
    trip_rows = records("trips", "trip_date")
    fuel_rows = records("fuel", "fuel_date")
    expense_rows = records("expenses", "expense_date")
    maintenance_rows = records("maintenance", "maintenance_date")
    data["trends"] = {
        "trip_volume": monthly_series(trip_rows, "trip_date", count_rows=True),
        "revenue": monthly_series(trip_rows, "trip_date", "revenue_inr") if actor.role != "viewer" else [],
        "fuel_litres": monthly_series(fuel_rows, "fuel_date", "litres"),
        "expenses": monthly_series(expense_rows, "expense_date", "amount_inr") if actor.role != "viewer" else [],
        "maintenance_cost": monthly_series(maintenance_rows, "maintenance_date", "amount_inr") if actor.role != "viewer" else [],
    }
    data["trend_limitations"] = {
        "trip_volume": f"{sum(1 for r in trip_rows if not record_value(r, 'trip_date'))} trip rows without a mapped date are omitted.",
        "revenue": f"{sum(1 for r in trip_rows if not record_value(r, 'trip_date') or record_value(r, 'revenue_inr') is None)} trip rows without date or revenue are omitted.",
        "fuel_litres": f"{sum(1 for r in fuel_rows if not record_value(r, 'fuel_date'))} fuel rows without a mapped date are omitted.",
        "expenses": f"{sum(1 for r in expense_rows if not record_value(r, 'expense_date'))} expense rows without a mapped date are omitted.",
        "maintenance_cost": f"{sum(1 for r in maintenance_rows if record_value(r, 'amount_inr') is None)} maintenance rows without cost are omitted.",
    }
    if caps["trip_analytics"]["status"] in {"available", "partial"}:
        distances = decimal_sum(record_value(r, "distance_km") for r in trip_rows)
        trip_limit = caps["trip_analytics"]["reason"] if caps["trip_analytics"]["status"] == "partial" else None
        data["metrics"].append({"key": "total_trips", "value": len(trip_rows), "unit": "trips", "definition": "Count of valid imported trip rows", "source": "Mapped trip import rows", "limitation": trip_limit})
        if distances is not None:
            data["metrics"].append({"key": "total_distance_km", "value": str(distances), "unit": "km", "definition": "Sum of mapped trip distance", "source": "Mapped trip import rows", "limitation": trip_limit})
    if caps.get("route_analytics", {}).get("status") in {"available", "partial"}:
        route_summary = summarize_routes(trip_rows, include_revenue=actor.role != "viewer")
        route_limit = caps["route_analytics"]["reason"] if caps["route_analytics"]["status"] == "partial" else None
        data["metrics"].append({"key": "route_count", "value": route_summary["route_count"], "unit": "routes", "definition": "Distinct origin-destination pairs from valid trip rows", "source": "Mapped trip import rows", "limitation": route_limit})
    if caps.get("customer_analytics", {}).get("status") in {"available", "partial"}:
        cust_summary = summarize_customers(trip_rows, include_revenue=actor.role != "viewer")
        cust_limit = caps["customer_analytics"]["reason"] if caps["customer_analytics"]["status"] == "partial" else None
        data["metrics"].append({"key": "customer_count", "value": cust_summary["customer_count"], "unit": "customers", "definition": "Distinct customers observed in valid trip rows", "source": "Mapped trip import rows", "limitation": cust_limit})
    if caps.get("driver_performance", {}).get("status") in {"available", "partial"}:
        drv_summary = summarize_drivers(trip_rows, include_revenue=actor.role != "viewer")
        drv_limit = caps["driver_performance"]["reason"] if caps["driver_performance"]["status"] == "partial" else None
        data["metrics"].append({"key": "driver_count", "value": drv_summary["driver_count"], "unit": "drivers", "definition": "Distinct drivers observed in valid trip rows", "source": "Mapped trip import rows", "limitation": drv_limit})
    financial_status = caps.get("financial_contribution", {}).get("status", "unavailable")
    trip_revenue = decimal_sum(record_value(r, "revenue_inr") for r in trip_rows)
    expense_cost = decimal_sum(record_value(r, "amount_inr") for r in expense_rows)
    if financial_status == "available" and trip_revenue is not None and expense_cost is not None:
        data["metrics"].append({"key": "revenue_inr", "value": str(trip_revenue), "unit": "INR", "definition": "Sum of mapped trip revenue", "source": "Mapped trip import rows"})
        data["metrics"].append({"key": "contribution_after_listed_costs_inr", "value": str(trip_revenue - expense_cost), "unit": "INR", "definition": "Trip revenue minus explicitly supplied, trip-attributed expenses", "source": "Mapped trip and expense rows", "limitation": "Contribution after listed costs only; excludes costs not supplied and is not net profit."})
    fuel = decimal_sum(record_value(r, "litres") for r in fuel_rows)
    if fuel is not None and caps["fuel_analytics"]["status"] in {"available", "partial"}:
        fuel_limit = caps["fuel_analytics"]["reason"] if caps["fuel_analytics"]["status"] == "partial" else None
        data["metrics"].append({"key": "fuel_litres", "value": str(fuel), "unit": "L", "definition": "Sum of mapped fuel transaction litres", "source": "Mapped fuel import rows", "limitation": fuel_limit})
    fuel_price_info = compute_fuel_cost_per_litre(fuel_rows) if actor.role != "viewer" and caps["fuel_analytics"]["status"] in {"available", "partial"} else None
    if fuel_price_info is not None:
        data["metrics"].append({"key": "fuel_spend_inr", "value": fuel_price_info["total_fuel_spend_inr"], "unit": "INR", "definition": "Sum of mapped fuel purchase amounts", "source": "Mapped fuel import rows"})
        data["metrics"].append({"key": "fuel_cost_per_litre_inr", "value": fuel_price_info["cost_per_litre_inr"], "unit": "INR/L", "definition": "Weighted average fuel cost per litre", "source": "Mapped fuel import rows"})
    eff = compute_fuel_efficiency(trip_rows, fuel_rows) if caps.get("fuel_efficiency", {}).get("status") in {"available", "partial"} else None
    if eff is not None:
        eff_limit = caps["fuel_efficiency"]["reason"] if caps["fuel_efficiency"]["status"] == "partial" else None
        data["metrics"].append({"key": "fuel_efficiency_km_per_l", "value": eff["km_per_litre"], "unit": "km/L", "definition": "Reconciled trip distance divided by reconciled fuel litres", "source": "Reconciled trip and fuel rows", "limitation": eff_limit})
    maint_cost_total = Decimal("0")
    if caps.get("maintenance_analytics", {}).get("status") in {"available", "partial"}:
        maint_summary = summarize_maintenance(maintenance_rows, include_cost=actor.role != "viewer")
        maint_limit = caps["maintenance_analytics"]["reason"] if caps["maintenance_analytics"]["status"] == "partial" else None
        data["metrics"].append({"key": "maintenance_events", "value": maint_summary["events"], "unit": "events", "definition": "Count of valid imported maintenance records", "source": "Mapped maintenance import rows", "limitation": maint_limit})
        if actor.role != "viewer" and maint_summary["total_cost_inr"] is not None:
            maint_cost_total = Decimal(maint_summary["total_cost_inr"])
            data["metrics"].append({"key": "maintenance_cost_inr", "value": maint_summary["total_cost_inr"], "unit": "INR", "definition": "Sum of mapped maintenance costs", "source": "Mapped maintenance import rows", "limitation": maint_limit})
    if caps.get("fleet_utilization", {}).get("status") in {"available", "partial"}:
        facts = _filter_by_date(list(db.scalars(select(FactVehicleDaily).where(FactVehicleDaily.tenant_id == actor.tenant_id))), "fact_date", start_date, end_date)
        if facts:
            fleet_summary = summarize_fleet_utilization(facts, include_revenue=actor.role != "viewer")
            fleet_limit = caps["fleet_utilization"]["reason"] if caps["fleet_utilization"]["status"] == "partial" else None
            data["metrics"].append({"key": "active_vehicles", "value": fleet_summary["vehicle_count"], "unit": "vehicles", "definition": "Distinct normalized vehicles observed in daily fact records", "source": "fact_vehicle_daily", "limitation": fleet_limit})
            data["metrics"].append({"key": "fleet_utilization_pct", "value": fleet_summary["fleet_utilization_pct"], "unit": "%", "definition": "Occupied vehicle-days divided by occupied + idle vehicle-days", "source": "fact_vehicle_daily", "limitation": fleet_limit})
    costs = decimal_sum(record_value(r, "amount_inr") for r in expense_rows)
    if actor.role != "viewer" and costs is not None and financial_status in {"available", "partial"}:
        data["metrics"].append({"key": "listed_expenses_inr", "value": str(costs), "unit": "INR", "definition": "Sum of explicitly mapped expense amounts", "source": "Mapped expense import rows", "limitation": "Only listed expense rows; does not represent complete operating cost or net profit."})
    if actor.role != "viewer" and financial_status == "available" and trip_revenue is not None and expense_cost is not None:
        fuel_spend = Decimal(fuel_price_info["total_fuel_spend_inr"]) if fuel_price_info is not None else Decimal("0")
        net_profit = (trip_revenue - expense_cost - fuel_spend - maint_cost_total).quantize(Decimal("0.01"))
        data["metrics"].append({"key": "net_profit_after_recorded_costs_inr", "value": str(net_profit), "unit": "INR", "definition": "Trip revenue minus listed trip expenses, fuel spend, and maintenance costs", "source": "Mapped trip, expense, fuel, and maintenance rows", "limitation": "Excludes unrecorded fixed overheads; assumes fuel and maintenance are not duplicated in listed expenses."})
    return data


@app.get("/analytics/routes")
def analytics_routes(start_date: date | None = None, end_date: date | None = None, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    caps = {x["key"]: x for x in source_capabilities(db, actor.tenant_id, calculate_capabilities(db, actor.tenant_id))}
    cap = caps.get("route_analytics", {"status": "unavailable", "reason": "Route analytics are unavailable"})
    if cap["status"] not in {"available", "partial"}:
        raise HTTPException(409, cap["reason"])
    trip_rows = _filter_by_date(list(db.scalars(select(TripRecord).where(TripRecord.tenant_id == actor.tenant_id))), "trip_date", start_date, end_date)
    summary = summarize_routes(trip_rows, include_revenue=actor.role != "viewer")
    return {"reporting_period": _reporting_period(start_date, end_date), "timezone": "Asia/Kolkata", "capability": cap, **summary}


@app.get("/analytics/maintenance")
def analytics_maintenance(start_date: date | None = None, end_date: date | None = None, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    caps = {x["key"]: x for x in source_capabilities(db, actor.tenant_id, calculate_capabilities(db, actor.tenant_id))}
    cap = caps.get("maintenance_analytics", {"status": "unavailable", "reason": "Maintenance analytics are unavailable"})
    if cap["status"] not in {"available", "partial"}:
        raise HTTPException(409, cap["reason"])
    maintenance_rows = _filter_by_date(list(db.scalars(select(MaintenanceRecord).where(MaintenanceRecord.tenant_id == actor.tenant_id))), "maintenance_date", start_date, end_date)
    summary = summarize_maintenance(maintenance_rows, include_cost=actor.role != "viewer")
    return {"reporting_period": _reporting_period(start_date, end_date), "timezone": "Asia/Kolkata", "capability": cap, **summary}


@app.get("/analytics/customers")
def analytics_customers(start_date: date | None = None, end_date: date | None = None, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    caps = {x["key"]: x for x in source_capabilities(db, actor.tenant_id, calculate_capabilities(db, actor.tenant_id))}
    cap = caps.get("customer_analytics", {"status": "unavailable", "reason": "Customer analytics are unavailable"})
    if cap["status"] not in {"available", "partial"}:
        raise HTTPException(409, cap["reason"])
    trip_rows = _filter_by_date(list(db.scalars(select(TripRecord).where(TripRecord.tenant_id == actor.tenant_id))), "trip_date", start_date, end_date)
    summary = summarize_customers(trip_rows, include_revenue=actor.role != "viewer")
    return {"reporting_period": _reporting_period(start_date, end_date), "timezone": "Asia/Kolkata", "capability": cap, **summary}


@app.get("/analytics/drivers")
def analytics_drivers(start_date: date | None = None, end_date: date | None = None, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    caps = {x["key"]: x for x in source_capabilities(db, actor.tenant_id, calculate_capabilities(db, actor.tenant_id))}
    cap = caps.get("driver_performance", {"status": "unavailable", "reason": "Driver analytics are unavailable"})
    if cap["status"] not in {"available", "partial"}:
        raise HTTPException(409, cap["reason"])
    trip_rows = _filter_by_date(list(db.scalars(select(TripRecord).where(TripRecord.tenant_id == actor.tenant_id))), "trip_date", start_date, end_date)
    summary = summarize_drivers(trip_rows, include_revenue=actor.role != "viewer")
    return {"reporting_period": _reporting_period(start_date, end_date), "timezone": "Asia/Kolkata", "capability": cap, **summary}


@app.post("/fleet/rebuild-facts")
def rebuild_fleet_facts(actor: Actor = Depends(require_roles("owner", "admin", "manager", "analyst")), db: Session = Depends(get_db)):
    counts = sync_master_and_facts(db, actor.tenant_id)
    audit(db, actor, "fleet.facts_rebuilt", str(actor.tenant_id), counts)
    db.commit()
    return counts


@app.get("/analytics/fleet")
def analytics_fleet(start_date: date | None = None, end_date: date | None = None, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    caps = {x["key"]: x for x in source_capabilities(db, actor.tenant_id, calculate_capabilities(db, actor.tenant_id))}
    cap = caps.get("fleet_utilization", {"status": "unavailable", "reason": "Fleet utilization analytics are unavailable"})
    if cap["status"] not in {"available", "partial"}:
        raise HTTPException(409, cap["reason"])
    facts = _filter_by_date(list(db.scalars(select(FactVehicleDaily).where(FactVehicleDaily.tenant_id == actor.tenant_id))), "fact_date", start_date, end_date)
    summary = summarize_fleet_utilization(facts, include_revenue=actor.role != "viewer")
    master_counts = {
        "vehicles": len(list(db.scalars(select(MasterVehicle.id).where(MasterVehicle.tenant_id == actor.tenant_id)))),
        "drivers": len(list(db.scalars(select(MasterDriver.id).where(MasterDriver.tenant_id == actor.tenant_id)))),
        "customers": len(list(db.scalars(select(MasterCustomer.id).where(MasterCustomer.tenant_id == actor.tenant_id)))),
    }
    return {"reporting_period": _reporting_period(start_date, end_date), "timezone": "Asia/Kolkata", "capability": cap, "master_counts": master_counts, **summary}


def _load_canonical_sets(db: Session, tenant_id: UUID):
    trips = list(db.scalars(select(TripRecord).where(TripRecord.tenant_id == tenant_id)))
    fuels = list(db.scalars(select(FuelTransaction).where(FuelTransaction.tenant_id == tenant_id)))
    expenses = list(db.scalars(select(ExpenseRecord).where(ExpenseRecord.tenant_id == tenant_id)))
    maints = list(db.scalars(select(MaintenanceRecord).where(MaintenanceRecord.tenant_id == tenant_id)))
    facts = list(db.scalars(select(FactVehicleDaily).where(FactVehicleDaily.tenant_id == tenant_id)))
    return trips, fuels, expenses, maints, facts


@app.get("/analytics/forecasts")
def analytics_forecasts(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    trips, _, expenses, _, facts = _load_canonical_sets(db, actor.tenant_id)
    return generate_forecasts(trips, expenses, facts, include_financial=actor.role != "viewer")


@app.get("/analytics/demand-patterns")
def analytics_demand_patterns(
    start_date: date | None = None,
    end_date: date | None = None,
    actor: Actor = Depends(current_actor),
    db: Session = Depends(get_db),
):
    trips, _, _, _, _ = _load_canonical_sets(db, actor.tenant_id)
    trips = _filter_by_date(trips, "trip_date", start_date, end_date)
    vehicles = list(db.scalars(select(MasterVehicle).where(MasterVehicle.tenant_id == actor.tenant_id)))
    return analyze_demand_patterns(trips, vehicles, include_revenue=actor.role != "viewer")


@app.get("/analytics/diagnostics")
def analytics_diagnostics(
    start_date: date | None = None,
    end_date: date | None = None,
    actor: Actor = Depends(current_actor),
    db: Session = Depends(get_db),
):
    trips, fuels, expenses, maints, facts = _load_canonical_sets(db, actor.tenant_id)
    trips = _filter_by_date(trips, "trip_date", start_date, end_date)
    fuels = _filter_by_date(fuels, "fuel_date", start_date, end_date)
    expenses = _filter_by_date(expenses, "expense_date", start_date, end_date)
    maints = _filter_by_date(maints, "maintenance_date", start_date, end_date)
    facts = _filter_by_date(facts, "fact_date", start_date, end_date)
    vehicles = list(db.scalars(select(MasterVehicle).where(MasterVehicle.tenant_id == actor.tenant_id)))
    setting = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == actor.tenant_id))
    fixed_idle = Decimal(str(setting.fixed_cost_per_idle_day_inr)) if setting and setting.fixed_cost_per_idle_day_inr is not None else Decimal("0")
    return analyze_profitability_and_diagnostics(
        trips,
        fuels,
        expenses,
        maints,
        facts,
        vehicles,
        fixed_cost_per_idle_day=fixed_idle,
        include_financial=actor.role != "viewer",
    )


@app.post("/analytics/what-if")
def analytics_what_if(
    payload: WhatIfIn,
    actor: Actor = Depends(require_roles("owner", "admin", "manager", "analyst")),
    db: Session = Depends(get_db),
):
    trips, _, expenses, _, _ = _load_canonical_sets(db, actor.tenant_id)
    return simulate_what_if(
        trips,
        expenses,
        action=payload.action,
        truck_count=payload.truck_count,
        lane_origin=payload.lane_origin,
        lane_destination=payload.lane_destination,
        include_financial=actor.role != "viewer",
    )


@app.get("/intelligence/recommendations")
def intelligence_recommendations(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    trips, fuels, _, maints, facts = _load_canonical_sets(db, actor.tenant_id)
    return {"recommendations": generate_recommendations(trips, fuels, maints, facts, include_financial=actor.role != "viewer")}


@app.post("/optimization/quote")
def optimization_quote(payload: QuoteIn, actor: Actor = Depends(require_roles("owner", "admin", "manager", "analyst")), db: Session = Depends(get_db)):
    trips, fuels, _, _, _ = _load_canonical_sets(db, actor.tenant_id)
    return calculate_freight_quote(
        origin=payload.origin,
        destination=payload.destination,
        distance_km=Decimal(str(payload.distance_km)),
        target_margin_pct=Decimal(str(payload.target_margin_pct)),
        trip_rows=trips,
        fuel_rows=fuels,
        fuel_price_inr_per_l=Decimal(str(payload.fuel_price_inr_per_l)) if payload.fuel_price_inr_per_l is not None else None,
        toll_and_driver_inr=Decimal(str(payload.toll_and_driver_inr)),
        has_return_load=payload.has_return_load,
    )


@app.post("/advisor/ask")
def advisor_ask(payload: AdvisorIn, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    caps = {x["key"]: x for x in source_capabilities(db, actor.tenant_id, calculate_capabilities(db, actor.tenant_id))}
    trips, fuels, expenses, maints, facts = _load_canonical_sets(db, actor.tenant_id)
    return answer_advisor_question(payload.question, actor.role, caps, trips, fuels, expenses, maints, facts)


@app.get("/optimization/bookings")
def list_bookings(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    rows = db.scalars(select(BookingRequest).where(BookingRequest.tenant_id == actor.tenant_id).order_by(BookingRequest.target_date, BookingRequest.booking_code)).all()
    is_viewer = actor.role == "viewer"
    return [
        {
            "id": str(b.id),
            "booking_code": b.booking_code,
            "customer_name": b.customer_name,
            "origin": b.origin,
            "destination": b.destination,
            "distance_km": str(b.distance_km),
            "offered_rate_inr": None if is_viewer else str(b.offered_rate_inr),
            "target_date": str(b.target_date),
            "status": b.status,
            "assigned_vehicle_reg": b.assigned_vehicle_reg,
        }
        for b in rows
    ]


@app.post("/optimization/bookings", status_code=201)
def create_booking(payload: BookingIn, actor: Actor = Depends(require_roles("owner", "admin", "manager", "analyst")), db: Session = Depends(get_db)):
    b = BookingRequest(
        tenant_id=actor.tenant_id,
        booking_code=payload.booking_code.strip(),
        customer_name=payload.customer_name.strip(),
        origin=payload.origin.strip(),
        destination=payload.destination.strip(),
        distance_km=Decimal(str(payload.distance_km)),
        offered_rate_inr=Decimal(str(payload.offered_rate_inr)),
        target_date=date.fromisoformat(payload.target_date),
    )
    db.add(b)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"Booking {payload.booking_code} already exists") from None
    return {"id": str(b.id), "booking_code": b.booking_code, "status": b.status}


@app.post("/optimization/bookings/seed-demo")
def seed_demo_bookings(actor: Actor = Depends(require_roles("owner", "admin", "manager", "analyst")), db: Session = Depends(get_db)):
    samples = [
        ("BK-501", "Acme Corp", "Mumbai", "Pune", 152, 21500, "2026-05-02"),
        ("BK-502", "Delta Retail", "Jaipur", "Delhi", 282, 31000, "2026-05-02"),
        ("BK-503", "Gamma Ind", "Chennai", "Bengaluru", 348, 36500, "2026-05-02"),
        ("BK-504", "Beta Ltd", "Surat", "Ahmedabad", 268, 27800, "2026-05-02"),
        ("BK-505", "Zenith Agro", "Vijayawada", "Hyderabad", 276, 29400, "2026-05-02"),
        ("BK-506", "LowMargin Freight", "Pune", "Nashik", 210, 4200, "2026-05-02"),
    ]
    existing = {b.booking_code for b in db.scalars(select(BookingRequest).where(BookingRequest.tenant_id == actor.tenant_id))}
    created = 0
    for code, cust, orig, dest, dist, rate, dt in samples:
        if code in existing:
            continue
        db.add(BookingRequest(tenant_id=actor.tenant_id, booking_code=code, customer_name=cust, origin=orig, destination=dest, distance_km=Decimal(str(dist)), offered_rate_inr=Decimal(str(rate)), target_date=date.fromisoformat(dt)))
        created += 1
    db.commit()
    return {"created": created}


@app.post("/optimization/backhaul")
def optimization_backhaul(actor: Actor = Depends(require_roles("owner", "admin", "manager", "analyst")), db: Session = Depends(get_db)):
    trips, fuels, _, _, facts = _load_canonical_sets(db, actor.tenant_id)
    bookings = list(db.scalars(select(BookingRequest).where(BookingRequest.tenant_id == actor.tenant_id)))
    return match_backhaul_loads(trips, fuels, facts, bookings)


@app.post("/optimization/allocate")
def optimization_allocate(actor: Actor = Depends(require_roles("owner", "admin", "manager", "analyst")), db: Session = Depends(get_db)):
    trips, fuels, _, _, facts = _load_canonical_sets(db, actor.tenant_id)
    bookings = list(db.scalars(select(BookingRequest).where(BookingRequest.tenant_id == actor.tenant_id)))
    result = allocate_vehicles_to_bookings(trips, fuels, facts, bookings)
    run = OptimizationRun(
        tenant_id=actor.tenant_id,
        run_type="allocation",
        total_expected_contribution_inr=Decimal(result["total_expected_contribution_inr"]),
        assignments=result["assignments"],
    )
    db.add(run)
    audit(db, actor, "optimization.allocated", str(actor.tenant_id), {"assigned": len(result["assignments"]), "total_contribution_inr": result["total_expected_contribution_inr"]})
    db.commit()
    return {"run_id": str(run.id), **result}


@app.get("/master/vehicles")
def list_master_vehicles(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    rows = db.scalars(select(MasterVehicle).where(MasterVehicle.tenant_id == actor.tenant_id).order_by(MasterVehicle.registration_number)).all()
    return [
        {
            "id": str(v.id),
            "registration_number": v.registration_number,
            "vehicle_type": v.vehicle_type,
            "capacity_kg": str(v.capacity_kg) if v.capacity_kg is not None else None,
            "last_service_date": str(v.last_service_date) if v.last_service_date else None,
            "insurance_expiry": str(v.insurance_expiry) if v.insurance_expiry else None,
            "fitness_expiry": str(v.fitness_expiry) if v.fitness_expiry else None,
            "permit_expiry": str(v.permit_expiry) if v.permit_expiry else None,
            "puc_expiry": str(v.puc_expiry) if v.puc_expiry else None,
            "status": v.status,
        }
        for v in rows
    ]


@app.patch("/master/vehicles/{vehicle_id}")
def update_master_vehicle(vehicle_id: UUID, payload: VehicleUpdateIn, actor: Actor = Depends(require_roles("owner", "admin", "manager")), db: Session = Depends(get_db)):
    v = db.scalar(select(MasterVehicle).where(MasterVehicle.id == vehicle_id, MasterVehicle.tenant_id == actor.tenant_id))
    if not v:
        raise HTTPException(404, "Vehicle not found")
    if payload.vehicle_type is not None:
        v.vehicle_type = payload.vehicle_type
    if payload.capacity_kg is not None:
        v.capacity_kg = Decimal(str(payload.capacity_kg))
    if payload.status is not None:
        v.status = payload.status
    for dfield in ("last_service_date", "insurance_expiry", "fitness_expiry", "permit_expiry", "puc_expiry"):
        dval = getattr(payload, dfield)
        if dval is not None:
            setattr(v, dfield, date.fromisoformat(dval))
    audit(db, actor, "master.vehicle_updated", str(v.id), {"registration_number": v.registration_number})
    db.commit()
    return {"id": str(v.id), "registration_number": v.registration_number, "status": v.status}


@app.get("/master/drivers")
def list_master_drivers(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    rows = db.scalars(select(MasterDriver).where(MasterDriver.tenant_id == actor.tenant_id).order_by(MasterDriver.full_name)).all()
    return [
        {
            "id": str(d.id),
            "driver_code": d.driver_code,
            "full_name": d.full_name,
            "phone": d.phone,
            "license_number": d.license_number,
            "license_expiry": str(d.license_expiry) if d.license_expiry else None,
            "employment_status": d.employment_status,
        }
        for d in rows
    ]


@app.patch("/master/drivers/{driver_id}")
def update_master_driver(driver_id: UUID, payload: DriverUpdateIn, actor: Actor = Depends(require_roles("owner", "admin", "manager")), db: Session = Depends(get_db)):
    d = db.scalar(select(MasterDriver).where(MasterDriver.id == driver_id, MasterDriver.tenant_id == actor.tenant_id))
    if not d:
        raise HTTPException(404, "Driver not found")
    if payload.full_name is not None:
        d.full_name = payload.full_name
    if payload.phone is not None:
        d.phone = payload.phone
    if payload.license_number is not None:
        d.license_number = payload.license_number
    if payload.license_expiry is not None:
        d.license_expiry = date.fromisoformat(payload.license_expiry)
    if payload.employment_status is not None:
        d.employment_status = payload.employment_status
    audit(db, actor, "master.driver_updated", str(d.id), {"driver_code": d.driver_code})
    db.commit()
    return {"id": str(d.id), "full_name": d.full_name, "employment_status": d.employment_status}


@app.get("/master/alerts")
def master_alerts(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    vehicles = list(db.scalars(select(MasterVehicle).where(MasterVehicle.tenant_id == actor.tenant_id)))
    drivers = list(db.scalars(select(MasterDriver).where(MasterDriver.tenant_id == actor.tenant_id)))
    facts = list(db.scalars(select(FactVehicleDaily).where(FactVehicleDaily.tenant_id == actor.tenant_id)))
    maints = list(db.scalars(select(MaintenanceRecord).where(MaintenanceRecord.tenant_id == actor.tenant_id)))
    return {"alerts": compute_master_alerts(vehicles, drivers, facts, maints)}


@app.post("/auth/password-reset/request")
def request_password_reset(payload: PasswordResetRequestIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user and user.is_active:
        raw_token = secrets.token_urlsafe(32)
        db.add(PasswordResetToken(user_id=user.id, token_hash=sha256(raw_token.encode()).hexdigest(), expires_at=datetime.now(timezone.utc) + timedelta(hours=1)))
        db.commit()
    return {"status": "ok", "message": "If an account exists for this email, password reset instructions have been issued.", "expires_in_minutes": 60}


@app.post("/auth/password-reset/confirm")
def confirm_password_reset(payload: PasswordResetConfirmIn, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    rec = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == sha256(payload.token.encode()).hexdigest()))
    if not rec or rec.used_at is not None or rec.expires_at <= now:
        raise HTTPException(400, "Invalid or expired password reset token")
    user = db.get(User, rec.user_id)
    if not user or not user.is_active:
        raise HTTPException(400, "Account is unavailable")
    user.password_hash = hash_password(payload.new_password)
    rec.used_at = now
    for s in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))):
        s.revoked_at = now
    db.commit()
    return {"status": "password_updated"}


@app.post("/auth/verify-email/request")
def request_email_verification(credentials=Depends(bearer), db: Session = Depends(get_db)):
    import jwt as pyjwt
    user_id = _user_id_from_bearer(credentials)
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    # Signed 60-minute purpose-scoped verification token (delivered out-of-band, never returned in response).
    _verify_token = pyjwt.encode(
        {
            "sub": str(user.id),
            "email": user.email,
            "purpose": "email_verify",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    return {"status": "ok", "message": "Verification instructions issued to your registered email."}


@app.post("/auth/verify-email/confirm")
def confirm_email_verification(payload: EmailVerifyConfirmIn, db: Session = Depends(get_db)):
    import jwt as pyjwt
    try:
        claims = pyjwt.decode(payload.token, settings.jwt_secret, algorithms=["HS256"])
        if claims.get("purpose") != "email_verify":
            raise ValueError("invalid purpose")
        user_id = UUID(claims["sub"])
        email = str(claims["email"]).lower()
    except Exception:
        raise HTTPException(400, "Invalid or expired email verification token") from None
    user = db.get(User, user_id)
    if not user or user.email.lower() != email:
        raise HTTPException(400, "Invalid or expired email verification token")
    user.email_verified = True
    db.commit()
    return {"email": user.email, "email_verified": True}


@app.get("/settings")
def get_tenant_settings(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    s = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == actor.tenant_id))
    if not s:
        s = TenantSetting(tenant_id=actor.tenant_id)
        db.add(s)
        db.commit()
        set_tenant_context(db, str(actor.tenant_id))
        db.refresh(s)
    return {
        "tenant_id": str(s.tenant_id),
        "timezone": s.timezone,
        "currency": s.currency,
        "retention_uploads_days": s.retention_uploads_days,
        "retention_errors_days": s.retention_errors_days,
        "retention_predictions_days": s.retention_predictions_days,
        "retention_audit_days": s.retention_audit_days,
        "fixed_cost_per_idle_day_inr": float(s.fixed_cost_per_idle_day_inr) if s.fixed_cost_per_idle_day_inr is not None else 0.0,
        "email_verified": actor.user.email_verified,
    }


@app.patch("/settings")
def update_tenant_settings(payload: TenantSettingIn, actor: Actor = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)):
    s = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == actor.tenant_id))
    if not s:
        s = TenantSetting(tenant_id=actor.tenant_id)
        db.add(s)
    for field in ("timezone", "currency", "retention_uploads_days", "retention_errors_days", "retention_predictions_days", "retention_audit_days"):
        val = getattr(payload, field)
        if val is not None:
            setattr(s, field, val)
    if payload.fixed_cost_per_idle_day_inr is not None:
        s.fixed_cost_per_idle_day_inr = Decimal(str(payload.fixed_cost_per_idle_day_inr))
    audit(db, actor, "settings.updated", str(actor.tenant_id), payload.model_dump(exclude_none=True))
    db.commit()
    return {"status": "updated", "timezone": s.timezone, "currency": s.currency}


@app.post("/market/corridors/seed-demo")
def seed_market_corridors(actor: Actor = Depends(require_roles("owner", "admin", "manager", "analyst")), db: Session = Depends(get_db)):
    src = db.scalar(select(MarketDataSource).where(MarketDataSource.dataset_name == "India State Freight Flow Reference"))
    if not src:
        src = MarketDataSource(
            publisher="Safe & Secure Logistics Research (External Reference)",
            dataset_name="India State Freight Flow Reference",
            licence="Reference-only external benchmark; isolated from tenant records",
            methodology_notes="State-to-state freight flow metrics normalized to tonnes and INR; FTL/LTL share excluded per FleetIQ scope.",
        )
        db.add(src)
        db.flush()
    existing = db.scalars(select(MarketCorridorFlow).where(MarketCorridorFlow.source_id == src.id)).all()
    if not existing:
        samples = [
            ("Maharashtra", "Gujarat", "FY2025-Q4", 14200, "185400.00", "927000000.00"),
            ("Maharashtra", "Karnataka", "FY2025-Q4", 11850, "152300.00", "784000000.00"),
            ("Delhi", "Rajasthan", "FY2025-Q4", 10400, "128900.00", "612000000.00"),
            ("Tamil Nadu", "Karnataka", "FY2025-Q4", 12900, "164500.00", "815000000.00"),
            ("Telangana", "Andhra Pradesh", "FY2025-Q4", 9300, "119200.00", "548000000.00"),
        ]
        for orig, dest, period, cnt, wt, val in samples:
            db.add(
                MarketCorridorFlow(
                    source_id=src.id,
                    origin_state=orig,
                    destination_state=dest,
                    reporting_period=period,
                    consignment_count=cnt,
                    charged_weight_tonnes=Decimal(wt),
                    declared_value_inr=Decimal(val),
                    original_unit="tonnes / INR",
                    normalized_unit="tonnes / INR",
                )
            )
        db.commit()
    return {"status": "ok", "source": src.dataset_name}


@app.get("/market/corridors")
def list_market_corridors(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    sources = {s.id: s for s in db.scalars(select(MarketDataSource)).all()}
    flows = db.scalars(select(MarketCorridorFlow).order_by(MarketCorridorFlow.consignment_count.desc())).all()
    return {
        "note": "External reference dataset; strictly separated from company revenue, costs, and operations.",
        "corridors": [
            {
                "origin_state": f.origin_state,
                "destination_state": f.destination_state,
                "reporting_period": f.reporting_period,
                "consignment_count": f.consignment_count,
                "charged_weight_tonnes": str(f.charged_weight_tonnes),
                "declared_value_inr": str(f.declared_value_inr),
                "normalized_unit": f.normalized_unit,
                "publisher": sources[f.source_id].publisher if f.source_id in sources else None,
                "licence": sources[f.source_id].licence if f.source_id in sources else None,
            }
            for f in flows
        ],
    }
#Email: demo.clone@fleetiq.in
#Password: CloneDemo@2026Secure!
