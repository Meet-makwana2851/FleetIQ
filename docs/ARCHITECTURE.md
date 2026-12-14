# FleetIQ architecture and first release

## Request and tenant boundary

Users are global identities. A company workspace is the tenant boundary; memberships carry a role. Authenticated requests send `X-Tenant-ID`. The API validates the bearer token, checks the user's membership in that tenant, and sets `app.user_id` and `app.tenant_id` transaction-locally. Tenant tables use PostgreSQL RLS and the API also filters by tenant ID. Composite foreign keys connect staged and canonical records only to batches and source rows in the same tenant.

The shared application database role owns the schema, so tables use `FORCE ROW LEVEL SECURITY`. Use a distinct migration role in production and a restricted application role with only the grants it needs. Do not expose SQL credentials to the client.

## Import transaction

1. The API accepts CSV/XLS/XLSX under configured row and file limits, stores the original under a generated tenant path, and stores its SHA-256.
2. Profiling reports headers, inferred types, missing-value percentages and sample values. IDs stay strings in CSV parsing to preserve leading zeroes.
3. The user confirms a dataset type, source-column mappings and units. Unknown units cannot be mapped into canonical fields.
4. Each source row keeps its original values, mapped values, row number and validation errors. Canonical imports project into typed trip, fuel, expense or maintenance tables. The 14 source-schema entities project into tenant-scoped `fleet_*` tables with typed columns and source-row/batch lineage; source units are retained without implicit conversion.
5. Duplicate business IDs are rejected within a tenant. Mapping and data writes are transactional; an import can be remapped without leaving its previous canonical projection behind.
6. Capabilities recalculate from canonical mapped fields, valid rows, value coverage and reconciled relationships. Source-schema tables are available for later analytics; they do not claim canonical metrics until units, currency and business definitions are confirmed.

## API sketch

- `POST /auth/register` creates the first account and company.
- `POST /auth/login` returns a short-lived bearer token; `GET /auth/companies` lists its workspaces.
- Tenant API calls include `Authorization: Bearer <token>` and `X-Tenant-ID: <company UUID>`.
- `POST /imports` profiles an uploaded file. `POST /imports/{id}/map` confirms the mapping. `GET /imports/{id}/errors` returns row-level validation issues.
- `GET /imports/schema` lists the 14 source-schema entities, key fields, and relationships. Source-schema imports accept up to 300,000 rows per file and must be loaded in parent-before-child order.
- `GET /capabilities` reports available, partial, unavailable or blocked metrics.
- `GET /analytics/overview` returns supported metrics and observed monthly series.
- `GET /exports/{trips|fuel|expenses|maintenance}.csv` exports authorized canonical records.
- `POST /team/invitations` issues a seven-day invitation token; `POST /team/invitations/accept` accepts it for an authenticated account with a matching email.

## Current release status

Implemented across migrations `0001` through `0010`:
- Multi-tenant auth with refresh-token rotation, session revocation, password reset, email verification, and RBAC.
- Celery + Redis async upload processing (`process_upload_task`), S3/MinIO or local object storage, PyMuPDF PDF extraction, Tally XML & Zoho Books CSV adapters, inline row corrections, and idempotent review approvals.
- Canonical projections + 14 `fleet_*` source-schema tables + `master_*` entities + `fact_vehicle_daily` (`occupied`, `idle`, `maintenance`).
- Capability-gated analytics (`/analytics/overview`, `/routes`, `/maintenance`, `/customers`, `/drivers`, `/fleet`) with `start_date`/`end_date` filtering, 3-level sufficiency-gated forecasting, pricing/backhaul/allocation optimization, tool-gated AI Advisor, and isolated external Indian freight market benchmarks (`/market/corridors`).
