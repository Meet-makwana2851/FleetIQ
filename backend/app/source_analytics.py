"""Analytics over the typed FleetIQ source-entity tables."""

from decimal import Decimal

from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from app.models import ENTITY_TABLES, ImportBatch


def source_capabilities(db: Session, tenant_id, existing: list[dict]) -> list[dict]:
    batches = db.scalars(
        select(ImportBatch).where(
            ImportBatch.tenant_id == tenant_id,
            ImportBatch.status == "imported",
            ImportBatch.dataset_type.like("fleet_%"),
        )
    ).all()
    by_entity: dict[str, list[ImportBatch]] = {}
    for batch in batches:
        entity = batch.dataset_type.removeprefix("fleet_")
        by_entity.setdefault(entity, []).append(batch)

    capability_specs = {
        "trip_analytics": ("trips", {"dispatch_date", "actual_distance_miles"}),
        "route_analytics": ("routes", {"origin_city", "destination_city", "typical_distance_miles"}),
        "fuel_analytics": ("fuel_purchases", {"purchase_date", "gallons", "total_cost"}),
        "fuel_efficiency": ("trips", {"actual_distance_miles", "fuel_gallons_used"}),
        "maintenance_analytics": ("maintenance_records", {"maintenance_date", "total_cost"}),
        "delivery_performance": ("delivery_events", {"scheduled_datetime", "on_time_flag"}),
        "safety_analytics": ("safety_incidents", {"incident_id", "preventable_flag"}),
        "driver_performance": ("driver_monthly_metrics", {"driver_id", "month", "on_time_delivery_rate"}),
        "fleet_utilization": ("truck_utilization_metrics", {"truck_id", "month", "utilization_rate"}),
    }
    replacements = {}
    for key, (entity, required_fields) in capability_specs.items():
        candidates = by_entity.get(entity, [])
        if not candidates:
            continue
        mapped = set().union(*(set(batch.column_map or {}) for batch in candidates))
        missing = sorted(required_fields - mapped)
        valid_rows = sum(int((batch.profile.get("mapping_summary") or {}).get("valid_rows", 0)) for batch in candidates)
        invalid_rows = sum(int((batch.profile.get("mapping_summary") or {}).get("invalid_rows", 0)) for batch in candidates)
        if missing:
            status, reason = "partial", "Required source fields are missing: " + ", ".join(missing)
        elif valid_rows == 0:
            status, reason = "blocked", "No valid source rows are available"
        elif invalid_rows:
            status, reason = "partial", f"{invalid_rows} source rows failed validation"
        else:
            status, reason = "available", "Validated source records include the fields needed for this analysis"
        replacements[key] = {"key": key, "status": status, "reason": reason, "records": valid_rows}

    loads = by_entity.get("loads", [])
    fuel = by_entity.get("fuel_purchases", [])
    maintenance = by_entity.get("maintenance_records", [])
    if loads:
        load_rows = sum(int((batch.profile.get("mapping_summary") or {}).get("valid_rows", 0)) for batch in loads)
        mapped = set().union(*(set(batch.column_map or {}) for batch in loads))
        if "revenue" in mapped:
            replacements["financial_contribution"] = {
                "key": "financial_contribution",
                "status": "partial",
                "reason": "Load revenue and selected fuel or maintenance costs can be summarized, but costs are not fully allocated to loads and other operating costs are not supplied.",
                "records": load_rows,
            }

    merged = {item["key"]: item for item in existing}
    merged.update(replacements)
    return list(merged.values())


def _summary(db: Session, table, tenant_id, sums: tuple[str, ...] = (), averages: tuple[str, ...] = ()) -> dict:
    expressions = [func.count().label("row_count")]
    expressions.extend(func.sum(table.c[field]).label(f"sum_{field}") for field in sums)
    expressions.extend(func.avg(table.c[field]).label(f"avg_{field}") for field in averages)
    row = db.execute(select(*expressions).where(table.c.tenant_id == tenant_id)).one()
    return {key: value for key, value in row._mapping.items()}


def _monthly(db: Session, table, tenant_id, date_field: str, value_field: str | None = None, *, count_rows: bool = False) -> list[dict]:
    month = func.substring(cast(table.c[date_field], String), 1, 7).label("month")
    value = func.count() if count_rows else func.sum(table.c[value_field])
    rows = db.execute(
        select(month, value.label("value"))
        .where(table.c.tenant_id == tenant_id, table.c[date_field].is_not(None))
        .group_by(month)
        .order_by(month)
    ).all()
    return [{"month": month, "value": str(value or 0)} for month, value in rows if month and len(month) == 7]


def _metric(key: str, value, unit: str, definition: str, source: str, limitation: str | None = None) -> dict:
    return {
        "key": key,
        "value": str(value if value is not None else 0),
        "unit": unit,
        "definition": definition,
        "source": source,
        **({"limitation": limitation} if limitation else {}),
    }


def source_overview(db: Session, tenant_id, role: str) -> dict | None:
    batches = db.scalars(
        select(ImportBatch).where(
            ImportBatch.tenant_id == tenant_id,
            ImportBatch.status == "imported",
            ImportBatch.dataset_type.like("fleet_%"),
        )
    ).all()
    entities = {batch.dataset_type.removeprefix("fleet_") for batch in batches}
    if not entities:
        return None

    metrics: list[dict] = []
    trends: dict[str, list[dict]] = {}
    limitations: dict[str, str] = {}

    if "trips" in entities:
        table = ENTITY_TABLES["trips"]
        s = _summary(db, table, tenant_id, ("actual_distance_miles", "fuel_gallons_used"), ("average_mpg",))
        metrics.extend([
            _metric("total_trips", s["row_count"], "trips", "Count of validated trip records", "FleetIQ trips source table"),
            _metric("total_distance_miles", s["sum_actual_distance_miles"] or 0, "miles", "Sum of actual trip distance", "FleetIQ trips · actual_distance_miles"),
        ])
        if s["avg_average_mpg"] is not None:
            metrics.append(_metric("average_trip_mpg", s["avg_average_mpg"], "mpg", "Average reported miles per gallon across trips", "FleetIQ trips · average_mpg"))
        if s["sum_fuel_gallons_used"] is not None:
            metrics.append(_metric("trip_fuel_gallons", s["sum_fuel_gallons_used"], "gallons", "Fuel recorded as consumed on trips", "FleetIQ trips · fuel_gallons_used"))
            if s["sum_fuel_gallons_used"] and s["sum_actual_distance_miles"] is not None:
                mpg = Decimal(s["sum_actual_distance_miles"]) / Decimal(s["sum_fuel_gallons_used"])
                metrics.append(_metric("fleet_fuel_efficiency_mpg", mpg, "mpg", "Total actual trip miles divided by reported trip fuel gallons", "FleetIQ trips · distance and fuel used"))
        trends["trip_volume"] = _monthly(db, table, tenant_id, "dispatch_date", count_rows=True)
        limitations["trip_volume"] = "Trips without a dispatch date are omitted from the monthly chart."

    if "loads" in entities:
        table = ENTITY_TABLES["loads"]
        s = _summary(db, table, tenant_id, ("revenue", "weight_lbs"))
        note = "Currency is shown in the source units because the source schema does not specify a currency."
        metrics.append(_metric("load_revenue_source_units", s["sum_revenue"] or 0, "source currency", "Sum of revenue reported on loads", "FleetIQ loads · revenue", note))
        metrics.append(_metric("total_loads", s["row_count"], "loads", "Count of validated loads", "FleetIQ loads source table"))
        if s["sum_weight_lbs"] is not None:
            metrics.append(_metric("load_weight_lbs", s["sum_weight_lbs"], "lb", "Sum of reported load weights", "FleetIQ loads · weight_lbs"))
        trends["revenue"] = _monthly(db, table, tenant_id, "load_date", "revenue")
        limitations["revenue"] = "Loads without a load date are omitted. Currency follows the source values and was not converted."

    if "fuel_purchases" in entities:
        table = ENTITY_TABLES["fuel_purchases"]
        s = _summary(db, table, tenant_id, ("gallons", "total_cost", "price_per_gallon"))
        metrics.append(_metric("fuel_purchased_gallons", s["sum_gallons"] or 0, "gallons", "Total gallons purchased", "FleetIQ fuel purchases · gallons"))
        note = "Currency is shown in the source units because the source schema does not specify a currency."
        metrics.append(_metric("fuel_purchase_cost_source_units", s["sum_total_cost"] or 0, "source currency", "Sum of fuel purchase costs", "FleetIQ fuel purchases · total_cost", note))
        if s["sum_gallons"]:
            metrics.append(_metric("fuel_cost_per_gallon_source_units", Decimal(s["sum_total_cost"] or 0) / Decimal(s["sum_gallons"]), "source currency/gal", "Fuel purchase cost divided by gallons purchased", "FleetIQ fuel purchases · total_cost ÷ gallons", note))
        trends["fuel_purchases"] = _monthly(db, table, tenant_id, "purchase_date", "gallons")
        limitations["fuel_purchases"] = "Purchases without a purchase date are omitted; purchased fuel is distinct from fuel recorded as consumed on trips."

    if "maintenance_records" in entities:
        table = ENTITY_TABLES["maintenance_records"]
        s = _summary(db, table, tenant_id, ("total_cost", "downtime_hours"))
        note = "Currency is shown in the source units because the source schema does not specify a currency."
        metrics.extend([
            _metric("maintenance_events", s["row_count"], "events", "Count of validated maintenance records", "FleetIQ maintenance records source table"),
            _metric("maintenance_cost_source_units", s["sum_total_cost"] or 0, "source currency", "Sum of reported maintenance costs", "FleetIQ maintenance_records · total_cost", note),
        ])
        if s["sum_downtime_hours"] is not None:
            metrics.append(_metric("maintenance_downtime_hours", s["sum_downtime_hours"], "hours", "Sum of reported maintenance downtime", "FleetIQ maintenance_records · downtime_hours"))
        trends["maintenance_cost"] = _monthly(db, table, tenant_id, "maintenance_date", "total_cost")
        limitations["maintenance_cost"] = "Records without a maintenance date are omitted; currency follows source values and was not converted."

    if "delivery_events" in entities:
        table = ENTITY_TABLES["delivery_events"]
        s = _summary(db, table, tenant_id, ("detention_minutes",))
        event_counts = db.execute(
            select(
                func.count().filter(table.c.on_time_flag.is_not(None)).label("known"),
                func.count().filter(table.c.on_time_flag.is_(True)).label("on_time"),
                func.avg(table.c.detention_minutes).label("avg_detention"),
            ).where(table.c.tenant_id == tenant_id)
        ).one()._mapping
        if event_counts["known"]:
            rate = Decimal(event_counts["on_time"]) * 100 / Decimal(event_counts["known"])
            metrics.append(_metric("on_time_delivery_rate", rate, "%", "On-time events divided by events with a known on-time flag", "FleetIQ delivery events · on_time_flag"))
        if event_counts["avg_detention"] is not None:
            metrics.append(_metric("average_detention_minutes", event_counts["avg_detention"], "minutes", "Average reported detention per delivery event", "FleetIQ delivery events · detention_minutes"))
        trends["delivery_events"] = _monthly(db, table, tenant_id, "scheduled_datetime", count_rows=True)
        limitations["delivery_events"] = "Monthly event counts use scheduled timestamps; events without one are omitted."

    if "safety_incidents" in entities:
        table = ENTITY_TABLES["safety_incidents"]
        s = _summary(db, table, tenant_id, ("claim_amount",))
        counts = db.execute(select(
            func.count().filter(table.c.preventable_flag.is_not(None)).label("known"),
            func.count().filter(table.c.preventable_flag.is_(True)).label("preventable"),
        ).where(table.c.tenant_id == tenant_id)).one()._mapping
        metrics.append(_metric("safety_incidents", s["row_count"], "incidents", "Count of validated safety incident records", "FleetIQ safety incidents source table"))
        note = "Currency is shown in the source units because the source schema does not specify a currency."
        if s["sum_claim_amount"] is not None:
            metrics.append(_metric("incident_claim_amount_source_units", s["sum_claim_amount"], "source currency", "Sum of reported incident claim amounts", "FleetIQ safety incidents · claim_amount", note))
        if counts["known"]:
            rate = Decimal(counts["preventable"]) * 100 / Decimal(counts["known"])
            metrics.append(_metric("preventable_incident_rate", rate, "%", "Incidents marked preventable divided by incidents with a known flag", "FleetIQ safety incidents · preventable_flag"))

    if "truck_utilization_metrics" in entities:
        table = ENTITY_TABLES["truck_utilization_metrics"]
        s = _summary(db, table, tenant_id, ("total_miles", "total_revenue"), ("utilization_rate", "average_mpg"))
        metrics.append(_metric("average_utilization_ratio", s["avg_utilization_rate"] or 0, "ratio", "Average reported truck utilization ratio; retained as supplied", "FleetIQ truck utilization metrics · utilization_rate"))
        metrics.append(_metric("utilization_truck_months", s["row_count"], "truck-months", "Count of validated truck-month summaries", "FleetIQ truck utilization metrics source table"))
        if s["avg_average_mpg"] is not None:
            metrics.append(_metric("utilization_average_mpg", s["avg_average_mpg"], "mpg", "Average reported MPG across truck-month summaries", "FleetIQ truck utilization metrics · average_mpg"))

    if "driver_monthly_metrics" in entities:
        table = ENTITY_TABLES["driver_monthly_metrics"]
        s = _summary(db, table, tenant_id, ("total_miles", "total_revenue"), ("average_mpg", "on_time_delivery_rate"))
        metrics.append(_metric("driver_month_summaries", s["row_count"], "driver-months", "Count of validated driver-month summaries", "FleetIQ driver monthly metrics source table"))
        if s["avg_average_mpg"] is not None:
            metrics.append(_metric("driver_average_mpg", s["avg_average_mpg"], "mpg", "Average reported MPG across driver-month summaries", "FleetIQ driver monthly metrics · average_mpg"))
        if s["avg_on_time_delivery_rate"] is not None:
            metrics.append(_metric("driver_on_time_rate_source", s["avg_on_time_delivery_rate"], "source rate", "Average reported driver on-time delivery rate; retained as supplied", "FleetIQ driver monthly metrics · on_time_delivery_rate"))

    if "routes" in entities:
        table = ENTITY_TABLES["routes"]
        s = _summary(db, table, tenant_id, (), ("typical_distance_miles", "typical_transit_days"))
        metrics.append(_metric("route_count", s["row_count"], "routes", "Count of validated route definitions", "FleetIQ routes source table"))
        if s["avg_typical_distance_miles"] is not None:
            metrics.append(_metric("average_route_distance_miles", s["avg_typical_distance_miles"], "miles", "Average typical route distance", "FleetIQ routes · typical_distance_miles"))
        if s["avg_typical_transit_days"] is not None:
            metrics.append(_metric("average_route_transit_days", s["avg_typical_transit_days"], "days", "Average typical route transit time", "FleetIQ routes · typical_transit_days"))

    if role == "viewer":
        metrics = [m for m in metrics if not any(sensitive in m["key"] for sensitive in ("revenue", "cost", "claim_amount"))]
        trends.pop("revenue", None)
        trends.pop("maintenance_cost", None)

    return {
        "metrics": metrics,
        "trends": trends,
        "trend_limitations": limitations,
    }
