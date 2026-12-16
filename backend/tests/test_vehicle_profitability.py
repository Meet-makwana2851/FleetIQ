from datetime import date
from decimal import Decimal
import os
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.analytics import analyze_profitability_and_diagnostics
from app.main import app


def _trip(tid, veh, dist, rev, d=date(2026, 10, 5)):
    return SimpleNamespace(
        trip_id=tid,
        trip_date=d,
        origin="Pune",
        destination="Mumbai",
        customer_name="Acme",
        customer_id="Acme",
        vehicle_id=veh,
        distance_km=Decimal(str(dist)) if dist is not None else None,
        revenue_inr=Decimal(str(rev)) if rev is not None else None,
    )


def test_vehicle_profitability_profitable_and_loss_making():
    trips = [
        _trip("T1", "MH12TR1001", 500, 30000),
        _trip("T2", "MH12TR1001", 500, 30000),
        _trip("T3", "KA03MN7789", 400, 12000),
    ]
    fuels = [
        SimpleNamespace(fuel_id="F1", trip_id="T1", vehicle_id="MH12TR1001", amount_inr=Decimal("12000")),
        SimpleNamespace(fuel_id="F2", trip_id="T3", vehicle_id="KA03MN7789", amount_inr=Decimal("10000")),
    ]
    expenses = [
        SimpleNamespace(expense_id="E1", trip_id="T1", vehicle_id=None, category="Toll", amount_inr=Decimal("3000")),
        SimpleNamespace(expense_id="E2", trip_id="T3", vehicle_id="KA03MN7789", category="Toll", amount_inr=Decimal("4000")),
    ]
    maints = [
        SimpleNamespace(maintenance_id="M1", vehicle_id="MH12TR1001", maintenance_date=date(2026, 10, 6), amount_inr=Decimal("5000")),
        SimpleNamespace(maintenance_id="M2", vehicle_id="KA03MN7789", maintenance_date=date(2026, 10, 7), amount_inr=Decimal("6000")),
    ]

    diag = analyze_profitability_and_diagnostics(
        trips, fuels, expenses, maints, [], [], fixed_cost_per_idle_day=Decimal("2000"), include_financial=True
    )
    by_reg = {v["vehicle_reg"]: v for v in diag["vehicle_profitability"]}

    win = by_reg["MH12TR1001"]
    assert win["revenue_inr"] == 60000.0
    assert win["fuel_cost_inr"] == 12000.0
    assert win["expense_cost_inr"] == 3000.0  # attributed via trip_id
    assert win["maintenance_cost_inr"] == 5000.0
    assert win["recorded_cost_inr"] == 20000.0
    assert win["profit_inr"] == 40000.0
    assert win["profit_label"] == "Profit after recorded costs"
    assert win["cost_per_km_inr"] == 20.0
    assert win["profit_per_km_inr"] == 40.0
    assert win["profit_per_trip_inr"] == 20000.0
    assert win["margin_pct"] == 66.7
    assert win["loss_making"] is False
    assert win["data_quality"]["coverage_status"] == "complete"
    assert win["data_quality"]["fixed_idle_cost_configured"] is True

    loss = by_reg["KA03MN7789"]
    assert loss["profit_inr"] == -8000.0
    assert loss["loss_making"] is True
    assert loss["profit_per_km_inr"] == -20.0
    assert loss["margin_pct"] == -66.7


def test_vehicle_profitability_missing_data_zero_denominators_and_unconfigured_idle():
    trips = [
        _trip("T1", "MH14KL2040", None, None),
        _trip("T2", "MH14KL2040", 0, 0),
    ]
    diag = analyze_profitability_and_diagnostics(
        trips, [], [], [], [], [], fixed_cost_per_idle_day=Decimal("0"), include_financial=True
    )
    row = diag["vehicle_profitability"][0]
    assert row["cost_per_km_inr"] is None
    assert row["profit_per_km_inr"] is None
    assert row["profit_per_trip_inr"] == 0.0  # 1 eligible trip with 0 revenue
    assert row["margin_pct"] is None
    dq = row["data_quality"]
    assert dq["total_trips"] == 2
    assert dq["eligible_revenue_trips"] == 1
    assert dq["missing_revenue_trips"] == 1
    assert dq["missing_distance_trips"] == 1
    assert dq["has_fuel_records"] is False
    assert dq["has_expense_records"] is False
    assert dq["has_maintenance_records"] is False
    assert dq["fixed_idle_cost_configured"] is False
    assert dq["coverage_status"] == "partial"
    assert any("missing data, not zero consumption" in n for n in dq["notes"])
    assert any("Fixed idle cost not configured" in n for n in dq["notes"])


@pytest.mark.integration
def test_vehicle_profitability_tenant_isolation_and_viewer_redaction():
    if not os.getenv("FLEETIQ_TEST_DATABASE_URL"):
        pytest.skip("Set FLEETIQ_TEST_DATABASE_URL to run PostgreSQL tenant isolation test")

    suffix = uuid4().hex[:8]
    with TestClient(app) as client:
        ra = client.post(
            "/auth/register",
            json={"company_name": f"VP Alpha {suffix}", "full_name": "Owner A", "email": f"vp_alpha_{suffix}@test.in", "password": "AlphaPassword@2026!"},
        )
        assert ra.status_code == 201
        tok_a = ra.json()["access_token"]
        tid_a = client.get("/auth/companies", headers={"Authorization": f"Bearer {tok_a}"}).json()[0]["id"]
        ha = {"Authorization": f"Bearer {tok_a}", "X-Tenant-ID": tid_a}

        csv_bytes = b"trip_id,trip_date,vehicle_id,driver_id,customer_id,origin,destination,distance_km,revenue_inr\nVPT1,2026-10-01,MH12VP0001,D1,Acme,Pune,Mumbai,200,25000\n"
        up = client.post("/imports", headers=ha, files={"file": ("vp_trips.csv", csv_bytes, "text/csv")})
        bid = up.json()["id"]
        client.post(
            f"/imports/{bid}/map",
            headers=ha,
            json={
                "dataset_type": "trips",
                "column_map": {
                    "trip_id": "trip_id",
                    "trip_date": "trip_date",
                    "vehicle_id": "vehicle_id",
                    "driver_id": "driver_id",
                    "customer_id": "customer_id",
                    "origin": "origin",
                    "destination": "destination",
                    "distance_km": "distance_km",
                    "revenue_inr": "revenue_inr",
                },
                "units": {"distance_km": "km", "revenue_inr": "inr"},
            },
        )
        client.post(f"/imports/{bid}/approve", headers=ha, json={"decision": "approved", "idempotency_key": f"vp-{suffix}"})

        diag_a = client.get("/analytics/diagnostics", headers=ha).json()
        assert len(diag_a["vehicle_profitability"]) == 1
        assert diag_a["vehicle_profitability"][0]["vehicle_reg"] == "MH12VP0001"

        rb = client.post(
            "/auth/register",
            json={"company_name": f"VP Beta {suffix}", "full_name": "Owner B", "email": f"vp_beta_{suffix}@test.in", "password": "BetaPassword@2026!"},
        )
        tok_b = rb.json()["access_token"]
        tid_b = client.get("/auth/companies", headers={"Authorization": f"Bearer {tok_b}"}).json()[0]["id"]
        hb = {"Authorization": f"Bearer {tok_b}", "X-Tenant-ID": tid_b}
        diag_b = client.get("/analytics/diagnostics", headers=hb).json()
        assert diag_b["vehicle_profitability"] == []
