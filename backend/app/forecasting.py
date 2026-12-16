from collections import defaultdict
from decimal import Decimal
from app.analytics import decimal_sum, monthly_series, record_value
from app.fleet_facts import summarize_fleet_utilization


def _next_month(ym: str) -> str:
    year, month = int(ym[:4]), int(ym[5:7])
    return f"{year + 1}-01" if month == 12 else f"{year}-{month + 1:02d}"


def assess_data_sufficiency(trip_rows) -> dict:
    """Determine forecasting tier from observed monthly history and trip volume."""
    series = monthly_series(trip_rows, "trip_date", count_rows=True)
    months = len(series)
    total_trips = len(trip_rows)

    if months < 2 or total_trips < 10:
        return {
            "tier": "insufficient",
            "eligible": False,
            "observed_months": months,
            "total_trips": total_trips,
            "reason": "Need at least 2 observed months and 10 valid trips before generating forecasts",
        }
    if months < 6:
        return {
            "tier": "level_1_rules",
            "eligible": True,
            "observed_months": months,
            "total_trips": total_trips,
            "reason": f"Using Level 1 rolling baseline ({months} observed months; 6+ months unlock statistical smoothing)",
        }
    if months < 18:
        return {
            "tier": "level_2_statistical",
            "eligible": True,
            "observed_months": months,
            "total_trips": total_trips,
            "reason": f"Using Level 2 exponential smoothing ({months} observed months; 18+ months unlock trend-damped smoothing)",
        }
    return {
        "tier": "level_3_damped_trend",
        "eligible": True,
        "observed_months": months,
        "total_trips": total_trips,
        "reason": f"Using Level 3 trend-damped statistical smoothing ({months} observed months; gradient-boosted ML is not enabled in this build)",
    }


def _forecast_series(series: list[dict], tier: str) -> dict | None:
    if len(series) < 2:
        return None
    values = [Decimal(p["value"]) for p in series]
    target_period = _next_month(series[-1]["month"])

    if tier == "level_1_rules":
        window = values[-3:]
        pred = (sum(window) / Decimal(len(window))).quantize(Decimal("0.01"))
        spread = (max(window) - min(window)) / Decimal("2")
        method = "Rolling 3-month average"
    else:
        alpha = Decimal("0.5")
        smoothed = values[0]
        for v in values[1:]:
            smoothed = alpha * v + (Decimal("1") - alpha) * smoothed
        if tier == "level_3_damped_trend" and len(values) >= 6:
            recent_avg = sum(values[-3:]) / Decimal("3")
            prior_avg = sum(values[-6:-3]) / Decimal("3")
            damped_slope = (recent_avg - prior_avg) / Decimal("6")
            pred = max(Decimal("0"), smoothed + damped_slope).quantize(Decimal("0.01"))
            method = "Trend-damped exponential smoothing (statistical)"
        else:
            pred = smoothed.quantize(Decimal("0.01"))
            method = "Exponential smoothing (alpha=0.5)"
        diffs = [abs(v - pred) for v in values[-6:]]
        spread = (sum(diffs) / Decimal(len(diffs))) if diffs else Decimal("0")

    lower = max(Decimal("0"), (pred - spread)).quantize(Decimal("0.01"))
    upper = (pred + spread).quantize(Decimal("0.01"))

    backtest_mae = None
    if len(values) >= 3:
        holdout_pred = sum(values[:-1]) / Decimal(len(values) - 1)
        backtest_mae = str(abs(values[-1] - holdout_pred).quantize(Decimal("0.01")))

    return {
        "target_period": target_period,
        "predicted_value": str(pred),
        "lower_bound": str(lower),
        "upper_bound": str(upper),
        "method": method,
        "backtest_mae": backtest_mae,
        "data_points": len(values),
    }


def generate_forecasts(trip_rows, expense_rows, fact_rows, include_financial: bool = True) -> dict:
    """Generate sufficiency-gated demand, revenue/cost, and idle-vehicle forecasts."""
    sufficiency = assess_data_sufficiency(trip_rows)
    if not sufficiency["eligible"]:
        return {
            "sufficiency": sufficiency,
            "forecasts": [],
            "idle_risk": [],
            "lane_forecasts": [],
            "shipper_churn_risk": [],
            "capacity_outlook": None,
            "plain_language_insights": [],
        }

    tier = sufficiency["tier"]
    forecasts = []

    trip_series = monthly_series(trip_rows, "trip_date", count_rows=True)
    demand = _forecast_series(trip_series, tier)
    if demand:
        forecasts.append({"model_type": "demand_trips", "unit": "trips", "tier": tier, **demand})

    if include_financial:
        rev_series = monthly_series(trip_rows, "trip_date", "revenue_inr")
        exp_series = monthly_series(expense_rows, "expense_date", "amount_inr")
        rev_fc = _forecast_series(rev_series, tier)
        exp_fc = _forecast_series(exp_series, tier)
        if rev_fc:
            forecasts.append({"model_type": "revenue_inr", "unit": "INR", "tier": tier, **rev_fc})
        if exp_fc:
            forecasts.append({"model_type": "listed_expenses_inr", "unit": "INR", "tier": tier, **exp_fc})
        if rev_fc and exp_fc:
            contrib = (Decimal(rev_fc["predicted_value"]) - Decimal(exp_fc["predicted_value"])).quantize(Decimal("0.01"))
            forecasts.append(
                {
                    "model_type": "projected_contribution_inr",
                    "unit": "INR",
                    "tier": tier,
                    "target_period": rev_fc["target_period"],
                    "predicted_value": str(contrib),
                    "lower_bound": None,
                    "upper_bound": None,
                    "method": "Predicted revenue minus predicted listed expenses (excludes unrecorded fixed costs)",
                    "backtest_mae": None,
                    "data_points": min(rev_fc["data_points"], exp_fc["data_points"]),
                }
            )

    idle_risk = []
    if fact_rows:
        util = summarize_fleet_utilization(fact_rows, include_revenue=include_financial)
        for v in util["vehicles"]:
            avail = v["occupied_days"] + v["idle_days"]
            if avail == 0:
                continue
            idle_share = round((v["idle_days"] / avail) * 100, 1)
            if idle_share >= 25.0:
                idle_risk.append(
                    {
                        "vehicle_reg": v["vehicle_reg"],
                        "idle_days": v["idle_days"],
                        "occupied_days": v["occupied_days"],
                        "idle_share_pct": idle_share,
                        "risk_level": "high" if idle_share >= 50.0 else "medium",
                        "basis": "Historical occupied vs idle day share (rule-based)",
                    }
                )

    # Lane-wise demand forecasts (rolling baseline for lanes observed in >= 2 months)
    lane_monthly: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    shipper_dates: dict[str, list] = defaultdict(list)
    dated_trips = [t for t in trip_rows if getattr(t, "trip_date", None) is not None]
    max_trip_date = max((t.trip_date for t in dated_trips), default=None)
    min_trip_date = min((t.trip_date for t in dated_trips), default=None)
    midpoint = (min_trip_date + (max_trip_date - min_trip_date) / 2) if (min_trip_date and max_trip_date) else None

    for t in dated_trips:
        ym = t.trip_date.strftime("%Y-%m")
        origin = getattr(t, "origin", None) or "Unknown"
        dest = getattr(t, "destination", None) or "Unknown"
        lane_monthly[f"{origin} -> {dest}"][ym] += 1
        shipper = getattr(t, "customer_name", None) or getattr(t, "customer_id", None) or "Unspecified"
        shipper_dates[shipper].append(t.trip_date)

    lane_forecasts = []
    for lane, month_counts in lane_monthly.items():
        if len(month_counts) >= 2:
            ordered = sorted(month_counts.items())
            vals = [v for _, v in ordered]
            pred_trips = round(sum(vals[-3:]) / len(vals[-3:]), 1)
            lane_forecasts.append(
                {
                    "lane": lane,
                    "observed_months": len(ordered),
                    "last_month_trips": vals[-1],
                    "predicted_next_month_trips": pred_trips,
                    "target_period": _next_month(ordered[-1][0]),
                }
            )
    lane_forecasts.sort(key=lambda x: x["predicted_next_month_trips"], reverse=True)

    # Shipper churn risk (recency + frequency drop)
    shipper_churn_risk = []
    if max_trip_date and midpoint:
        for shipper, dates in shipper_dates.items():
            last_d = max(dates)
            days_inactive = (max_trip_date - last_d).days
            early = sum(1 for d in dates if d <= midpoint)
            recent = sum(1 for d in dates if d > midpoint)
            drop_pct = round(((recent - early) / early) * 100.0, 1) if early > 0 else 0.0
            if days_inactive >= 30 or (early >= 2 and recent == 0):
                risk = "high"
            elif days_inactive >= 15 or drop_pct <= -30.0:
                risk = "medium"
            else:
                risk = "low"
            shipper_churn_risk.append(
                {
                    "shipper": shipper,
                    "total_trips": len(dates),
                    "last_trip_date": last_d.isoformat(),
                    "days_since_last_trip": days_inactive,
                    "early_half_trips": early,
                    "recent_half_trips": recent,
                    "frequency_change_pct": drop_pct,
                    "risk_level": risk,
                    "basis": "Heuristic recency and trip-frequency delta",
                }
            )
        risk_rank = {"high": 0, "medium": 1, "low": 2}
        shipper_churn_risk.sort(key=lambda x: (risk_rank[x["risk_level"]], -x["days_since_last_trip"]))

    # Busy / idle capacity outlook + plain-language insights
    capacity_outlook = None
    plain_insights: list[str] = []
    if demand and trip_series:
        last_trips = float(trip_series[-1]["value"])
        pred_trips = float(demand["predicted_value"])
        delta_pct = round(((pred_trips - last_trips) / last_trips) * 100.0, 1) if last_trips > 0 else 0.0
        active_vehicles = len({getattr(t, "vehicle_id", None) for t in trip_rows if getattr(t, "vehicle_id", None)})
        expected_idle_vehicles = sum(1 for r in idle_risk if r["risk_level"] == "high")
        capacity_outlook = {
            "target_period": demand["target_period"],
            "predicted_trips": pred_trips,
            "last_month_trips": last_trips,
            "demand_change_pct": delta_pct,
            "active_vehicles": active_vehicles,
            "high_idle_risk_vehicles": expected_idle_vehicles,
            "outlook": "busy" if delta_pct >= 10 else ("slow" if delta_pct <= -10 else "balanced"),
        }
        plain_insights.append(
            f"Next period ({demand['target_period']}): projected {pred_trips:.0f} trips ({delta_pct:+.1f}% vs last observed month). {expected_idle_vehicles} vehicle(s) show high idle risk (>=50% idle days)."
        )
    high_churn = [s for s in shipper_churn_risk if s["risk_level"] == "high"]
    if high_churn:
        plain_insights.append(
            f"Shipper retention alert: {len(high_churn)} shipper(s) including {high_churn[0]['shipper']} have had no recent trips for {high_churn[0]['days_since_last_trip']}+ days."
        )

    return {
        "sufficiency": sufficiency,
        "forecasts": forecasts,
        "idle_risk": idle_risk,
        "lane_forecasts": lane_forecasts[:12],
        "shipper_churn_risk": shipper_churn_risk[:15],
        "capacity_outlook": capacity_outlook,
        "plain_language_insights": plain_insights,
    }


def simulate_what_if(
    trip_rows,
    expense_rows,
    action: str,
    truck_count: int = 1,
    lane_origin: str | None = None,
    lane_destination: str | None = None,
    include_financial: bool = True,
) -> dict:
    """Historical-pattern what-if simulation for adding trucks or dropping a lane (no bidding)."""
    def _fsum(rows, field: str) -> Decimal:
        return decimal_sum(record_value(r, field) for r in rows) or Decimal("0")

    series = monthly_series(trip_rows, "trip_date", count_rows=True)
    months = max(len(series), 1)
    total_trips = len(trip_rows)
    total_rev = _fsum(trip_rows, "revenue_inr")
    total_exp = _fsum(expense_rows, "amount_inr")
    active_vehicles = max(len({getattr(t, "vehicle_id", None) for t in trip_rows if getattr(t, "vehicle_id", None)}), 1)

    avg_monthly_trips = Decimal(total_trips) / Decimal(months)
    avg_monthly_rev = total_rev / Decimal(months)
    avg_monthly_exp = total_exp / Decimal(months)

    if action == "add_trucks":
        trips_per_truck = avg_monthly_trips / Decimal(active_vehicles)
        rev_per_truck = avg_monthly_rev / Decimal(active_vehicles)
        exp_per_truck = avg_monthly_exp / Decimal(active_vehicles)
        added_trips = (trips_per_truck * Decimal(truck_count)).quantize(Decimal("0.1"))
        added_rev = (rev_per_truck * Decimal(truck_count)).quantize(Decimal("0.01"))
        added_exp = (exp_per_truck * Decimal(truck_count)).quantize(Decimal("0.01"))
        result = {
            "action": "add_trucks",
            "truck_count": truck_count,
            "baseline_active_vehicles": active_vehicles,
            "baseline_monthly_trips": float(avg_monthly_trips.quantize(Decimal("0.1"))),
            "projected_monthly_trips": float((avg_monthly_trips + added_trips).quantize(Decimal("0.1"))),
            "assumptions": f"Scaled linearly from observed fleet average ({float(trips_per_truck.quantize(Decimal('0.1')))} trips/vehicle/month across {months} month(s)). Assumes matching load demand exists.",
        }
        if include_financial:
            result["baseline_monthly_revenue_inr"] = float(avg_monthly_rev.quantize(Decimal("0.01")))
            result["projected_monthly_revenue_inr"] = float((avg_monthly_rev + added_rev).quantize(Decimal("0.01")))
            result["projected_monthly_expense_inr"] = float((avg_monthly_exp + added_exp).quantize(Decimal("0.01")))
            result["projected_monthly_contribution_inr"] = float(((avg_monthly_rev + added_rev) - (avg_monthly_exp + added_exp)).quantize(Decimal("0.01")))
        return result

    # action == "drop_lane"
    o_target = (lane_origin or "").strip().lower()
    d_target = (lane_destination or "").strip().lower()
    matched = [
        t
        for t in trip_rows
        if (getattr(t, "origin", None) or "").strip().lower() == o_target
        and (getattr(t, "destination", None) or "").strip().lower() == d_target
    ]
    lane_trips_m = Decimal(len(matched)) / Decimal(months)
    lane_rev_m = _fsum(matched, "revenue_inr") / Decimal(months)
    lane_dist = _fsum(matched, "distance_km")
    total_dist = _fsum(trip_rows, "distance_km")
    exp_share = (lane_dist / total_dist) if total_dist > 0 else Decimal("0")
    lane_exp_m = avg_monthly_exp * exp_share

    result = {
        "action": "drop_lane",
        "lane": f"{lane_origin or '?'} -> {lane_destination or '?'}",
        "matched_historical_trips": len(matched),
        "baseline_monthly_trips": float(avg_monthly_trips.quantize(Decimal("0.1"))),
        "projected_monthly_trips": float(max(Decimal("0"), avg_monthly_trips - lane_trips_m).quantize(Decimal("0.1"))),
        "assumptions": f"Removes {len(matched)} historical trip(s) on this lane and pro-rates variable expenses by distance share ({float((exp_share * 100).quantize(Decimal('0.1')))}%).",
    }
    if include_financial:
        result["baseline_monthly_revenue_inr"] = float(avg_monthly_rev.quantize(Decimal("0.01")))
        result["projected_monthly_revenue_inr"] = float(max(Decimal("0"), avg_monthly_rev - lane_rev_m).quantize(Decimal("0.01")))
        result["projected_monthly_expense_inr"] = float(max(Decimal("0"), avg_monthly_exp - lane_exp_m).quantize(Decimal("0.01")))
        result["projected_monthly_contribution_inr"] = float(
            ((avg_monthly_rev - lane_rev_m) - (avg_monthly_exp - lane_exp_m)).quantize(Decimal("0.01"))
        )
    return result
