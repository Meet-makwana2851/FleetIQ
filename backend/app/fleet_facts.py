from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from app.extraction import normalize_indian_vehicle_reg
from app.models import (
    FactVehicleDaily,
    FuelTransaction,
    MaintenanceRecord,
    MasterCustomer,
    MasterDriver,
    MasterVehicle,
    TripRecord,
    VehicleStatusEvent,
)


def _to_decimal(val) -> Decimal:
    return Decimal(str(val)) if val is not None else Decimal("0")


def build_daily_vehicle_facts(trip_rows, fuel_rows, maintenance_rows) -> tuple[list[dict], list[dict]]:
    """Build status events and daily vehicle fact rows distinguishing occupied, idle, and maintenance."""
    per_vehicle_dates: dict[str, set[date]] = defaultdict(set)
    day_buckets: dict[tuple[str, date], dict] = {}
    events: list[dict] = []

    def bucket(reg: str, d: date) -> dict:
        per_vehicle_dates[reg].add(d)
        return day_buckets.setdefault(
            (reg, d),
            {
                "vehicle_reg": reg,
                "fact_date": d,
                "has_trip": False,
                "has_maint": False,
                "trip_count": 0,
                "distance_km": Decimal("0"),
                "revenue_inr": Decimal("0"),
                "fuel_litres": Decimal("0"),
                "maintenance_cost_inr": Decimal("0"),
            },
        )

    for t in trip_rows:
        reg = normalize_indian_vehicle_reg(getattr(t, "vehicle_id", None))
        d = getattr(t, "trip_date", None)
        if not reg or not d:
            continue
        b = bucket(reg, d)
        b["has_trip"] = True
        b["trip_count"] += 1
        b["distance_km"] += _to_decimal(getattr(t, "distance_km", None))
        b["revenue_inr"] += _to_decimal(getattr(t, "revenue_inr", None))
        events.append({"vehicle_reg": reg, "event_date": d, "status": "occupied", "source_type": "trip", "source_ref_id": getattr(t, "trip_id", None)})

    for f in fuel_rows:
        reg = normalize_indian_vehicle_reg(getattr(f, "vehicle_id", None))
        d = getattr(f, "fuel_date", None)
        if not reg or not d:
            continue
        b = bucket(reg, d)
        b["fuel_litres"] += _to_decimal(getattr(f, "litres", None))

    for m in maintenance_rows:
        reg = normalize_indian_vehicle_reg(getattr(m, "vehicle_id", None))
        d = getattr(m, "maintenance_date", None)
        if not reg or not d:
            continue
        b = bucket(reg, d)
        b["has_maint"] = True
        b["maintenance_cost_inr"] += _to_decimal(getattr(m, "amount_inr", None))
        events.append({"vehicle_reg": reg, "event_date": d, "status": "maintenance", "source_type": "maintenance", "source_ref_id": getattr(m, "maintenance_id", None)})

    facts: list[dict] = []
    for reg, dates in sorted(per_vehicle_dates.items()):
        cur = min(dates)
        end = max(dates)
        while cur <= end:
            b = day_buckets.get((reg, cur))
            if b is None:
                status = "idle"
                facts.append(
                    {
                        "vehicle_reg": reg,
                        "fact_date": cur,
                        "status": status,
                        "trip_count": 0,
                        "distance_km": Decimal("0"),
                        "revenue_inr": Decimal("0"),
                        "fuel_litres": Decimal("0"),
                        "maintenance_cost_inr": Decimal("0"),
                    }
                )
                events.append({"vehicle_reg": reg, "event_date": cur, "status": "idle", "source_type": "derived", "source_ref_id": None})
            else:
                status = "occupied" if b["has_trip"] else ("maintenance" if b["has_maint"] else "idle")
                facts.append(
                    {
                        "vehicle_reg": reg,
                        "fact_date": cur,
                        "status": status,
                        "trip_count": b["trip_count"],
                        "distance_km": b["distance_km"],
                        "revenue_inr": b["revenue_inr"],
                        "fuel_litres": b["fuel_litres"],
                        "maintenance_cost_inr": b["maintenance_cost_inr"],
                    }
                )
            cur += timedelta(days=1)

    return facts, events


def sync_master_and_facts(db: Session, tenant_id: UUID) -> dict:
    """Upsert master entities and rebuild daily vehicle status events + fact_vehicle_daily."""
    trips = list(db.scalars(select(TripRecord).where(TripRecord.tenant_id == tenant_id)))
    fuels = list(db.scalars(select(FuelTransaction).where(FuelTransaction.tenant_id == tenant_id)))
    maints = list(db.scalars(select(MaintenanceRecord).where(MaintenanceRecord.tenant_id == tenant_id)))

    existing_vehicles = {v.registration_number for v in db.scalars(select(MasterVehicle).where(MasterVehicle.tenant_id == tenant_id))}
    existing_drivers = {d.driver_code for d in db.scalars(select(MasterDriver).where(MasterDriver.tenant_id == tenant_id))}
    existing_customers = {c.customer_code for c in db.scalars(select(MasterCustomer).where(MasterCustomer.tenant_id == tenant_id))}

    for row in [*trips, *fuels, *maints]:
        reg = normalize_indian_vehicle_reg(getattr(row, "vehicle_id", None))
        if reg and reg not in existing_vehicles:
            db.add(MasterVehicle(tenant_id=tenant_id, registration_number=reg))
            existing_vehicles.add(reg)

    for t in trips:
        if t.driver_id and t.driver_id.strip() and t.driver_id.strip() not in existing_drivers:
            code = t.driver_id.strip()
            db.add(MasterDriver(tenant_id=tenant_id, driver_code=code, full_name=code))
            existing_drivers.add(code)
        if t.customer_id and t.customer_id.strip() and t.customer_id.strip() not in existing_customers:
            code = t.customer_id.strip()
            db.add(MasterCustomer(tenant_id=tenant_id, customer_code=code, name=code))
            existing_customers.add(code)

    facts, events = build_daily_vehicle_facts(trips, fuels, maints)
    db.execute(delete(VehicleStatusEvent).where(VehicleStatusEvent.tenant_id == tenant_id))
    db.execute(delete(FactVehicleDaily).where(FactVehicleDaily.tenant_id == tenant_id))
    for ev in events:
        db.add(VehicleStatusEvent(tenant_id=tenant_id, **ev))
    for f in facts:
        db.add(FactVehicleDaily(tenant_id=tenant_id, **f))
    db.flush()

    return {
        "vehicles": len(existing_vehicles),
        "drivers": len(existing_drivers),
        "customers": len(existing_customers),
        "fact_days": len(facts),
        "events": len(events),
    }


def summarize_fleet_utilization(facts, include_revenue: bool = True) -> dict:
    """Aggregate daily vehicle facts into fleet-level and per-vehicle utilization metrics."""
    by_vehicle: dict[str, dict] = {}
    totals = {"occupied": 0, "idle": 0, "maintenance": 0}

    for f in facts:
        reg = f.vehicle_reg
        bucket = by_vehicle.setdefault(
            reg,
            {
                "vehicle_reg": reg,
                "occupied_days": 0,
                "idle_days": 0,
                "maintenance_days": 0,
                "trips": 0,
                "distance_km": Decimal("0"),
                "revenue_inr": Decimal("0"),
                "fuel_litres": Decimal("0"),
                "maintenance_cost_inr": Decimal("0"),
            },
        )
        if f.status == "occupied":
            bucket["occupied_days"] += 1
            totals["occupied"] += 1
        elif f.status == "maintenance":
            bucket["maintenance_days"] += 1
            totals["maintenance"] += 1
        else:
            bucket["idle_days"] += 1
            totals["idle"] += 1
        bucket["trips"] += int(f.trip_count or 0)
        bucket["distance_km"] += _to_decimal(f.distance_km)
        bucket["revenue_inr"] += _to_decimal(f.revenue_inr)
        bucket["fuel_litres"] += _to_decimal(f.fuel_litres)
        bucket["maintenance_cost_inr"] += _to_decimal(f.maintenance_cost_inr)

    vehicles = []
    for item in by_vehicle.values():
        avail_days = item["occupied_days"] + item["idle_days"]
        util_pct = round((item["occupied_days"] / avail_days) * 100, 1) if avail_days > 0 else 0.0
        entry = {
            "vehicle_reg": item["vehicle_reg"],
            "occupied_days": item["occupied_days"],
            "idle_days": item["idle_days"],
            "maintenance_days": item["maintenance_days"],
            "utilization_pct": util_pct,
            "trips": item["trips"],
            "total_distance_km": str(item["distance_km"]),
            "fuel_litres": str(item["fuel_litres"]),
        }
        if include_revenue:
            entry["revenue_inr"] = str(item["revenue_inr"])
            entry["maintenance_cost_inr"] = str(item["maintenance_cost_inr"])
        vehicles.append(entry)

    vehicles.sort(key=lambda v: (-v["idle_days"], v["vehicle_reg"]))
    total_avail = totals["occupied"] + totals["idle"]
    fleet_util = round((totals["occupied"] / total_avail) * 100, 1) if total_avail > 0 else 0.0
    return {
        "vehicle_count": len(vehicles),
        "occupied_days": totals["occupied"],
        "idle_days": totals["idle"],
        "maintenance_days": totals["maintenance"],
        "fleet_utilization_pct": fleet_util,
        "vehicles": vehicles,
    }
