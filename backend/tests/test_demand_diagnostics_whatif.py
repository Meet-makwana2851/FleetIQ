from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

from app.analytics import analyze_profitability_and_diagnostics
from app.demand_patterns import analyze_demand_patterns
from app.forecasting import generate_forecasts, simulate_what_if
from app.master_service import compute_master_alerts


def _trip(tid, d, orig, dest, cust, veh, dist, rev):
    return SimpleNamespace(
        trip_id=tid,
        trip_date=d,
        origin=orig,
        destination=dest,
        customer_name=cust,
        customer_id=cust,
        vehicle_id=veh,
        distance_km=Decimal(str(dist)),
        revenue_inr=Decimal(str(rev)),
    )


def test_demand_patterns_heatmap_and_trends():
    vehicles = [SimpleNamespace(registration_number="MH12TR1001", vehicle_type="32ft MXL")]
    trips = [
        _trip("T1", date(2026, 2, 5), "Pune", "Mumbai", "Acme", "MH12TR1001", 150, 12000),
        _trip("T2", date(2026, 2, 26), "Pune", "Mumbai", "Acme", "MH12TR1001", 150, 12000),
        _trip("T3", date(2026, 3, 26), "Pune", "Delhi", "Beta", "MH12TR1001", 1400, 55000),
        _trip("T4", date(2026, 3, 27), "Pune", "Delhi", "Beta", "MH12TR1001", 1400, 56000),
    ]
    res = analyze_demand_patterns(trips, vehicles, include_revenue=True)
    assert res["total_dated_trips"] == 4
    day26 = next(x for x in res["by_day_of_month"] if x["day"] == 26)
    assert day26["trips"] == 2
    assert len(res["lane_trends"]) == 2
    assert res["vehicle_type_demand"][0]["vehicle_type"] == "32ft MXL"

    redacted = analyze_demand_patterns(trips, vehicles, include_revenue=False)
    assert "revenue_inr" not in redacted["by_day_of_month"][0]


def test_profitability_idle_patterns_and_anomalies():
    trips = [
        _trip("T1", date(2026, 3, 1), "Pune", "Chennai", "Acme", "MH12TR1001", 1200, 40000),
        _trip("T2", date(2026, 3, 10), "Pune", "Mumbai", "Beta", "MH12TR1002", 150, 15000),
    ]
    fuels = [
        SimpleNamespace(fuel_id="F1", vehicle_id="MH12TR1001", amount_inr=Decimal("10000")),
        SimpleNamespace(fuel_id="F2", vehicle_id="MH12TR1001", amount_inr=Decimal("10000")),
        SimpleNamespace(fuel_id="F3", vehicle_id="MH12TR1002", amount_inr=Decimal("10000")),
        SimpleNamespace(fuel_id="F4", vehicle_id="MH12TR1001", amount_inr=Decimal("35000")),
    ]
    expenses = [
        SimpleNamespace(expense_id="E1", trip_id="T1", vehicle_id="MH12TR1001", category="Toll", amount_inr=Decimal("5000")),
    ]
    maints = [
        SimpleNamespace(maintenance_id="M1", vehicle_id="MH12TR1001", maintenance_date=date(2026, 3, 5), amount_inr=Decimal("2000")),
    ]
    facts = [
        SimpleNamespace(vehicle_reg="MH12TR1001", fact_date=date(2026, 3, 1), status="occupied", distance_km=1200),
        SimpleNamespace(vehicle_reg="MH12TR1001", fact_date=date(2026, 3, 2), status="idle", distance_km=0),
        SimpleNamespace(vehicle_reg="MH12TR1001", fact_date=date(2026, 3, 3), status="idle", distance_km=0),
    ]
    diag = analyze_profitability_and_diagnostics(
        trips, fuels, expenses, maints, facts, [], fixed_cost_per_idle_day=Decimal("2500"), include_financial=True
    )
    assert diag["cost_per_km"]["cost_per_km_inr"] > 0
    assert diag["idle_summary"]["idle_days"] == 2
    assert diag["idle_summary"]["estimated_idle_cost_inr"] == 5000.0
    assert diag["idle_patterns"][0]["after_destination"] == "Chennai"
    assert any(a["type"] == "abnormal_fuel_spend" for a in diag["anomalies"])


def test_forecasts_what_if_and_vehicle_compliance_alerts():
    trips = [
        _trip(f"T{i}", date(2026, 2 if i < 6 else 3, (i % 20) + 1), "Pune", "Mumbai", "Acme" if i < 6 else "Beta", f"MH12TR100{i % 2}", 150, 14000)
        for i in range(12)
    ]
    expenses = [SimpleNamespace(expense_date=date(2026, 2, 10), amount_inr=Decimal("20000")), SimpleNamespace(expense_date=date(2026, 3, 10), amount_inr=Decimal("22000"))]
    fc = generate_forecasts(trips, expenses, [], include_financial=True)
    assert fc["sufficiency"]["eligible"] is True
    assert len(fc["lane_forecasts"]) == 1
    assert any(s["shipper"] == "Acme" and s["risk_level"] == "high" for s in fc["shipper_churn_risk"])

    w_add = simulate_what_if(trips, expenses, action="add_trucks", truck_count=2, include_financial=True)
    assert w_add["projected_monthly_trips"] > w_add["baseline_monthly_trips"]

    w_drop = simulate_what_if(trips, expenses, action="drop_lane", lane_origin="Pune", lane_destination="Mumbai", include_financial=True)
    assert w_drop["matched_historical_trips"] == 12
    assert w_drop["projected_monthly_trips"] == 0.0

    today = date(2026, 4, 1)
    v = SimpleNamespace(
        registration_number="MH12TR1001",
        last_service_date=today,
        insurance_expiry=today + timedelta(days=10),
        fitness_expiry=today - timedelta(days=2),
        permit_expiry=None,
        puc_expiry=None,
    )
    alerts = compute_master_alerts([v], [], [], [], today=today)
    types = {a["alert_type"] for a in alerts}
    assert "vehicle_insurance_expiry" in types
    assert "vehicle_fitness_expiry" in types
