from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.forecasting import assess_data_sufficiency, generate_forecasts
from app.optimization import allocate_vehicles_to_bookings, answer_advisor_question, calculate_freight_quote, match_backhaul_loads


def test_data_sufficiency_and_forecast_gating():
    short_trips = [SimpleNamespace(trip_date=date(2026, 4, i + 1), revenue_inr="10000") for i in range(5)]
    short_res = generate_forecasts(short_trips, [], [], include_financial=True)
    assert short_res["sufficiency"]["tier"] == "insufficient"
    assert short_res["forecasts"] == []

    trips = []
    expenses = []
    for month in (2, 3, 4):
        for idx in range(5):
            d = date(2026, month, idx + 1)
            trips.append(SimpleNamespace(trip_date=d, revenue_inr="20000"))
            expenses.append(SimpleNamespace(expense_date=d, amount_inr="5000"))

    suff = assess_data_sufficiency(trips)
    assert suff["tier"] == "level_1_rules"
    assert suff["eligible"] is True

    fc = generate_forecasts(trips, expenses, [], include_financial=True)
    types = {f["model_type"] for f in fc["forecasts"]}
    assert {"demand_trips", "revenue_inr", "listed_expenses_inr", "projected_contribution_inr"} <= types

    viewer_fc = generate_forecasts(trips, expenses, [], include_financial=False)
    viewer_types = {f["model_type"] for f in viewer_fc["forecasts"]}
    assert "revenue_inr" not in viewer_types
    assert "demand_trips" in viewer_types


def test_calculate_freight_quote_uses_reconciled_efficiency():
    trips = [SimpleNamespace(trip_id="T1", vehicle_id="V1", origin="Pune", destination="Mumbai", distance_km="400", revenue_inr="20000")]
    fuel = [SimpleNamespace(trip_id="T1", vehicle_id="V1", litres="100", amount_inr="9500")]
    quote = calculate_freight_quote(
        origin="Pune",
        destination="Mumbai",
        distance_km=Decimal("200"),
        target_margin_pct=Decimal("20"),
        trip_rows=trips,
        fuel_rows=fuel,
        toll_and_driver_inr=Decimal("1000"),
        has_return_load=False,
    )
    assert quote["cost_basis"]["km_per_litre"] == "4.00"
    assert Decimal(quote["recommended_quote_inr"]) > Decimal(quote["minimum_viable_price_inr"])


def test_advisor_enforces_rbac_and_capability_gates():
    caps = {
        "maintenance_analytics": {"status": "unavailable", "reason": "No maintenance data has been imported"},
        "route_analytics": {"status": "available", "reason": "OK"},
    }
    trips = [SimpleNamespace(origin="Pune", destination="Mumbai", distance_km="150", revenue_inr="18000")]

    viewer_fin = answer_advisor_question("What is our total revenue?", "viewer", caps, trips, [], [], [], [])
    assert viewer_fin["intent"] == "financial_restricted"

    missing_maint = answer_advisor_question("How many maintenance events?", "owner", caps, trips, [], [], [], [])
    assert "unavailable" in missing_maint["answer"].lower()

    route_ans = answer_advisor_question("Which route has the most trips?", "owner", caps, trips, [], [], [], [])
    assert "Pune → Mumbai" in route_ans["answer"]


def test_backhaul_matcher_and_allocation_optimizer():
    trips = [
        SimpleNamespace(trip_id="T1", vehicle_id="MH12AB1234", origin="Pune", destination="Mumbai", trip_date=date(2026, 4, 28), distance_km="150", revenue_inr="18000"),
        SimpleNamespace(trip_id="T2", vehicle_id="DL01CD5678", origin="Delhi", destination="Jaipur", trip_date=date(2026, 4, 28), distance_km="280", revenue_inr="27000"),
    ]
    fuel = [SimpleNamespace(trip_id="T1", vehicle_id="MH12AB1234", litres="37.5", amount_inr="3562.5")]
    facts = [
        SimpleNamespace(vehicle_reg="DL01CD5678", fact_date=date(2026, 5, 2), status="maintenance"),
    ]
    bookings = [
        SimpleNamespace(booking_code="BK-1", customer_name="Acme", origin="Mumbai", destination="Pune", distance_km="150", offered_rate_inr="20000", target_date=date(2026, 5, 2), status="open"),
        SimpleNamespace(booking_code="BK-BAD", customer_name="Cheap", origin="Mumbai", destination="Pune", distance_km="200", offered_rate_inr="1000", target_date=date(2026, 5, 2), status="open"),
    ]

    bh = match_backhaul_loads(trips, fuel, facts, bookings)
    assert bh["skipped_unprofitable_bookings"] == 1
    assert bh["matches"][0]["booking_code"] == "BK-1"
    assert bh["matches"][0]["vehicle_reg"] == "MH12AB1234"
    assert bh["matches"][0]["match_type"] == "direct_backhaul"
    assert bh["matches"][0]["match_score"] == 100

    alloc = allocate_vehicles_to_bookings(trips, fuel, facts, bookings)
    assert len(alloc["assignments"]) == 1
    assert alloc["assignments"][0]["vehicle_reg"] == "MH12AB1234"
    assert any(u["booking_code"] == "BK-BAD" for u in alloc["unassigned_bookings"])
