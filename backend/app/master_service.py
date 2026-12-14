from datetime import date, timedelta
from decimal import Decimal


def compute_master_alerts(vehicles, drivers, facts, maints, today: date | None = None) -> list[dict]:
    """Generate deterministic maintenance-risk and driver-license expiry alerts."""
    ref_day = today or date.today()
    alerts: list[dict] = []

    latest_maint_by_veh: dict[str, date] = {}
    for m in maints:
        reg = (getattr(m, "vehicle_id", None) or "").replace("-", "").replace(" ", "").upper()
        md = getattr(m, "maintenance_date", None)
        if reg and md and (reg not in latest_maint_by_veh or md > latest_maint_by_veh[reg]):
            latest_maint_by_veh[reg] = md

    dist_since_service: dict[str, Decimal] = {}
    for v in vehicles:
        last_d = getattr(v, "last_service_date", None) or latest_maint_by_veh.get(v.registration_number)
        dist = Decimal("0")
        for f in facts:
            if f.vehicle_reg == v.registration_number and (last_d is None or f.fact_date > last_d):
                dist += Decimal(str(f.distance_km or 0))
        dist_since_service[v.registration_number] = dist

        if last_d is not None:
            days_since = (ref_day - last_d).days
            if days_since >= 90 or dist >= Decimal("10000"):
                alerts.append(
                    {
                        "alert_type": "maintenance_due",
                        "severity": "high" if (days_since >= 120 or dist >= Decimal("15000")) else "medium",
                        "subject": v.registration_number,
                        "message": f"{v.registration_number}: {days_since} days and {dist} km since last recorded service ({last_d}).",
                    }
                )
        elif dist >= Decimal("8000"):
            alerts.append(
                {
                    "alert_type": "maintenance_missing_baseline",
                    "severity": "medium",
                    "subject": v.registration_number,
                    "message": f"{v.registration_number} has {dist} km recorded with no baseline service date.",
                }
            )

    soon = ref_day + timedelta(days=30)
    for v in vehicles:
        for field, label in (
            ("insurance_expiry", "Insurance"),
            ("fitness_expiry", "Fitness certificate"),
            ("permit_expiry", "Permit"),
            ("puc_expiry", "PUC"),
        ):
            exp = getattr(v, field, None)
            if exp is not None and exp <= soon:
                expired = exp < ref_day
                alerts.append(
                    {
                        "alert_type": f"vehicle_{field}",
                        "severity": "high" if expired else "medium",
                        "subject": v.registration_number,
                        "message": f"{v.registration_number} {label} {'expired on' if expired else 'expires on'} {exp}.",
                    }
                )

    for d in drivers:
        exp = getattr(d, "license_expiry", None)
        if exp is not None and exp <= soon:
            expired = exp < ref_day
            alerts.append(
                {
                    "alert_type": "driver_license_expiry",
                    "severity": "high" if expired else "medium",
                    "subject": d.full_name,
                    "message": f"Driver {d.full_name} license {'expired on' if expired else 'expires on'} {exp}.",
                }
            )

    return alerts
