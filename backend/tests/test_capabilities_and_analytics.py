from types import SimpleNamespace
from uuid import uuid4

from app.analytics import compute_fuel_cost_per_litre, compute_fuel_efficiency, summarize_customers, summarize_drivers, summarize_maintenance, summarize_routes
from app.capabilities import calculate_capabilities


class _ScalarResult:
    def __init__(self, items):
        self._items = items

    def all(self):
        return self._items

    def __iter__(self):
        return iter(self._items)


class _FakeSession:
    def __init__(self, batches, rows):
        self._batches = batches
        self._rows = rows
        self._call = 0

    def scalars(self, _stmt):
        self._call += 1
        return _ScalarResult(self._batches if self._call == 1 else self._rows)


def test_capabilities_enable_route_maintenance_and_reconciled_fuel_efficiency():
    tenant_id = uuid4()
    trip_batch_id = uuid4()
    fuel_batch_id = uuid4()
    maint_batch_id = uuid4()

    batches = [
        SimpleNamespace(
            id=trip_batch_id,
            tenant_id=tenant_id,
            dataset_type="trips",
            status="imported",
            column_map={"distance_km": "dist", "origin": "src", "destination": "dst"},
        ),
        SimpleNamespace(
            id=fuel_batch_id,
            tenant_id=tenant_id,
            dataset_type="fuel",
            status="imported",
            column_map={"litres": "qty"},
        ),
        SimpleNamespace(
            id=maint_batch_id,
            tenant_id=tenant_id,
            dataset_type="maintenance",
            status="imported",
            column_map={"maintenance_date": "date", "amount_inr": "cost"},
        ),
    ]
    rows = [
        SimpleNamespace(
            batch_id=trip_batch_id,
            normalized_values={"trip_id": "T1", "vehicle_id": "MH12AB1234", "distance_km": "400", "origin": "Pune", "destination": "Mumbai"},
        ),
        SimpleNamespace(
            batch_id=fuel_batch_id,
            normalized_values={"trip_id": "T1", "vehicle_id": "MH12AB1234", "litres": "100"},
        ),
        SimpleNamespace(
            batch_id=maint_batch_id,
            normalized_values={"maintenance_date": "2026-04-05", "amount_inr": "5000"},
        ),
    ]

    caps = {c["key"]: c for c in calculate_capabilities(_FakeSession(batches, rows), tenant_id)}
    assert caps["route_analytics"]["status"] == "available"
    assert caps["maintenance_analytics"]["status"] == "available"
    assert caps["fuel_efficiency"]["status"] == "available"


def test_capabilities_keep_unreconciled_fuel_efficiency_partial():
    tenant_id = uuid4()
    trip_batch_id = uuid4()
    fuel_batch_id = uuid4()

    batches = [
        SimpleNamespace(id=trip_batch_id, tenant_id=tenant_id, dataset_type="trips", status="imported", column_map={"distance_km": "dist"}),
        SimpleNamespace(id=fuel_batch_id, tenant_id=tenant_id, dataset_type="fuel", status="imported", column_map={"litres": "qty"}),
    ]
    rows = [
        SimpleNamespace(batch_id=trip_batch_id, normalized_values={"trip_id": "T1", "distance_km": "300"}),
        SimpleNamespace(batch_id=fuel_batch_id, normalized_values={"trip_id": "T999", "litres": "50"}),
    ]

    caps = {c["key"]: c for c in calculate_capabilities(_FakeSession(batches, rows), tenant_id)}
    assert caps["fuel_efficiency"]["status"] == "partial"
    assert caps["maintenance_analytics"]["status"] == "unavailable"


def test_summarize_routes_and_viewer_redaction():
    trips = [
        SimpleNamespace(origin="Pune", destination="Mumbai", distance_km="150", revenue_inr="10000"),
        SimpleNamespace(origin="Pune", destination="Mumbai", distance_km="150", revenue_inr="12000"),
        SimpleNamespace(origin=None, destination="Delhi", distance_km="500", revenue_inr="20000"),
    ]
    full = summarize_routes(trips, include_revenue=True)
    assert full["route_count"] == 1
    assert full["omitted_rows"] == 1
    assert full["routes"][0]["trips"] == 2
    assert full["routes"][0]["total_distance_km"] == "300"
    assert full["routes"][0]["revenue_inr"] == "22000"

    viewer = summarize_routes(trips, include_revenue=False)
    assert "revenue_inr" not in viewer["routes"][0]


def test_summarize_maintenance_and_viewer_redaction():
    records = [
        SimpleNamespace(maintenance_date="2026-04-01", category="Tyres", amount_inr="4000"),
        SimpleNamespace(maintenance_date="2026-04-15", category="Tyres", amount_inr="6000"),
        SimpleNamespace(maintenance_date="2026-05-02", category="Engine", amount_inr="15000"),
    ]
    full = summarize_maintenance(records, include_cost=True)
    assert full["events"] == 3
    assert full["total_cost_inr"] == "25000"
    assert full["by_category"][0]["category"] == "Tyres"
    assert len(full["monthly_cost"]) == 2

    viewer = summarize_maintenance(records, include_cost=False)
    assert viewer["total_cost_inr"] is None
    assert viewer["monthly_cost"] == []
    assert "total_cost_inr" not in viewer["by_category"][0]


def test_compute_fuel_efficiency_only_uses_reconciled_records():
    trips = [
        SimpleNamespace(trip_id="T1", vehicle_id="V1", distance_km="450"),
        SimpleNamespace(trip_id="T2", vehicle_id="V2", distance_km="500"),
    ]
    fuel = [
        SimpleNamespace(trip_id="T1", vehicle_id="V1", litres="100"),
        SimpleNamespace(trip_id="T9", vehicle_id="V9", litres="80"),
    ]
    result = compute_fuel_efficiency(trips, fuel)
    assert result is not None
    assert result["km_per_litre"] == "4.50"
    assert result["matched_fuel_rows"] == 1
    assert result["total_fuel_rows"] == 2


def test_summarize_customers_and_drivers_with_viewer_redaction():
    trips = [
        SimpleNamespace(customer_id="Acme Corp", driver_id="Rajesh", vehicle_id="MH12AB1234", origin="Pune", destination="Mumbai", distance_km="150", revenue_inr="18000"),
        SimpleNamespace(customer_id="Acme Corp", driver_id="Rajesh", vehicle_id="DL01CD5678", origin="Delhi", destination="Jaipur", distance_km="250", revenue_inr="27000"),
        SimpleNamespace(customer_id="Beta Ltd", driver_id=None, vehicle_id="MH12AB1234", origin="Pune", destination="Mumbai", distance_km="150", revenue_inr="15000"),
    ]
    cust = summarize_customers(trips, include_revenue=True)
    assert cust["customer_count"] == 2
    assert cust["customers"][0]["customer_id"] == "Acme Corp"
    assert cust["customers"][0]["revenue_inr"] == "45000"
    assert cust["customers"][0]["revenue_share_pct"] == 75.0

    cust_viewer = summarize_customers(trips, include_revenue=False)
    assert "revenue_inr" not in cust_viewer["customers"][0]

    drv = summarize_drivers(trips, include_revenue=True)
    assert drv["driver_count"] == 1
    assert drv["omitted_rows"] == 1
    assert drv["drivers"][0]["avg_distance_km"] == "200.0"
    assert drv["drivers"][0]["vehicles_driven"] == 2


def test_compute_fuel_cost_per_litre():
    fuel = [
        SimpleNamespace(litres="100", amount_inr="9500"),
        SimpleNamespace(litres="50", amount_inr="4850"),
        SimpleNamespace(litres="40", amount_inr=None),
    ]
    res = compute_fuel_cost_per_litre(fuel)
    assert res is not None
    assert res["total_fuel_spend_inr"] == "14350.00"
    assert res["cost_per_litre_inr"] == "95.67"
    assert res["matched_rows"] == 2
