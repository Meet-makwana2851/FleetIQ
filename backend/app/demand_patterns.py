from collections import defaultdict
from datetime import date
from decimal import Decimal

from app.analytics import decimal_sum, record_value


WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _norm_reg(reg: str | None) -> str:
    return (reg or "").replace("-", "").replace(" ", "").upper()


def _trend_label(early_count: int, recent_count: int) -> tuple[str, float]:
    if early_count == 0 and recent_count > 0:
        return "growing", 100.0
    if early_count == 0 and recent_count == 0:
        return "stable", 0.0
    pct = round(((recent_count - early_count) / early_count) * 100.0, 1)
    if pct >= 15.0:
        return "growing", pct
    if pct <= -15.0:
        return "declining", pct
    return "stable", pct


def analyze_demand_patterns(trip_rows, vehicles, include_revenue: bool = True) -> dict:
    """Compute calendar heatmaps, busy/slow period summary, lane/shipper trends, and vehicle-type demand."""
    dated_trips = [t for t in trip_rows if getattr(t, "trip_date", None) is not None]
    if not dated_trips:
        return {
            "total_dated_trips": 0,
            "date_range": None,
            "by_day_of_month": [],
            "by_day_of_week": [],
            "by_week_of_month": [],
            "busy_slow_summary": "No dated trip records available yet to compute traffic and demand patterns.",
            "lane_trends": [],
            "shipper_trends": [],
            "vehicle_type_demand": [],
        }

    dates = [t.trip_date for t in dated_trips]
    min_d, max_d = min(dates), max(dates)
    midpoint = min_d + (max_d - min_d) / 2

    dom_buckets: dict[int, list] = defaultdict(list)
    dow_buckets: dict[int, list] = defaultdict(list)
    wom_buckets: dict[int, list] = defaultdict(list)
    lane_early: dict[str, int] = defaultdict(int)
    lane_recent: dict[str, int] = defaultdict(int)
    lane_all: dict[str, list] = defaultdict(list)
    shipper_months: dict[str, set[str]] = defaultdict(set)
    shipper_early: dict[str, int] = defaultdict(int)
    shipper_recent: dict[str, int] = defaultdict(int)
    shipper_all: dict[str, list] = defaultdict(list)

    veh_type_map = {_norm_reg(v.registration_number): (v.vehicle_type or "Unspecified") for v in vehicles}
    vtype_all: dict[str, list] = defaultdict(list)

    all_months = {d.strftime("%Y-%m") for d in dates}
    total_months = max(len(all_months), 1)

    for t in dated_trips:
        d: date = t.trip_date
        dom_buckets[d.day].append(t)
        dow_buckets[d.weekday()].append(t)
        wom = min((d.day - 1) // 7 + 1, 5)
        wom_buckets[wom].append(t)

        origin = getattr(t, "origin", None) or "Unknown"
        dest = getattr(t, "destination", None) or "Unknown"
        lane = f"{origin} -> {dest}"
        lane_all[lane].append(t)
        if d <= midpoint:
            lane_early[lane] += 1
        else:
            lane_recent[lane] += 1

        shipper = getattr(t, "customer_name", None) or getattr(t, "customer_id", None) or "Unspecified"
        shipper_all[shipper].append(t)
        shipper_months[shipper].add(d.strftime("%Y-%m"))
        if d <= midpoint:
            shipper_early[shipper] += 1
        else:
            shipper_recent[shipper] += 1

        vreg = _norm_reg(getattr(t, "vehicle_id", None))
        vtype = veh_type_map.get(vreg, "Unspecified")
        vtype_all[vtype].append(t)

    def _fsum(rows: list, field: str) -> Decimal:
        return decimal_sum(record_value(r, field) for r in rows) or Decimal("0")

    def _bucket_entry(key_name: str, key_val, rows: list) -> dict:
        entry = {
            key_name: key_val,
            "trips": len(rows),
            "distance_km": float(_fsum(rows, "distance_km")),
        }
        if include_revenue:
            entry["revenue_inr"] = float(_fsum(rows, "revenue_inr"))
        return entry

    by_dom = [_bucket_entry("day", day, dom_buckets[day]) for day in range(1, 32)]
    by_dow = [_bucket_entry("weekday", WEEKDAY_NAMES[idx], dow_buckets[idx]) for idx in range(7)]
    by_wom = [_bucket_entry("week", f"Week {w}", wom_buckets[w]) for w in range(1, 6)]

    # Plain-language busy/slow summary
    active_dom = [x for x in by_dom if x["trips"] > 0]
    summary_parts = []
    if len(active_dom) >= 3:
        sorted_dom = sorted(active_dom, key=lambda x: x["trips"], reverse=True)
        top_days = sorted([x["day"] for x in sorted_dom[:5]])
        low_days = sorted([x["day"] for x in sorted_dom[-5:]])
        summary_parts.append(
            f"Peak dispatch days of month: {', '.join(str(d) for d in top_days)}; slowest active days: {', '.join(str(d) for d in low_days)}."
        )
    active_dow = [x for x in by_dow if x["trips"] > 0]
    if active_dow:
        busiest_wd = max(active_dow, key=lambda x: x["trips"])
        slowest_wd = min(active_dow, key=lambda x: x["trips"])
        summary_parts.append(
            f"Busiest weekday is {busiest_wd['weekday']} ({busiest_wd['trips']} trips); quietest weekday is {slowest_wd['weekday']} ({slowest_wd['trips']} trips)."
        )
    busy_slow_summary = " ".join(summary_parts) if summary_parts else "Traffic is evenly distributed across observed dates."

    lane_trends = []
    for lane, rows in lane_all.items():
        trend, change_pct = _trend_label(lane_early[lane], lane_recent[lane])
        item = {
            "lane": lane,
            "trips": len(rows),
            "early_half_trips": lane_early[lane],
            "recent_half_trips": lane_recent[lane],
            "trend": trend,
            "change_pct": change_pct,
        }
        if include_revenue:
            item["revenue_inr"] = float(_fsum(rows, "revenue_inr"))
        lane_trends.append(item)
    lane_trends.sort(key=lambda x: x["trips"], reverse=True)

    shipper_trends = []
    for shipper, rows in shipper_all.items():
        e_cnt = shipper_early[shipper]
        r_cnt = shipper_recent[shipper]
        months_active = len(shipper_months[shipper])
        trend, change_pct = _trend_label(e_cnt, r_cnt)
        if r_cnt == 0 and e_cnt > 0:
            cadence = "dropping"
        elif trend == "declining":
            cadence = "dropping"
        elif total_months >= 2 and months_active >= max(2, int(total_months * 0.7)):
            cadence = "regular"
        else:
            cadence = "seasonal"
        item = {
            "shipper": shipper,
            "trips": len(rows),
            "months_active": months_active,
            "early_half_trips": e_cnt,
            "recent_half_trips": r_cnt,
            "cadence": cadence,
            "change_pct": change_pct,
        }
        if include_revenue:
            item["revenue_inr"] = float(_fsum(rows, "revenue_inr"))
        shipper_trends.append(item)
    shipper_trends.sort(key=lambda x: x["trips"], reverse=True)

    vehicle_type_demand = []
    for vtype, rows in vtype_all.items():
        item = {
            "vehicle_type": vtype,
            "trips": len(rows),
            "distance_km": float(_fsum(rows, "distance_km")),
        }
        if include_revenue:
            item["revenue_inr"] = float(_fsum(rows, "revenue_inr"))
        vehicle_type_demand.append(item)
    vehicle_type_demand.sort(key=lambda x: x["trips"], reverse=True)

    return {
        "total_dated_trips": len(dated_trips),
        "date_range": {"from": min_d.isoformat(), "to": max_d.isoformat()},
        "by_day_of_month": by_dom,
        "by_day_of_week": by_dow,
        "by_week_of_month": by_wom,
        "busy_slow_summary": busy_slow_summary,
        "lane_trends": lane_trends,
        "shipper_trends": shipper_trends,
        "vehicle_type_demand": vehicle_type_demand,
    }
