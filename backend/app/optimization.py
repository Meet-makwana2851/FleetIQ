from decimal import Decimal
from app.analytics import compute_fuel_efficiency, decimal_sum, record_value, summarize_maintenance, summarize_routes
from app.extraction import normalize_indian_vehicle_reg
from app.fleet_facts import summarize_fleet_utilization
from app.forecasting import generate_forecasts


def calculate_freight_quote(
    origin: str,
    destination: str,
    distance_km: Decimal,
    target_margin_pct: Decimal,
    trip_rows,
    fuel_rows,
    fuel_price_inr_per_l: Decimal | None = None,
    toll_and_driver_inr: Decimal = Decimal("0"),
    has_return_load: bool = False,
) -> dict:
    """Compute cost-floor minimum viable price and recommended freight quote."""
    eff = compute_fuel_efficiency(trip_rows, fuel_rows)
    km_per_litre = Decimal(eff["km_per_litre"]) if eff else Decimal("4.00")
    eff_source = "Reconciled company trip & fuel records" if eff else "Default baseline (4.00 km/L; no reconciled fuel data)"

    if fuel_price_inr_per_l is not None and fuel_price_inr_per_l > 0:
        fuel_price = fuel_price_inr_per_l
        price_source = "User-supplied fuel price"
    else:
        total_fuel_amt = decimal_sum(record_value(f, "amount_inr") for f in fuel_rows if record_value(f, "amount_inr") is not None)
        total_fuel_l = decimal_sum(record_value(f, "litres") for f in fuel_rows if record_value(f, "amount_inr") is not None)
        if total_fuel_amt and total_fuel_l and total_fuel_l > 0:
            fuel_price = (total_fuel_amt / total_fuel_l).quantize(Decimal("0.01"))
            price_source = "Average imported fuel purchase price"
        else:
            fuel_price = Decimal("95.00")
            price_source = "Standard diesel reference (₹95.00/L)"

    est_litres = (distance_km / km_per_litre).quantize(Decimal("0.01"))
    est_fuel_cost = (est_litres * fuel_price).quantize(Decimal("0.01"))
    maint_allowance = (distance_km * Decimal("3.50")).quantize(Decimal("0.01"))
    min_viable = (est_fuel_cost + toll_and_driver_inr + maint_allowance).quantize(Decimal("0.01"))

    margin_factor = Decimal("1") - (target_margin_pct / Decimal("100"))
    if margin_factor <= Decimal("0.05"):
        margin_factor = Decimal("0.05")
    recommended = (min_viable / margin_factor).quantize(Decimal("0.01"))
    if has_return_load:
        recommended = max(min_viable, (recommended * Decimal("0.92")).quantize(Decimal("0.01")))
    competitive = ((min_viable + recommended) / Decimal("2")).quantize(Decimal("0.01"))

    corridor_hist = None
    routes = summarize_routes(trip_rows, include_revenue=True)["routes"]
    for r in routes:
        if r["origin"].lower() == origin.strip().lower() and r["destination"].lower() == destination.strip().lower():
            if r.get("revenue_inr") and r["trips"] > 0:
                corridor_hist = str((Decimal(r["revenue_inr"]) / Decimal(r["trips"])).quantize(Decimal("0.01")))
            break

    return {
        "origin": origin.strip(),
        "destination": destination.strip(),
        "distance_km": str(distance_km),
        "minimum_viable_price_inr": str(min_viable),
        "competitive_quote_inr": str(competitive),
        "recommended_quote_inr": str(recommended),
        "expected_contribution_inr": str((recommended - min_viable).quantize(Decimal("0.01"))),
        "historical_avg_corridor_revenue_inr": corridor_hist,
        "cost_basis": {
            "km_per_litre": str(km_per_litre),
            "efficiency_source": eff_source,
            "fuel_price_inr_per_l": str(fuel_price),
            "fuel_price_source": price_source,
            "estimated_fuel_cost_inr": str(est_fuel_cost),
            "toll_and_driver_inr": str(toll_and_driver_inr),
            "maintenance_allowance_inr": str(maint_allowance),
            "return_load_discount_applied": has_return_load,
        },
    }


def generate_recommendations(trip_rows, fuel_rows, maint_rows, fact_rows, include_financial: bool = True) -> list[dict]:
    """Generate evidence-backed business recommendations from deterministic facts."""
    recs: list[dict] = []

    if fact_rows:
        util = summarize_fleet_utilization(fact_rows, include_revenue=include_financial)
        idle_sorted = [v for v in util["vehicles"] if v["idle_days"] > 0]
        if idle_sorted:
            top_idle = idle_sorted[0]
            est = None
            if include_financial and trip_rows:
                revs = [Decimal(str(record_value(t, "revenue_inr"))) for t in trip_rows if record_value(t, "revenue_inr") is not None]
                if revs:
                    est = str((sum(revs) / Decimal(len(revs)) * Decimal("0.65")).quantize(Decimal("0.01")))
            recs.append(
                {
                    "insight_type": "idle_vehicle",
                    "title": f"Reduce idle time on {top_idle['vehicle_reg']}",
                    "summary": f"{top_idle['vehicle_reg']} recorded {top_idle['idle_days']} idle day(s) vs {top_idle['occupied_days']} occupied day(s) ({top_idle['utilization_pct']}% utilization). Prioritize return or forward loads.",
                    "estimated_contribution_inr": est,
                    "evidence": {
                        "vehicle_reg": top_idle["vehicle_reg"],
                        "idle_days": top_idle["idle_days"],
                        "occupied_days": top_idle["occupied_days"],
                        "utilization_pct": top_idle["utilization_pct"],
                    },
                }
            )

    routes = summarize_routes(trip_rows, include_revenue=include_financial)["routes"]
    if routes:
        top_route = routes[0]
        recs.append(
            {
                "insight_type": "route_margin",
                "title": f"Top corridor: {top_route['origin']} → {top_route['destination']}",
                "summary": f"{top_route['trips']} trips ({top_route['total_distance_km']} km) on {top_route['origin']} → {top_route['destination']}. Lock in recurring contracts or backhaul pairing.",
                "estimated_contribution_inr": top_route.get("revenue_inr"),
                "evidence": top_route,
            }
        )

    if maint_rows and include_financial:
        maint = summarize_maintenance(maint_rows, include_cost=True)
        if maint["by_category"]:
            top_cat = max(maint["by_category"], key=lambda c: Decimal(c["total_cost_inr"] or "0"))
            recs.append(
                {
                    "insight_type": "maintenance_cost",
                    "title": f"Review {top_cat['category']} maintenance spend",
                    "summary": f"{top_cat['category']} accounts for ₹{top_cat['total_cost_inr']} across {top_cat['events']} event(s).",
                    "estimated_contribution_inr": None,
                    "evidence": top_cat,
                }
            )

    return recs


def answer_advisor_question(
    question: str,
    role: str,
    caps: dict,
    trip_rows,
    fuel_rows,
    expense_rows,
    maint_rows,
    fact_rows,
) -> dict:
    """Deterministic, capability-gated and RBAC-enforced analytics advisor."""
    q = question.strip().lower()
    is_viewer = role == "viewer"

    if any(w in q for w in ("revenue", "profit", "contribution", "expense", "cost", "spend", "finance", "margin")):
        if is_viewer:
            return {
                "intent": "financial_restricted",
                "answer": "Financial metrics (revenue, expenses, and contribution) are restricted for Viewer accounts.",
                "reporting_period": "All imported records",
                "source": "RBAC policy",
                "data": None,
            }
        if "maint" in q:
            cap = caps.get("maintenance_analytics", {})
            if cap.get("status") not in {"available", "partial"}:
                return {
                    "intent": "maintenance",
                    "answer": f"Maintenance analytics are unavailable: {cap.get('reason', 'maintenance records have not been uploaded.')}",
                    "reporting_period": "All imported records",
                    "source": "Capability registry",
                    "data": None,
                }
            m = summarize_maintenance(maint_rows, include_cost=True)
            return {
                "intent": "maintenance",
                "answer": f"You recorded {m['events']} maintenance events totaling ₹{m['total_cost_inr']}.",
                "reporting_period": "All imported records",
                "source": "Mapped maintenance records",
                "data": m,
            }
        if "fuel" in q:
            cap = caps.get("fuel_analytics", {})
            if cap.get("status") not in {"available", "partial"}:
                return {
                    "intent": "fuel",
                    "answer": f"Fuel analytics are unavailable: {cap.get('reason', 'fuel records have not been uploaded.')}",
                    "reporting_period": "All imported records",
                    "source": "Capability registry",
                    "data": None,
                }
            fuel_amt = decimal_sum(record_value(f, "amount_inr") for f in fuel_rows)
            fuel_l = decimal_sum(record_value(f, "litres") for f in fuel_rows)
            return {
                "intent": "fuel",
                "answer": f"Total fuel consumed is {fuel_l} L" + (f" with listed fuel spend of ₹{fuel_amt}." if fuel_amt is not None else "."),
                "reporting_period": "All imported records",
                "source": "Mapped fuel transactions",
                "data": {"litres": str(fuel_l), "amount_inr": str(fuel_amt) if fuel_amt is not None else None},
            }
        fin = caps.get("financial_contribution", {})
        if fin.get("status") != "available":
            return {
                "intent": "financial",
                "answer": f"Full financial contribution is unavailable: {fin.get('reason', 'required revenue and expense records are missing.')}",
                "reporting_period": "All imported records",
                "source": "Capability registry",
                "data": None,
            }
        rev = decimal_sum(record_value(t, "revenue_inr") for t in trip_rows)
        exp = decimal_sum(record_value(e, "amount_inr") for e in expense_rows)
        contrib = (rev - exp) if (rev is not None and exp is not None) else None
        return {
            "intent": "financial",
            "answer": f"Total mapped revenue is ₹{rev}, listed trip expenses are ₹{exp}, and contribution after listed costs is ₹{contrib} (excludes unrecorded fixed costs).",
            "reporting_period": "All imported records",
            "source": "Reconciled trip revenue & expense records",
            "data": {"revenue_inr": str(rev), "listed_expenses_inr": str(exp), "contribution_after_listed_costs_inr": str(contrib)},
        }

    if any(w in q for w in ("route", "corridor", "city", "origin", "destination")):
        cap = caps.get("route_analytics", {})
        if cap.get("status") not in {"available", "partial"}:
            return {
                "intent": "routes",
                "answer": f"Route analytics are unavailable: {cap.get('reason', 'origin/destination fields are missing.')}",
                "reporting_period": "All imported records",
                "source": "Capability registry",
                "data": None,
            }
        routes = summarize_routes(trip_rows, include_revenue=not is_viewer)["routes"]
        if not routes:
            return {"intent": "routes", "answer": "No valid route records are available.", "reporting_period": "All imported records", "source": "Mapped trip records", "data": None}
        top = routes[0]
        rev_note = f" and ₹{top['revenue_inr']} revenue" if top.get("revenue_inr") else ""
        return {
            "intent": "routes",
            "answer": f"Your busiest corridor is {top['origin']} → {top['destination']} with {top['trips']} trips ({top['total_distance_km']} km{rev_note}) across {len(routes)} distinct routes.",
            "reporting_period": "All imported records",
            "source": "Mapped trip records",
            "data": routes[:5],
        }

    if any(w in q for w in ("vehicle", "truck", "fleet", "idle", "utilization")):
        cap = caps.get("fleet_utilization", {})
        if cap.get("status") not in {"available", "partial"} or not fact_rows:
            return {
                "intent": "fleet",
                "answer": f"Fleet utilization is unavailable: {cap.get('reason', 'vehicle IDs and trip dates are required.')}",
                "reporting_period": "All imported records",
                "source": "Capability registry",
                "data": None,
            }
        util = summarize_fleet_utilization(fact_rows, include_revenue=not is_viewer)
        top_dist = max(util["vehicles"], key=lambda v: Decimal(v["total_distance_km"]))
        return {
            "intent": "fleet",
            "answer": f"Across {util['vehicle_count']} active vehicles, fleet utilization is {util['fleet_utilization_pct']}% ({util['occupied_days']} occupied days, {util['idle_days']} idle days, {util['maintenance_days']} maintenance days). Highest distance: {top_dist['vehicle_reg']} with {top_dist['total_distance_km']} km.",
            "reporting_period": "All imported records",
            "source": "fact_vehicle_daily",
            "data": util,
        }

    if any(w in q for w in ("fuel", "efficiency", "mileage", "km/l", "litre")):
        eff = compute_fuel_efficiency(trip_rows, fuel_rows)
        if not eff:
            return {
                "intent": "fuel_efficiency",
                "answer": "Fuel efficiency cannot be computed because trip distances and fuel transactions do not reconcile by trip_id or vehicle_id.",
                "reporting_period": "All imported records",
                "source": "Capability registry",
                "data": None,
            }
        return {
            "intent": "fuel_efficiency",
            "answer": f"Reconciled average fuel efficiency is {eff['km_per_litre']} km/L ({eff['reconciled_distance_km']} km over {eff['reconciled_litres']} L).",
            "reporting_period": "All imported records",
            "source": "Reconciled trip & fuel records",
            "data": eff,
        }

    if any(w in q for w in ("forecast", "predict", "next month", "demand")):
        fc = generate_forecasts(trip_rows, expense_rows, fact_rows, include_financial=not is_viewer)
        if not fc["sufficiency"]["eligible"]:
            return {
                "intent": "forecast",
                "answer": f"Forecasting is unavailable: {fc['sufficiency']['reason']}",
                "reporting_period": "All imported records",
                "source": "Data sufficiency check",
                "data": fc,
            }
        demand = next((x for x in fc["forecasts"] if x["model_type"] == "demand_trips"), None)
        return {
            "intent": "forecast",
            "answer": f"Forecasting tier: {fc['sufficiency']['tier']}. Projected trips for {demand['target_period']}: {demand['predicted_value']} (range {demand['lower_bound']}–{demand['upper_bound']})." if demand else fc["sufficiency"]["reason"],
            "reporting_period": "Observed monthly history",
            "source": "Forecasting engine",
            "data": fc,
        }

    if any(w in q for w in ("maint", "repair", "service")):
        cap = caps.get("maintenance_analytics", {})
        if cap.get("status") not in {"available", "partial"}:
            return {
                "intent": "maintenance",
                "answer": f"Maintenance analytics are unavailable: {cap.get('reason', 'maintenance records have not been uploaded.')}",
                "reporting_period": "All imported records",
                "source": "Capability registry",
                "data": None,
            }
        m = summarize_maintenance(maint_rows, include_cost=not is_viewer)
        return {
            "intent": "maintenance",
            "answer": f"You recorded {m['events']} maintenance events" + (f" totaling ₹{m['total_cost_inr']}." if m.get("total_cost_inr") else "."),
            "reporting_period": "All imported records",
            "source": "Mapped maintenance records",
            "data": m,
        }

    return {
        "intent": "help",
        "answer": "Ask me about fleet utilization, top routes, fuel efficiency, maintenance, financial contribution, or next-month demand forecasts. Every answer is computed from your verified tenant records.",
        "reporting_period": "All imported records",
        "source": "FleetIQ Advisor",
        "data": None,
    }


def _vehicle_states(trip_rows, fact_rows) -> dict[str, dict]:
    """Build each vehicle's latest destination and maintenance status."""
    states: dict[str, dict] = {}
    for t in trip_rows:
        reg = normalize_indian_vehicle_reg(record_value(t, "vehicle_id"))
        d = record_value(t, "trip_date")
        dest = record_value(t, "destination")
        if not reg:
            continue
        cur = states.setdefault(reg, {"vehicle_reg": reg, "last_date": None, "last_destination": None, "in_maintenance": False, "maintenance_dates": set()})
        if d and (cur["last_date"] is None or d >= cur["last_date"]):
            cur["last_date"] = d
            if dest:
                cur["last_destination"] = str(dest).strip()

    for f in fact_rows:
        reg = normalize_indian_vehicle_reg(getattr(f, "vehicle_reg", None))
        if not reg:
            continue
        cur = states.setdefault(reg, {"vehicle_reg": reg, "last_date": None, "last_destination": None, "in_maintenance": False, "maintenance_dates": set()})
        if getattr(f, "status", None) == "maintenance":
            cur["maintenance_dates"].add(getattr(f, "fact_date", None))
    return states


def match_backhaul_loads(trip_rows, fuel_rows, fact_rows, bookings) -> dict:
    """Match available vehicles to open bookings, prioritizing direct return loads with positive contribution."""
    states = _vehicle_states(trip_rows, fact_rows)
    open_bookings = [b for b in bookings if getattr(b, "status", "open") == "open"]
    matches = []
    skipped_unprofitable = 0

    for b in open_bookings:
        dist = Decimal(str(b.distance_km))
        offered = Decimal(str(b.offered_rate_inr))
        quote = calculate_freight_quote(b.origin, b.destination, dist, Decimal("0"), trip_rows, fuel_rows)
        est_cost = Decimal(quote["minimum_viable_price_inr"])
        contrib = (offered - est_cost).quantize(Decimal("0.01"))
        if contrib <= 0:
            skipped_unprofitable += 1
            continue

        for reg, st in states.items():
            if b.target_date in st["maintenance_dates"]:
                continue
            direct = bool(st["last_destination"] and st["last_destination"].lower() == b.origin.strip().lower())
            score = 100 if direct else 60
            matches.append(
                {
                    "booking_code": b.booking_code,
                    "customer_name": b.customer_name,
                    "origin": b.origin,
                    "destination": b.destination,
                    "distance_km": str(dist),
                    "target_date": str(b.target_date),
                    "vehicle_reg": reg,
                    "vehicle_last_location": st["last_destination"],
                    "match_type": "direct_backhaul" if direct else "forward_load",
                    "match_score": score,
                    "offered_rate_inr": str(offered),
                    "estimated_cost_inr": str(est_cost),
                    "incremental_contribution_inr": str(contrib),
                }
            )

    matches.sort(key=lambda m: (-m["match_score"], -Decimal(m["incremental_contribution_inr"]), m["booking_code"]))
    return {"matches": matches[:20], "skipped_unprofitable_bookings": skipped_unprofitable}


def allocate_vehicles_to_bookings(trip_rows, fuel_rows, fact_rows, bookings) -> dict:
    """Assign vehicles to open bookings to maximize total expected contribution."""
    states = _vehicle_states(trip_rows, fact_rows)
    open_bookings = [b for b in bookings if getattr(b, "status", "open") == "open"]

    candidates: list[dict] = []
    unassigned: list[dict] = []

    for b in open_bookings:
        dist = Decimal(str(b.distance_km))
        offered = Decimal(str(b.offered_rate_inr))
        quote = calculate_freight_quote(b.origin, b.destination, dist, Decimal("0"), trip_rows, fuel_rows)
        est_cost = Decimal(quote["minimum_viable_price_inr"])
        contrib = (offered - est_cost).quantize(Decimal("0.01"))
        if contrib <= 0:
            unassigned.append({"booking_code": b.booking_code, "origin": b.origin, "destination": b.destination, "reason": f"Unprofitable: offered ₹{offered} <= cost floor ₹{est_cost}"})
            continue
        eligible_vehs = [reg for reg, st in states.items() if b.target_date not in st["maintenance_dates"]]
        if not eligible_vehs:
            unassigned.append({"booking_code": b.booking_code, "origin": b.origin, "destination": b.destination, "reason": "No available vehicle (all in maintenance)"})
            continue
        candidates.append({"booking": b, "offered": offered, "est_cost": est_cost, "contrib": contrib, "eligible_vehs": eligible_vehs})

    # Greedy by highest contribution + direct backhaul bonus (1 vehicle -> at most 1 booking)
    candidates.sort(key=lambda c: (-c["contrib"], c["booking"].booking_code))
    used_vehicles: set[str] = set()
    assignments: list[dict] = []
    total_rev = Decimal("0")
    total_cost = Decimal("0")
    total_contrib = Decimal("0")

    for c in candidates:
        b = c["booking"]
        available = [reg for reg in c["eligible_vehs"] if reg not in used_vehicles]
        if not available:
            unassigned.append({"booking_code": b.booking_code, "origin": b.origin, "destination": b.destination, "reason": "All eligible vehicles already assigned to higher-contribution loads"})
            continue
        available.sort(key=lambda reg: (0 if (states[reg]["last_destination"] or "").lower() == b.origin.strip().lower() else 1, reg))
        chosen = available[0]
        used_vehicles.add(chosen)
        direct = (states[chosen]["last_destination"] or "").lower() == b.origin.strip().lower()
        assignments.append(
            {
                "booking_code": b.booking_code,
                "customer_name": b.customer_name,
                "origin": b.origin,
                "destination": b.destination,
                "target_date": str(b.target_date),
                "vehicle_reg": chosen,
                "match_type": "direct_backhaul" if direct else "forward_load",
                "offered_rate_inr": str(c["offered"]),
                "estimated_cost_inr": str(c["est_cost"]),
                "expected_contribution_inr": str(c["contrib"]),
            }
        )
        total_rev += c["offered"]
        total_cost += c["est_cost"]
        total_contrib += c["contrib"]

    return {
        "assignments": assignments,
        "unassigned_bookings": unassigned,
        "total_expected_revenue_inr": str(total_rev.quantize(Decimal("0.01"))),
        "total_estimated_cost_inr": str(total_cost.quantize(Decimal("0.01"))),
        "total_expected_contribution_inr": str(total_contrib.quantize(Decimal("0.01"))),
    }
