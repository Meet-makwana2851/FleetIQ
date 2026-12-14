from collections import defaultdict
from decimal import Decimal, InvalidOperation


def record_value(row, field: str):
    """Read a field from either a SourceRow-like object or an ORM record."""
    if hasattr(row, "normalized_values"):
        return (row.normalized_values or {}).get(field)
    return getattr(row, field, None)


def decimal_sum(values) -> Decimal | None:
    """Sum finite numeric values as Decimal, returning None if no values exist."""
    parsed = []
    for value in values:
        if value is not None:
            try:
                parsed.append(Decimal(str(value)))
            except InvalidOperation:
                continue
    return sum(parsed, Decimal("0")) if parsed else None


def monthly_series(rows, date_field: str, value_field: str | None = None, count_rows: bool = False) -> list[dict]:
    """Aggregate rows into YYYY-MM buckets using Decimal arithmetic."""
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for row in rows:
        raw_date = record_value(row, date_field)
        if not raw_date:
            continue
        month = str(raw_date)[:7]
        if len(month) != 7 or month[4] != "-":
            continue
        if count_rows:
            totals[month] += Decimal("1")
        elif value_field and record_value(row, value_field) is not None:
            try:
                totals[month] += Decimal(str(record_value(row, value_field)))
            except InvalidOperation:
                continue
    return [{"month": month, "value": str(totals[month])} for month in sorted(totals)]


def summarize_routes(trip_rows, include_revenue: bool = True) -> dict:
    """Aggregate canonical trip records by (origin, destination) corridor."""
    buckets: dict[tuple[str, str], dict] = {}
    omitted = 0
    for row in trip_rows:
        origin = record_value(row, "origin")
        destination = record_value(row, "destination")
        if not origin or not destination:
            omitted += 1
            continue
        key = (str(origin).strip(), str(destination).strip())
        if not key[0] or not key[1]:
            omitted += 1
            continue
        bucket = buckets.setdefault(
            key,
            {"origin": key[0], "destination": key[1], "trips": 0, "distance": Decimal("0"), "has_distance": False, "revenue": Decimal("0"), "has_revenue": False},
        )
        bucket["trips"] += 1
        dist = record_value(row, "distance_km")
        if dist is not None:
            try:
                bucket["distance"] += Decimal(str(dist))
                bucket["has_distance"] = True
            except InvalidOperation:
                pass
        if include_revenue:
            rev = record_value(row, "revenue_inr")
            if rev is not None:
                try:
                    bucket["revenue"] += Decimal(str(rev))
                    bucket["has_revenue"] = True
                except InvalidOperation:
                    pass

    routes = []
    for item in buckets.values():
        entry = {
            "origin": item["origin"],
            "destination": item["destination"],
            "trips": item["trips"],
            "total_distance_km": str(item["distance"]) if item["has_distance"] else None,
        }
        if include_revenue:
            entry["revenue_inr"] = str(item["revenue"]) if item["has_revenue"] else None
        routes.append(entry)

    routes.sort(key=lambda r: (-r["trips"], r["origin"], r["destination"]))
    return {"route_count": len(routes), "omitted_rows": omitted, "routes": routes}


def summarize_maintenance(maintenance_rows, include_cost: bool = True) -> dict:
    """Aggregate canonical maintenance records by category and month."""
    by_cat: dict[str, dict] = {}
    total_cost = Decimal("0")
    has_cost = False
    for row in maintenance_rows:
        cat = str(record_value(row, "category") or "Uncategorized").strip() or "Uncategorized"
        bucket = by_cat.setdefault(cat, {"category": cat, "events": 0, "cost": Decimal("0"), "has_cost": False})
        bucket["events"] += 1
        if include_cost:
            amt = record_value(row, "amount_inr")
            if amt is not None:
                try:
                    val = Decimal(str(amt))
                    bucket["cost"] += val
                    bucket["has_cost"] = True
                    total_cost += val
                    has_cost = True
                except InvalidOperation:
                    pass

    categories = []
    for item in by_cat.values():
        entry = {"category": item["category"], "events": item["events"]}
        if include_cost:
            entry["total_cost_inr"] = str(item["cost"]) if item["has_cost"] else None
        categories.append(entry)
    categories.sort(key=lambda c: (-c["events"], c["category"]))

    return {
        "events": len(maintenance_rows),
        "total_cost_inr": str(total_cost) if (include_cost and has_cost) else None,
        "by_category": categories,
        "monthly_events": monthly_series(maintenance_rows, "maintenance_date", count_rows=True),
        "monthly_cost": monthly_series(maintenance_rows, "maintenance_date", "amount_inr") if include_cost else [],
    }


def compute_fuel_efficiency(trip_rows, fuel_rows) -> dict | None:
    """Compute km/L only over trips/vehicles where both distance and fuel are present."""
    trip_ids_with_dist = set()
    vehicles_with_dist = set()
    for row in trip_rows:
        dist = record_value(row, "distance_km")
        if dist is None:
            continue
        tid = record_value(row, "trip_id")
        vid = record_value(row, "vehicle_id")
        if tid:
            trip_ids_with_dist.add(str(tid))
        if vid:
            vehicles_with_dist.add(str(vid))

    matched_fuel = [
        row
        for row in fuel_rows
        if (record_value(row, "trip_id") and str(record_value(row, "trip_id")) in trip_ids_with_dist)
        or (record_value(row, "vehicle_id") and str(record_value(row, "vehicle_id")) in vehicles_with_dist)
    ]
    if not matched_fuel:
        return None

    matched_trip_ids = {str(record_value(r, "trip_id")) for r in matched_fuel if record_value(r, "trip_id")}
    matched_vehicles = {str(record_value(r, "vehicle_id")) for r in matched_fuel if record_value(r, "vehicle_id")}

    reconciled_trips = [
        row
        for row in trip_rows
        if (record_value(row, "trip_id") and str(record_value(row, "trip_id")) in matched_trip_ids)
        or (record_value(row, "vehicle_id") and str(record_value(row, "vehicle_id")) in matched_vehicles)
    ]
    reconciled_dist = decimal_sum(record_value(r, "distance_km") for r in reconciled_trips)
    reconciled_litres = decimal_sum(record_value(r, "litres") for r in matched_fuel)
    if not reconciled_dist or not reconciled_litres or reconciled_litres <= 0:
        return None

    efficiency = (reconciled_dist / reconciled_litres).quantize(Decimal("0.01"))
    return {
        "km_per_litre": str(efficiency),
        "reconciled_distance_km": str(reconciled_dist),
        "reconciled_litres": str(reconciled_litres),
        "matched_fuel_rows": len(matched_fuel),
        "total_fuel_rows": len(fuel_rows),
    }


def compute_fuel_cost_per_litre(fuel_rows) -> dict | None:
    """Compute weighted average fuel cost per litre over rows with both amount_inr and litres."""
    total_cost = Decimal("0")
    total_litres = Decimal("0")
    matched = 0
    for row in fuel_rows:
        amt = record_value(row, "amount_inr")
        litres = record_value(row, "litres")
        if amt is None or litres is None:
            continue
        try:
            a = Decimal(str(amt))
            l = Decimal(str(litres))
        except InvalidOperation:
            continue
        if l <= 0:
            continue
        total_cost += a
        total_litres += l
        matched += 1
    if matched == 0 or total_litres <= 0:
        return None
    return {
        "cost_per_litre_inr": str((total_cost / total_litres).quantize(Decimal("0.01"))),
        "total_fuel_spend_inr": str(total_cost.quantize(Decimal("0.01"))),
        "matched_rows": matched,
    }


def summarize_customers(trip_rows, include_revenue: bool = True) -> dict:
    """Aggregate canonical trip records by customer_id."""
    buckets: dict[str, dict] = {}
    omitted = 0
    total_revenue = Decimal("0")
    for row in trip_rows:
        cust = record_value(row, "customer_id")
        if not cust or not str(cust).strip():
            omitted += 1
            continue
        key = str(cust).strip()
        bucket = buckets.setdefault(
            key,
            {"customer_id": key, "trips": 0, "distance": Decimal("0"), "has_distance": False, "revenue": Decimal("0"), "has_revenue": False, "routes": set()},
        )
        bucket["trips"] += 1
        origin = record_value(row, "origin")
        dest = record_value(row, "destination")
        if origin and dest:
            bucket["routes"].add((str(origin).strip(), str(dest).strip()))
        dist = record_value(row, "distance_km")
        if dist is not None:
            try:
                bucket["distance"] += Decimal(str(dist))
                bucket["has_distance"] = True
            except InvalidOperation:
                pass
        if include_revenue:
            rev = record_value(row, "revenue_inr")
            if rev is not None:
                try:
                    val = Decimal(str(rev))
                    bucket["revenue"] += val
                    bucket["has_revenue"] = True
                    total_revenue += val
                except InvalidOperation:
                    pass

    customers = []
    for item in buckets.values():
        entry = {
            "customer_id": item["customer_id"],
            "trips": item["trips"],
            "routes_served": len(item["routes"]),
            "total_distance_km": str(item["distance"]) if item["has_distance"] else None,
        }
        if include_revenue:
            entry["revenue_inr"] = str(item["revenue"]) if item["has_revenue"] else None
            entry["revenue_share_pct"] = round(float((item["revenue"] / total_revenue) * 100), 1) if (total_revenue > 0 and item["has_revenue"]) else 0.0
        customers.append(entry)

    customers.sort(key=lambda c: (-Decimal(c.get("revenue_inr") or "0"), -c["trips"], c["customer_id"]))
    return {"customer_count": len(customers), "omitted_rows": omitted, "customers": customers}


def summarize_drivers(trip_rows, include_revenue: bool = True) -> dict:
    """Aggregate canonical trip records by driver_id."""
    buckets: dict[str, dict] = {}
    omitted = 0
    for row in trip_rows:
        drv = record_value(row, "driver_id")
        if not drv or not str(drv).strip():
            omitted += 1
            continue
        key = str(drv).strip()
        bucket = buckets.setdefault(
            key,
            {"driver_id": key, "trips": 0, "distance": Decimal("0"), "dist_count": 0, "revenue": Decimal("0"), "has_revenue": False, "vehicles": set()},
        )
        bucket["trips"] += 1
        veh = record_value(row, "vehicle_id")
        if veh and str(veh).strip():
            bucket["vehicles"].add(str(veh).strip())
        dist = record_value(row, "distance_km")
        if dist is not None:
            try:
                bucket["distance"] += Decimal(str(dist))
                bucket["dist_count"] += 1
            except InvalidOperation:
                pass
        if include_revenue:
            rev = record_value(row, "revenue_inr")
            if rev is not None:
                try:
                    bucket["revenue"] += Decimal(str(rev))
                    bucket["has_revenue"] = True
                except InvalidOperation:
                    pass

    drivers = []
    for item in buckets.values():
        avg_dist = str((item["distance"] / Decimal(item["dist_count"])).quantize(Decimal("0.1"))) if item["dist_count"] > 0 else None
        entry = {
            "driver_id": item["driver_id"],
            "trips": item["trips"],
            "vehicles_driven": len(item["vehicles"]),
            "total_distance_km": str(item["distance"]) if item["dist_count"] > 0 else None,
            "avg_distance_km": avg_dist,
        }
        if include_revenue:
            entry["revenue_inr"] = str(item["revenue"]) if item["has_revenue"] else None
        drivers.append(entry)

    drivers.sort(key=lambda d: (-d["trips"], d["driver_id"]))
    return {"driver_count": len(drivers), "omitted_rows": omitted, "drivers": drivers}
