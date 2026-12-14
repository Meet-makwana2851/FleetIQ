from collections import defaultdict
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import ImportBatch, SourceRow

RULES = {
    "trip_analytics": ("trips", {"distance_km"}),
    "fleet_utilization": ("trips", {"vehicle_id", "trip_date"}),
    "route_analytics": ("trips", {"origin", "destination"}),
    "customer_analytics": ("trips", {"customer_id"}),
    "driver_performance": ("trips", {"driver_id"}),
    "fuel_analytics": ("fuel", {"litres"}),
    "fuel_efficiency": ("trips", {"distance_km"}),
    "maintenance_analytics": ("maintenance", {"maintenance_date", "amount_inr"}),
}


def calculate_capabilities(db: Session, tenant_id) -> list[dict]:
    batches = db.scalars(select(ImportBatch).where(ImportBatch.tenant_id == tenant_id, ImportBatch.status == "imported")).all()
    rows_by_batch = defaultdict(list)
    canonical_batch_ids = [b.id for b in batches if b.dataset_type in {"trips", "fuel", "expenses", "maintenance"}]
    if canonical_batch_ids:
        for row in db.scalars(select(SourceRow).where(SourceRow.tenant_id == tenant_id, SourceRow.batch_id.in_(canonical_batch_ids), SourceRow.validation_status == "valid")):
            rows_by_batch[row.batch_id].append(row)
    result = []
    for key, (dataset, required) in RULES.items():
        candidates = [b for b in batches if b.dataset_type == dataset]
        if not candidates:
            result.append({"key": key, "status": "unavailable", "reason": f"No {dataset} data has been imported", "records": 0})
            continue
        present_rows = [r for b in candidates for r in rows_by_batch[b.id]]
        mapped_fields = set().union(*(set(b.column_map or {}) for b in candidates)) if candidates else set()
        missing = sorted(required - mapped_fields)
        if missing:
            status, reason = "partial", "Required mapped fields are missing: " + ", ".join(missing)
        elif not present_rows:
            status, reason = "blocked", "No valid source rows are available"
        else:
            missing_values = sum(1 for row in present_rows if any((row.normalized_values or {}).get(field) in (None, "") for field in required))
            if missing_values:
                status, reason = "partial", f"{missing_values} of {len(present_rows)} rows are missing one or more required values"
            else:
                status, reason = "available", "Required fields and valid records are present"
        if key == "fuel_efficiency":
            fuel_batches = [b for b in batches if b.dataset_type == "fuel"]
            fuel_rows = [r for b in fuel_batches for r in rows_by_batch[b.id]]
            if not fuel_batches:
                status, reason = "unavailable", "Fuel transactions have not been imported"
            elif not fuel_rows:
                status, reason = "blocked", "No valid fuel rows are available"
            elif status == "available":
                trip_ids = {
                    (r.normalized_values or {}).get("trip_id")
                    for r in present_rows
                    if (r.normalized_values or {}).get("trip_id")
                    and (r.normalized_values or {}).get("distance_km") is not None
                }
                trip_vehicles = {
                    (r.normalized_values or {}).get("vehicle_id")
                    for r in present_rows
                    if (r.normalized_values or {}).get("vehicle_id")
                    and (r.normalized_values or {}).get("distance_km") is not None
                }
                matched_fuel = sum(
                    1
                    for r in fuel_rows
                    if (
                        (r.normalized_values or {}).get("trip_id") in trip_ids
                        or (r.normalized_values or {}).get("vehicle_id") in trip_vehicles
                    )
                )
                if matched_fuel == 0:
                    status, reason = "partial", "Distance and fuel records exist, but vehicle/trip attribution is not yet reconciled"
                elif matched_fuel < len(fuel_rows):
                    status, reason = "partial", f"{matched_fuel} of {len(fuel_rows)} fuel records reconcile to trips or vehicles with distance"
                else:
                    status, reason = "available", "Distance and fuel records reconcile by trip or vehicle ID"
        result.append({"key": key, "status": status, "reason": reason, "records": len(present_rows)})
    trips = [b for b in batches if b.dataset_type == "trips"]
    expenses = [b for b in batches if b.dataset_type == "expenses"]
    if not trips or not expenses:
        missing_dataset = "trip revenue" if not trips else "attributable expenses"
        result.append({"key": "financial_contribution", "status": "unavailable", "reason": f"No {missing_dataset} data has been imported", "records": 0})
    else:
        trip_fields = set().union(*(set(b.column_map or {}) for b in trips))
        expense_fields = set().union(*(set(b.column_map or {}) for b in expenses))
        missing = []
        if "revenue_inr" not in trip_fields: missing.append("trip revenue_inr")
        if "trip_id" not in expense_fields: missing.append("expense trip_id attribution")
        if "amount_inr" not in expense_fields: missing.append("expense amount_inr")
        if "expense_id" not in expense_fields: missing.append("unique expense_id for duplicate protection")
        if missing:
            result.append({"key": "financial_contribution", "status": "partial", "reason": "Required fields are missing: " + ", ".join(missing), "records": 0})
        else:
            trip_data = [r.normalized_values or {} for b in trips for r in rows_by_batch[b.id]]
            expense_data = [r.normalized_values or {} for b in expenses for r in rows_by_batch[b.id]]
            trip_ids = {r.get("trip_id") for r in trip_data if r.get("trip_id")}
            matched = [r for r in expense_data if r.get("trip_id") in trip_ids]
            complete_revenue = all(r.get("revenue_inr") is not None for r in trip_data)
            complete_costs = all(r.get("expense_id") and r.get("amount_inr") is not None and r.get("trip_id") in trip_ids for r in expense_data)
            if not trip_data or not expense_data:
                status, reason = "blocked", "No valid revenue and expense rows are available"
            elif len(matched) != len(expense_data) or not complete_revenue or not complete_costs:
                status, reason = "partial", "Some revenue or expense rows are incomplete or cannot be attributed to an imported trip"
            else:
                status, reason = "available", "Revenue and trip-attributed expense records are present; excludes all costs not supplied"
            result.append({"key": "financial_contribution", "status": status, "reason": reason, "records": len(matched)})
    return result
