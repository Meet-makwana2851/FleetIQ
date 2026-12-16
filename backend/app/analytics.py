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


def _median_decimal(values: list[Decimal]) -> Decimal:
    if not values:
        return Decimal("0")
    s = sorted(values)
    n = len(s)
    mid = n // 2
    if n % 2 == 1:
        return s[mid]
    return (s[mid - 1] + s[mid]) / Decimal("2")


def analyze_profitability_and_diagnostics(
    trip_rows,
    fuel_rows,
    expense_rows,
    maint_rows,
    fact_rows,
    vehicles,
    fixed_cost_per_idle_day: Decimal = Decimal("0"),
    include_financial: bool = True,
) -> dict:
    """Compute cost-per-km breakdown, lane/vehicle/shipper profitability, idle cost/patterns, and anomalies."""
    from collections import defaultdict
    from datetime import timedelta

    def _norm_reg(reg: str | None) -> str:
        return (reg or "").replace("-", "").replace(" ", "").upper()

    def _field_sum(rows, field: str) -> Decimal:
        return decimal_sum(record_value(r, field) for r in rows) or Decimal("0")

    total_distance = _field_sum(trip_rows, "distance_km")
    fuel_spend = _field_sum(fuel_rows, "amount_inr")
    listed_expenses = _field_sum(expense_rows, "amount_inr")
    maint_cost = _field_sum(maint_rows, "amount_inr")
    total_cost = fuel_spend + listed_expenses + maint_cost
    total_revenue = _field_sum(trip_rows, "revenue_inr")

    cost_per_km = None
    if include_financial and total_distance > 0:
        cost_per_km = {
            "total_distance_km": float(total_distance),
            "total_cost_inr": float(total_cost.quantize(Decimal("0.01"))),
            "cost_per_km_inr": float((total_cost / total_distance).quantize(Decimal("0.01"))),
            "fuel_per_km_inr": float((fuel_spend / total_distance).quantize(Decimal("0.01"))),
            "expenses_per_km_inr": float((listed_expenses / total_distance).quantize(Decimal("0.01"))),
            "maintenance_per_km_inr": float((maint_cost / total_distance).quantize(Decimal("0.01"))),
        }

    # Vehicle-level cost & revenue attribution
    trip_veh_map: dict[str, str] = {}
    for t in trip_rows:
        tid = str(record_value(t, "trip_id") or "").strip()
        vr = _norm_reg(record_value(t, "vehicle_id"))
        if tid and vr:
            trip_veh_map[tid] = vr

    veh_fuel = defaultdict(Decimal)
    veh_fuel_count = defaultdict(int)
    for f in fuel_rows:
        vr = _norm_reg(record_value(f, "vehicle_id"))
        if not vr:
            tid = str(record_value(f, "trip_id") or "").strip()
            vr = trip_veh_map.get(tid, "")
        amt = record_value(f, "amount_inr")
        if vr and amt is not None:
            veh_fuel[vr] += Decimal(str(amt))
            veh_fuel_count[vr] += 1

    veh_exp = defaultdict(Decimal)
    veh_exp_count = defaultdict(int)
    trip_exp = defaultdict(Decimal)
    for e in expense_rows:
        amt = record_value(e, "amount_inr")
        if amt is None:
            continue
        val = Decimal(str(amt))
        tid = str(record_value(e, "trip_id") or "").strip()
        vr = _norm_reg(record_value(e, "vehicle_id")) or trip_veh_map.get(tid, "")
        if tid:
            trip_exp[tid] += val
        if vr:
            veh_exp[vr] += val
            veh_exp_count[vr] += 1

    veh_maint = defaultdict(Decimal)
    veh_maint_count = defaultdict(int)
    for m in maint_rows:
        vr = _norm_reg(record_value(m, "vehicle_id"))
        amt = record_value(m, "amount_inr")
        if vr and amt is not None:
            veh_maint[vr] += Decimal(str(amt))
            veh_maint_count[vr] += 1

    # Fleet average cost/km fallback for trips/lanes without direct trip_id expense mapping
    fleet_cost_per_km = (total_cost / total_distance) if total_distance > 0 else Decimal("0")

    veh_stats = defaultdict(
        lambda: {
            "trips": 0,
            "eligible_rev_trips": 0,
            "missing_rev_trips": 0,
            "missing_dist_trips": 0,
            "distance_km": Decimal("0"),
            "revenue_inr": Decimal("0"),
        }
    )
    lane_stats = defaultdict(lambda: {"trips": 0, "distance_km": Decimal("0"), "revenue_inr": Decimal("0"), "direct_exp_inr": Decimal("0")})
    shipper_stats = defaultdict(lambda: {"trips": 0, "distance_km": Decimal("0"), "revenue_inr": Decimal("0"), "direct_exp_inr": Decimal("0")})

    for t in trip_rows:
        raw_dist = record_value(t, "distance_km")
        raw_rev = record_value(t, "revenue_inr")
        dist = Decimal(str(raw_dist)) if raw_dist is not None else Decimal("0")
        rev = Decimal(str(raw_rev)) if raw_rev is not None else Decimal("0")
        vr = _norm_reg(record_value(t, "vehicle_id"))
        origin = str(record_value(t, "origin") or "Unknown").strip()
        dest = str(record_value(t, "destination") or "Unknown").strip()
        lane = f"{origin} -> {dest}"
        shipper = str(record_value(t, "customer_name") or record_value(t, "customer_id") or "Unspecified").strip()
        tid = str(record_value(t, "trip_id") or "").strip()
        d_exp = trip_exp.get(tid, Decimal("0"))

        if vr:
            veh_stats[vr]["trips"] += 1
            if raw_rev is not None:
                veh_stats[vr]["eligible_rev_trips"] += 1
                veh_stats[vr]["revenue_inr"] += rev
            else:
                veh_stats[vr]["missing_rev_trips"] += 1
            if raw_dist is not None:
                veh_stats[vr]["distance_km"] += dist
            else:
                veh_stats[vr]["missing_dist_trips"] += 1
        lane_stats[lane]["trips"] += 1
        lane_stats[lane]["distance_km"] += dist
        lane_stats[lane]["revenue_inr"] += rev
        lane_stats[lane]["direct_exp_inr"] += d_exp

        shipper_stats[shipper]["trips"] += 1
        shipper_stats[shipper]["distance_km"] += dist
        shipper_stats[shipper]["revenue_inr"] += rev
        shipper_stats[shipper]["direct_exp_inr"] += d_exp

    vehicle_profitability = []
    lane_profitability = []
    shipper_profitability = []
    fixed_idle_configured = fixed_cost_per_idle_day > 0
    if include_financial:
        for vr, s in veh_stats.items():
            f_cost = veh_fuel[vr]
            e_cost = veh_exp[vr]
            m_cost = veh_maint[vr]
            cost = f_cost + e_cost + m_cost
            rev = s["revenue_inr"]
            dist = s["distance_km"]
            profit = rev - cost

            has_fuel = veh_fuel_count[vr] > 0
            has_exp = veh_exp_count[vr] > 0
            has_maint = veh_maint_count[vr] > 0

            notes = []
            if s["missing_rev_trips"] > 0:
                notes.append(f"{s['missing_rev_trips']} trip(s) missing revenue")
            if s["missing_dist_trips"] > 0:
                notes.append(f"{s['missing_dist_trips']} trip(s) missing distance")
            if not has_fuel:
                notes.append("No matched fuel records (missing data, not zero consumption)")
            if not has_exp:
                notes.append("No matched operational expense records")
            if not has_maint:
                notes.append("No matched maintenance records")
            if not fixed_idle_configured:
                notes.append("Fixed idle cost not configured")
            notes.append("Profit after recorded costs excludes depreciation, insurance, financing, and taxes")

            is_complete = (
                s["missing_rev_trips"] == 0
                and s["missing_dist_trips"] == 0
                and has_fuel
                and has_exp
                and has_maint
            )

            vehicle_profitability.append(
                {
                    "vehicle_reg": vr,
                    "trips": s["trips"],
                    "distance_km": float(dist),
                    "revenue_inr": float(rev.quantize(Decimal("0.01"))),
                    "fuel_cost_inr": float(f_cost.quantize(Decimal("0.01"))),
                    "expense_cost_inr": float(e_cost.quantize(Decimal("0.01"))),
                    "maintenance_cost_inr": float(m_cost.quantize(Decimal("0.01"))),
                    "recorded_cost_inr": float(cost.quantize(Decimal("0.01"))),
                    "profit_inr": float(profit.quantize(Decimal("0.01"))),
                    "profit_label": "Profit after recorded costs",
                    "cost_per_km_inr": float((cost / dist).quantize(Decimal("0.01"))) if dist > 0 else None,
                    "profit_per_km_inr": float((profit / dist).quantize(Decimal("0.01"))) if dist > 0 else None,
                    "profit_per_trip_inr": float((profit / Decimal(s["eligible_rev_trips"])).quantize(Decimal("0.01")))
                    if s["eligible_rev_trips"] > 0
                    else None,
                    "margin_pct": round(float((profit / rev) * Decimal("100")), 1) if rev > 0 else None,
                    "loss_making": profit < 0,
                    "data_quality": {
                        "total_trips": s["trips"],
                        "eligible_revenue_trips": s["eligible_rev_trips"],
                        "missing_revenue_trips": s["missing_rev_trips"],
                        "missing_distance_trips": s["missing_dist_trips"],
                        "fuel_records": veh_fuel_count[vr],
                        "expense_records": veh_exp_count[vr],
                        "maintenance_records": veh_maint_count[vr],
                        "has_fuel_records": has_fuel,
                        "has_expense_records": has_exp,
                        "has_maintenance_records": has_maint,
                        "fixed_idle_cost_configured": fixed_idle_configured,
                        "coverage_status": "complete" if is_complete else "partial",
                        "notes": notes,
                    },
                }
            )
        vehicle_profitability.sort(key=lambda x: x["profit_inr"])

        for lane, s in lane_stats.items():
            est_cost = s["direct_exp_inr"] if s["direct_exp_inr"] > 0 else (s["distance_km"] * fleet_cost_per_km)
            profit = s["revenue_inr"] - est_cost
            lane_profitability.append(
                {
                    "lane": lane,
                    "trips": s["trips"],
                    "distance_km": float(s["distance_km"]),
                    "revenue_inr": float(s["revenue_inr"].quantize(Decimal("0.01"))),
                    "estimated_cost_inr": float(est_cost.quantize(Decimal("0.01"))),
                    "profit_inr": float(profit.quantize(Decimal("0.01"))),
                    "loss_making": profit < 0,
                }
            )
        lane_profitability.sort(key=lambda x: x["profit_inr"])

        for shipper, s in shipper_stats.items():
            est_cost = s["direct_exp_inr"] if s["direct_exp_inr"] > 0 else (s["distance_km"] * fleet_cost_per_km)
            profit = s["revenue_inr"] - est_cost
            shipper_profitability.append(
                {
                    "shipper": shipper,
                    "trips": s["trips"],
                    "distance_km": float(s["distance_km"]),
                    "revenue_inr": float(s["revenue_inr"].quantize(Decimal("0.01"))),
                    "estimated_cost_inr": float(est_cost.quantize(Decimal("0.01"))),
                    "profit_inr": float(profit.quantize(Decimal("0.01"))),
                    "loss_making": profit < 0,
                }
            )
        shipper_profitability.sort(key=lambda x: x["profit_inr"])

    # Idle cost & idle pattern detection
    idle_days_total = sum(1 for f in fact_rows if getattr(f, "status", None) == "idle")
    occupied_days_total = sum(1 for f in fact_rows if getattr(f, "status", None) == "occupied")
    maint_days_total = sum(1 for f in fact_rows if getattr(f, "status", None) == "maintenance")
    idle_cost_inr = float((Decimal(idle_days_total) * fixed_cost_per_idle_day).quantize(Decimal("0.01"))) if include_financial else None

    # Pattern detection: consecutive idle stretches after a trip destination
    trips_by_veh_date: dict[str, dict] = defaultdict(dict)
    for t in trip_rows:
        td = getattr(t, "trip_date", None)
        vr = _norm_reg(getattr(t, "vehicle_id", None))
        dest = getattr(t, "destination", None)
        if td and vr and dest:
            trips_by_veh_date[vr][td] = str(dest).strip()

    facts_by_veh = defaultdict(list)
    for f in fact_rows:
        facts_by_veh[_norm_reg(f.vehicle_reg)].append(f)

    dest_idle_stretches: dict[tuple[str, str], list[int]] = defaultdict(list)
    for vr, flist in facts_by_veh.items():
        flist.sort(key=lambda x: x.fact_date)
        i = 0
        while i < len(flist):
            if flist[i].status == "idle":
                start_d = flist[i].fact_date
                j = i
                while j < len(flist) and flist[j].status == "idle":
                    j += 1
                stretch_len = j - i
                if stretch_len >= 2:
                    # Look up to 2 days back for a preceding trip destination
                    for back in range(1, 3):
                        prev_d = start_d - timedelta(days=back)
                        if prev_d in trips_by_veh_date[vr]:
                            dest_idle_stretches[(vr, trips_by_veh_date[vr][prev_d])].append(stretch_len)
                            break
                i = j
            else:
                i += 1

    idle_patterns = []
    for (vr, dest), stretches in dest_idle_stretches.items():
        avg_idle = round(sum(stretches) / len(stretches), 1)
        idle_patterns.append(
            {
                "vehicle_reg": vr,
                "after_destination": dest,
                "occurrences": len(stretches),
                "avg_idle_days": avg_idle,
                "summary": f"{vr} averaged {avg_idle} idle days after trips to {dest} ({len(stretches)} occurrence{'s' if len(stretches) != 1 else ''}).",
            }
        )
    idle_patterns.sort(key=lambda x: (-x["occurrences"], -x["avg_idle_days"]))

    # Abnormal expense / fuel anomalies (> 2x median)
    anomalies = []
    if include_financial:
        exp_amounts = [Decimal(str(record_value(e, "amount_inr"))) for e in expense_rows if record_value(e, "amount_inr") is not None]
        if len(exp_amounts) >= 4:
            med_exp = _median_decimal(exp_amounts)
            if med_exp > 0:
                threshold = med_exp * Decimal("2")
                for e in expense_rows:
                    amt = record_value(e, "amount_inr")
                    if amt is not None and Decimal(str(amt)) > threshold:
                        anomalies.append(
                            {
                                "type": "abnormal_expense",
                                "subject": str(record_value(e, "vehicle_id") or record_value(e, "expense_id") or "Expense"),
                                "category": str(record_value(e, "category") or "Expense"),
                                "amount_inr": float(Decimal(str(amt)).quantize(Decimal("0.01"))),
                                "median_inr": float(med_exp.quantize(Decimal("0.01"))),
                                "message": f"Expense of ₹{Decimal(str(amt)):,.0f} ({record_value(e, 'category') or 'General'}) exceeds 2x fleet median (₹{med_exp:,.0f}).",
                            }
                        )

        fuel_amounts = [Decimal(str(record_value(f, "amount_inr"))) for f in fuel_rows if record_value(f, "amount_inr") is not None]
        if len(fuel_amounts) >= 4:
            med_fuel = _median_decimal(fuel_amounts)
            if med_fuel > 0:
                threshold = med_fuel * Decimal("2")
                for f in fuel_rows:
                    amt = record_value(f, "amount_inr")
                    if amt is not None and Decimal(str(amt)) > threshold:
                        anomalies.append(
                            {
                                "type": "abnormal_fuel_spend",
                                "subject": str(record_value(f, "vehicle_id") or record_value(f, "fuel_id") or "Fuel"),
                                "category": "Fuel",
                                "amount_inr": float(Decimal(str(amt)).quantize(Decimal("0.01"))),
                                "median_inr": float(med_fuel.quantize(Decimal("0.01"))),
                                "message": f"Fuel fill of ₹{Decimal(str(amt)):,.0f} on {record_value(f, 'vehicle_id') or 'vehicle'} exceeds 2x median (₹{med_fuel:,.0f}).",
                            }
                        )
    anomalies.sort(key=lambda x: x["amount_inr"], reverse=True)

    return {
        "cost_per_km": cost_per_km,
        "idle_summary": {
            "idle_days": idle_days_total,
            "occupied_days": occupied_days_total,
            "maintenance_days": maint_days_total,
            "fixed_cost_per_idle_day_inr": float(fixed_cost_per_idle_day) if include_financial else None,
            "estimated_idle_cost_inr": idle_cost_inr,
            "note": None if fixed_cost_per_idle_day > 0 else "Configure fixed_cost_per_idle_day_inr in Settings to quantify rupee idle cost.",
        },
        "idle_patterns": idle_patterns[:15],
        "vehicle_profitability": vehicle_profitability,
        "lane_profitability": lane_profitability,
        "shipper_profitability": shipper_profitability,
        "loss_making_summary": {
            "vehicles": sum(1 for v in vehicle_profitability if v["loss_making"]),
            "lanes": sum(1 for l in lane_profitability if l["loss_making"]),
            "shippers": sum(1 for s in shipper_profitability if s["loss_making"]),
        }
        if include_financial
        else None,
        "anomalies": anomalies[:20],
    }
