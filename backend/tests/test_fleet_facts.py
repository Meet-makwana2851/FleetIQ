from datetime import date
from types import SimpleNamespace

from app.fleet_facts import build_daily_vehicle_facts, summarize_fleet_utilization


def test_build_daily_vehicle_facts_distinguishes_occupied_idle_maintenance():
    trips = [
        SimpleNamespace(trip_id="T1", vehicle_id="GJ-01-AB-1234", trip_date=date(2026, 4, 1), distance_km="300", revenue_inr="15000"),
        SimpleNamespace(trip_id="T2", vehicle_id="gj 01 ab 1234", trip_date=date(2026, 4, 4), distance_km="250", revenue_inr="12000"),
    ]
    fuel = [SimpleNamespace(vehicle_id="GJ01AB1234", fuel_date=date(2026, 4, 1), litres="60")]
    maints = [SimpleNamespace(maintenance_id="M1", vehicle_id="GJ-01-AB-1234", maintenance_date=date(2026, 4, 3), amount_inr="4000")]

    facts, events = build_daily_vehicle_facts(trips, fuel, maints)
    by_day = {f["fact_date"]: f for f in facts}

    assert by_day[date(2026, 4, 1)]["status"] == "occupied"
    assert by_day[date(2026, 4, 2)]["status"] == "idle"
    assert by_day[date(2026, 4, 3)]["status"] == "maintenance"
    assert by_day[date(2026, 4, 4)]["status"] == "occupied"
    assert any(ev["status"] == "idle" and ev["event_date"] == date(2026, 4, 2) for ev in events)

    fact_objs = [SimpleNamespace(**f) for f in facts]
    summary = summarize_fleet_utilization(fact_objs, include_revenue=True)
    assert summary["vehicle_count"] == 1
    assert summary["occupied_days"] == 2
    assert summary["idle_days"] == 1
    assert summary["maintenance_days"] == 1
    assert summary["fleet_utilization_pct"] == 66.7
    assert summary["vehicles"][0]["revenue_inr"] == "27000"

    viewer_summary = summarize_fleet_utilization(fact_objs, include_revenue=False)
    assert "revenue_inr" not in viewer_summary["vehicles"][0]
