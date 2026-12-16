"""PostgreSQL RLS contract test. Run against an isolated, migrated test database."""
import os
from uuid import uuid4
import pytest
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.orm import Session
from app.models import Company


@pytest.mark.integration
def test_rls_hides_another_tenant_and_rejects_cross_tenant_insert():
    url = os.getenv("FLEETIQ_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set FLEETIQ_TEST_DATABASE_URL to a migrated, isolated PostgreSQL test database")
    engine = create_engine(url, pool_pre_ping=True)
    tenant_a, tenant_b, tenant_c = uuid4(), uuid4(), uuid4()
    try:
        with Session(engine) as db:
            bypass = db.scalar(text("SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname = current_user"))
            assert not bypass, "The test connection must use a non-superuser role without BYPASSRLS"
            for tenant_id, name in ((tenant_a, "Tenant A"), (tenant_b, "Tenant B")):
                db.execute(text("SELECT set_config('app.tenant_id', :id, true)"), {"id": str(tenant_id)})
                db.add(Company(id=tenant_id, tenant_id=tenant_id, name=name))
                db.commit()
            db.execute(text("SELECT set_config('app.tenant_id', :id, true)"), {"id": str(tenant_a)})
            assert db.scalar(select(Company).where(Company.id == tenant_b)) is None
            db.add(Company(id=tenant_c, tenant_id=tenant_c, name="Cross-tenant insert"))
            with pytest.raises(Exception):
                db.flush()
            db.rollback()

            # Verify every tenant-scoped table has RLS enabled, forced, and a tenant_isolation policy.
            missing = db.execute(
                text(
                    """
                    SELECT c.relname
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public'
                      AND c.relkind = 'r'
                      AND EXISTS (
                          SELECT 1 FROM information_schema.columns col
                          WHERE col.table_schema = 'public'
                            AND col.table_name = c.relname
                            AND col.column_name = 'tenant_id'
                      )
                      AND (
                          NOT c.relrowsecurity
                          OR NOT c.relforcerowsecurity
                          OR NOT EXISTS (
                              SELECT 1 FROM pg_policies p
                              WHERE p.schemaname = 'public'
                                AND p.tablename = c.relname
                                AND p.policyname = 'tenant_isolation'
                          )
                      )
                    ORDER BY c.relname
                    """
                )
            ).scalars().all()
            assert missing == [], f"Tables missing forced RLS or tenant_isolation policy: {missing}"
    finally:
        with Session(engine) as db:
            for tenant_id in (tenant_a, tenant_b):
                db.execute(text("SELECT set_config('app.tenant_id', :id, true)"), {"id": str(tenant_id)})
                db.execute(delete(Company).where(Company.tenant_id == tenant_id))
                db.commit()
        engine.dispose()
