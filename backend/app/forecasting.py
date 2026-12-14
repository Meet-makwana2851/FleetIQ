from decimal import Decimal
from app.analytics import monthly_series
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
            "reason": f"Using Level 2 exponential smoothing ({months} observed months; 18+ months unlock LightGBM)",
        }
    return {
        "tier": "level_3_ml",
        "eligible": True,
        "observed_months": months,
        "total_trips": total_trips,
        "reason": f"Eligible for Level 3 ML forecasting ({months} observed months)",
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
        pred = smoothed.quantize(Decimal("0.01"))
        diffs = [abs(v - pred) for v in values[-6:]]
        spread = (sum(diffs) / Decimal(len(diffs))) if diffs else Decimal("0")
        method = "Exponential smoothing (alpha=0.5)"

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
        return {"sufficiency": sufficiency, "forecasts": [], "idle_risk": []}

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
                    }
                )

    return {"sufficiency": sufficiency, "forecasts": forecasts, "idle_risk": idle_risk}
