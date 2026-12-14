# FleetIQ

FleetIQ is an India-first, multi-tenant transport analytics starter. The first release focuses on tenant isolation, imports with source lineage, capability detection and a small set of data-backed metrics. It does not implement FTL/LTL features or claim unsupported analytics.

The canonical projections cover trips, fuel transactions, expenses and maintenance records. The supplied transport schema is also supported through 14 tenant-scoped `fleet_*` source tables with typed columns, business keys, same-tenant foreign keys, and source-row/batch lineage. The full archive mapping is in [docs/SOURCE_DATA_MAPPING.md](docs/SOURCE_DATA_MAPPING.md). Source-schema imports retain their original units and currency; they do not feed the INR/metric canonical analytics until those assumptions are confirmed. Tenant-protected CSV exports are available at `/exports/{trips|fuel|expenses|maintenance}.csv` for owner, admin, manager and analyst roles; generated files guard against spreadsheet formula injection.

## Local development

Requirements: Docker Compose. Start the whole local stack with:

```sh
docker compose up --build
```

Open the app at `http://localhost:8080`, API at `http://localhost:8000`, and docs at `/docs`. Compose runs Alembic migrations before starting the API. Data is stored in named PostgreSQL and upload volumes.

The local database starts with a separate `postgres` bootstrap account and a non-superuser `fleetiq` application/database owner, so forced RLS is exercised locally. It publishes PostgreSQL on host port `5433` by default to avoid colliding with a local PostgreSQL service; set `DB_HOST_PORT` to change it. The bootstrap SQL runs only when the PostgreSQL volume is first created.

For local backend development without containers, use Python 3.11+ and:

```sh
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example .env
alembic upgrade head
uvicorn app.main:app --reload
```

The API is at `http://localhost:8000`; interactive docs are at `/docs`. The first registered user creates a company workspace. Owners and admins can create seven-day team invitations through the API. Email delivery is not configured; the API returns a token for the administrator to share.

To run unit tests: `cd backend && pytest`. The PostgreSQL RLS integration test is skipped unless `FLEETIQ_TEST_DATABASE_URL` points to a dedicated, migrated database using a non-superuser role.

Frontend setup: `cd frontend && npm install && npm run dev`. Set `VITE_API_URL` if the API is not at `http://localhost:8000`.

## Data rules

- Tenant context is set transaction-locally for PostgreSQL RLS. Application queries also scope by tenant; database policies are defense in depth.
- Original uploaded files and source-row values are retained. Canonical imports normalize only confirmed, recognized units; source-schema imports retain the supplied measures and currency as provided.
- Unknown units/currencies and absent values are never silently converted to zero.
- Monetary values use decimal types. Timestamps are timezone-aware; display timezone is Asia/Kolkata.
- A capability can be `available`, `partial`, `unavailable`, or `blocked`. Missing source data is not a zero measurement.
- Imports retain source batch and row lineage; import records are isolated by tenant.
- Viewers cannot access financial metrics or exports. Owners and admins can inspect tenant audit events.

## Initial supported analytics

Trips: valid trip counts and mapped distance. Fuel: imported litres and dated trends. Financial contribution: shown only when revenue and expenses reconcile by trip ID; it is labeled contribution after listed costs, not net profit. Fuel efficiency stays partial until fuel and distance can be attributed to the same trips/vehicles. Maintenance readiness is detected, but a maintenance analytics page is not enabled yet.

## Implemented modules

- **Multi-tenant Auth & Security:** Argon2 password hashing, JWT access tokens, refresh-token rotation with reuse detection (`/auth/refresh`, `/auth/sessions`), password reset tokens, email verification, RBAC (`owner`, `admin`, `manager`, `analyst`, `viewer`), and PostgreSQL `FORCE ROW LEVEL SECURITY`.
- **Data Intelligence v1:** CSV, Excel, digital PDF (PyMuPDF), image (OCR/staging), and accounting exports (Tally XML, Zoho Books CSV) via Celery + Redis (`processing_jobs`) and S3/MinIO or local storage, with inline row corrections, idempotent batch approvals (`import_approvals`), and `SourceRow` lineage.
- **Master & Daily Vehicle Facts:** `master_vehicles`, `master_drivers`, `master_customers`, `vehicle_status_events`, `fact_vehicle_daily` (`occupied`, `idle`, `maintenance`), and deterministic maintenance/license expiry alerts (`/master/alerts`).
- **Analytics, Forecasting & Optimization:** Capability-gated `/analytics/overview`, `/routes`, `/maintenance`, `/customers`, `/drivers`, `/fleet` (with `start_date`/`end_date` filtering), sufficiency-gated 3-level forecasting (`/analytics/forecasts`), freight pricing calculator (`/optimization/quote`), backhaul & vehicle allocation optimizer (`/optimization/backhaul`, `/optimization/allocate`), tool-gated AI Advisor (`/advisor/ask`), and external Indian freight market benchmarks (`/market/corridors`).
- **Frontend:** Modular React + TypeScript + TanStack Query UI (`src/features/*`) with the Haulog.com palette, Data Readiness, Reports CSV exports, Team & Security, and Company Settings.

Secrets belong in environment variables or a secrets manager. Never commit `.env`.
