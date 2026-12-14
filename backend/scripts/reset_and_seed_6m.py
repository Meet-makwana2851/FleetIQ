"""Reset Clone Transport Pvt Ltd data and seed 6 months (Jul-Dec 2026) via the real FleetIQ pipeline."""

import csv
from datetime import date, timedelta
from decimal import Decimal
import random
from pathlib import Path
import httpx
import psycopg

DB_DSN = "postgresql://fleetiq:fleetiq@127.0.0.1:5433/fleetiq"
API_URL = "http://localhost:8000"
DEMO_EMAIL = "demo.clone@fleetiq.in"
DEMO_PASS = "CloneDemo@2026Secure!"
SEED_DIR = Path("/tmp/fleetiq_seed_6m")
SEED_DIR.mkdir(parents=True, exist_ok=True)


def clear_tenant_data(tid: str) -> None:
    tables_in_order = [
        "import_approvals",
        "processing_jobs",
        "trips",
        "fuel_transactions",
        "expenses",
        "maintenance_records",
        "source_rows",
        "import_batches",
        "fact_vehicle_daily",
        "vehicle_status_events",
        "master_vehicles",
        "master_drivers",
        "master_customers",
        "booking_requests",
        "optimization_runs",
        "ml_predictions",
        "intelligence_recommendations",
        "capabilities",
        "audit_events",
    ]
    with psycopg.connect(DB_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT set_config('app.tenant_id', %s, true);", (tid,))
            for tbl in tables_in_order:
                cur.execute(f"DELETE FROM {tbl} WHERE tenant_id = %s;", (tid,))
        conn.commit()


def generate_csvs() -> dict[str, Path]:
    rng = random.Random(20261214)

    vehicles = [
        ("MH12TR1001", "32ft MXL"),
        ("MH14KL2040", "20ft Container"),
        ("GJ01AB5521", "Trailer 40ft"),
        ("KA03MN7789", "32ft MXL"),
        ("DL01GC4410", "20ft Container"),
        ("TN09PQ8832", "Trailer 40ft"),
    ]
    drivers = ["DRV-101", "DRV-102", "DRV-103", "DRV-104", "DRV-105", "DRV-106", "DRV-107"]

    # (origin, destination, dist_km, base_rev_inr, base_exp_inr)
    lanes = [
        ("Pune", "Mumbai", 155, 16500, 2200),          # growing, profitable
        ("Ahmedabad", "Mumbai", 530, 44000, 5800),     # growing, profitable
        ("Pune", "Chennai", 1180, 78000, 11500),       # MH14KL2040 idle-after-Chennai pattern
        ("Bengaluru", "Chennai", 350, 29000, 4200),    # stable
        ("Chennai", "Hyderabad", 630, 48000, 6500),    # stable
        ("Delhi", "Jaipur", 280, 14500, 6200),         # declining & loss-making after fuel+maint
    ]

    trips_rows = []
    fuel_rows = []
    expense_rows = []
    maint_rows = []

    start_d = date(2026, 7, 1)
    end_d = date(2026, 12, 14)

    trip_seq = 1
    fuel_seq = 1
    exp_seq = 1
    maint_seq = 1

    cur_d = start_d
    while cur_d <= end_d:
        # Busy days: 24-30 of month (2 trips/day), slow days: 8-14 (0-1), Tue-Thu busier than Sun
        if cur_d.day >= 24:
            n_trips = 2 if cur_d.weekday() != 6 else 1
        elif 8 <= cur_d.day <= 14:
            n_trips = 0 if cur_d.weekday() in (5, 6) else (1 if cur_d.day % 2 == 0 else 0)
        else:
            n_trips = 1 if cur_d.weekday() != 6 else 0

        is_recent = cur_d >= date(2026, 10, 1)
        for _ in range(n_trips):
            # Lane selection with trend bias
            roll = rng.random()
            if is_recent:
                if roll < 0.30:
                    lane = lanes[0]  # Pune->Mumbai growing
                elif roll < 0.56:
                    lane = lanes[1]  # Ahmedabad->Mumbai growing
                elif roll < 0.74:
                    lane = lanes[2]  # Pune->Chennai
                elif roll < 0.88:
                    lane = lanes[3]  # Bengaluru->Chennai
                elif roll < 0.96:
                    lane = lanes[4]  # Chennai->Hyderabad
                else:
                    lane = lanes[5]  # Delhi->Jaipur declining
            else:
                if roll < 0.16:
                    lane = lanes[0]
                elif roll < 0.30:
                    lane = lanes[1]
                elif roll < 0.48:
                    lane = lanes[2]
                elif roll < 0.64:
                    lane = lanes[3]
                elif roll < 0.80:
                    lane = lanes[4]
                else:
                    lane = lanes[5]

            orig, dest, dist, base_rev, base_exp = lane

            # Shipper selection with regular / seasonal / dropping / loss-making
            if lane == lanes[5]:
                cust_id = "Apex Packaging"
            elif not is_recent and rng.random() < 0.25:
                cust_id = "Kirloskar Industrial"  # High churn risk (0 trips Oct-Dec)
            elif cur_d.month in (7, 8, 9, 10) and rng.random() < 0.25:
                cust_id = "Bajaj Electricals"   # Seasonal
            elif rng.random() < 0.55:
                cust_id = "Reliance Retail Logistics"
            else:
                cust_id = "Tata AutoComp"

            # Vehicle assignment
            if dest == "Chennai" and orig == "Pune":
                veh_reg = "MH14KL2040"
            elif orig == "Delhi":
                veh_reg = "DL01GC4410"
            elif orig == "Bengaluru":
                veh_reg = "KA03MN7789"
            elif orig == "Ahmedabad":
                veh_reg = "GJ01AB5521"
            elif orig == "Chennai":
                veh_reg = "TN09PQ8832"
            else:
                veh_reg = "MH12TR1001"

            drv = drivers[trip_seq % len(drivers)]
            rev = round(base_rev * rng.uniform(0.92, 1.12), 2)
            if veh_reg == "KA03MN7789":
                rev = round(rev * 0.72, 2)  # Lower yield to make KA03MN7789 loss-making with its high costs

            tid = f"TRP-{trip_seq:04d}"
            trips_rows.append({
                "trip_id": tid,
                "trip_date": cur_d.isoformat(),
                "vehicle_id": veh_reg,
                "driver_id": drv,
                "customer_id": cust_id,
                "origin": orig,
                "destination": dest,
                "distance_km": dist,
                "revenue_inr": rev,
            })

            # Fuel transaction for this trip (~3.5-4.2 km/l)
            kmpl = rng.uniform(3.4, 4.3)
            litres = round(dist / kmpl, 2)
            rate = rng.uniform(91.5, 95.8)
            fuel_amt = round(litres * rate, 2)
            # Inject 2 deliberate fuel anomalies
            if fuel_seq in (42, 115):
                litres = round(litres * 3.1, 2)
                fuel_amt = round(litres * rate, 2)
                veh_fuel = "KA03MN7789"
            else:
                veh_fuel = veh_reg
            fuel_rows.append({
                "transaction_id": f"FUL-{fuel_seq:04d}",
                "trip_id": tid,
                "fuel_date": cur_d.isoformat(),
                "vehicle_id": veh_fuel,
                "litres": litres,
                "amount_inr": fuel_amt,
                "odometer_km": 40000 + trip_seq * 180,
            })

            # Expense record for this trip
            exp_amt = round(base_exp * rng.uniform(0.85, 1.25), 2)
            cat = rng.choice(["Toll", "Driver Allowance", "Loading/Unloading", "Border Tax"])
            if exp_seq in (55, 128):
                exp_amt = 24500.00
                cat = "Breakdown Towing"
                veh_exp = "KA03MN7789"
            else:
                veh_exp = veh_reg
            expense_rows.append({
                "expense_id": f"EXP-{exp_seq:04d}",
                "trip_id": tid,
                "vehicle_id": veh_exp,
                "expense_date": cur_d.isoformat(),
                "category": cat,
                "amount_inr": exp_amt,
            })

            trip_seq += 1
            fuel_seq += 1
            exp_seq += 1

        # Maintenance record every ~2-3 days
        if cur_d.day in (3, 7, 11, 15, 19, 23, 27):
            m_veh = "KA03MN7789" if maint_seq % 3 == 0 else vehicles[maint_seq % len(vehicles)][0]
            m_amt = round(rng.uniform(14000, 26000) if m_veh == "KA03MN7789" else rng.uniform(2800, 9500), 2)
            m_cat = rng.choice(["Scheduled Service", "Tyre Replacement", "Brake Overhaul", "Suspension Repair"])
            maint_rows.append({
                "maintenance_id": f"MNT-{maint_seq:04d}",
                "vehicle_id": m_veh,
                "maintenance_date": cur_d.isoformat(),
                "category": m_cat,
                "amount_inr": m_amt,
                "odometer_km": 41000 + maint_seq * 950,
            })
            maint_seq += 1

        cur_d += timedelta(days=1)

    paths = {}
    for name, rows in [
        ("trips", trips_rows),
        ("fuel", fuel_rows),
        ("expenses", expense_rows),
        ("maintenance", maint_rows),
    ]:
        p = SEED_DIR / f"{name}_6m.csv"
        with p.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        paths[name] = p
        print(f"Generated {name}: {len(rows)} rows -> {p}")
    return paths


def upload_and_approve(paths: dict[str, Path]) -> str:
    with httpx.Client(base_url=API_URL, trust_env=False, timeout=60.0) as c:
        r = c.post("/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASS})
        r.raise_for_status()
        tok = r.json()["access_token"]
        tid = c.get("/auth/companies", headers={"Authorization": f"Bearer {tok}"}).json()[0]["id"]
        h = {"Authorization": f"Bearer {tok}", "X-Tenant-ID": tid}

        clear_tenant_data(tid)
        print("Cleared old clone data for tenant:", tid)

        # Maps for each dataset
        col_maps = {
            "trips": {
                "trip_id": "trip_id",
                "trip_date": "trip_date",
                "vehicle_id": "vehicle_id",
                "driver_id": "driver_id",
                "customer_id": "customer_id",
                "origin": "origin",
                "destination": "destination",
                "distance_km": "distance_km",
                "revenue_inr": "revenue_inr",
            },
            "fuel": {
                "transaction_id": "transaction_id",
                "trip_id": "trip_id",
                "fuel_date": "fuel_date",
                "vehicle_id": "vehicle_id",
                "litres": "litres",
                "amount_inr": "amount_inr",
                "odometer_km": "odometer_km",
            },
            "expenses": {
                "expense_id": "expense_id",
                "trip_id": "trip_id",
                "vehicle_id": "vehicle_id",
                "expense_date": "expense_date",
                "category": "category",
                "amount_inr": "amount_inr",
            },
            "maintenance": {
                "maintenance_id": "maintenance_id",
                "vehicle_id": "vehicle_id",
                "maintenance_date": "maintenance_date",
                "category": "category",
                "amount_inr": "amount_inr",
                "odometer_km": "odometer_km",
            },
        }

        unit_maps = {
            "trips": {"distance_km": "km", "revenue_inr": "inr"},
            "fuel": {"litres": "l", "amount_inr": "inr", "odometer_km": "km"},
            "expenses": {"amount_inr": "inr"},
            "maintenance": {"amount_inr": "inr", "odometer_km": "km"},
        }

        for idx, (dataset, path) in enumerate(paths.items(), start=1):
            with path.open("rb") as f:
                up = c.post("/imports", headers=h, files={"file": (path.name, f, "text/csv")})
                up.raise_for_status()
                batch_id = up.json()["id"]
            mp = c.post(
                f"/imports/{batch_id}/map",
                headers=h,
                json={"dataset_type": dataset, "column_map": col_maps[dataset], "units": unit_maps[dataset]},
            )
            if not mp.is_success:
                raise RuntimeError(f"Map failed for {dataset}: {mp.status_code} {mp.text}")
            ap = c.post(
                f"/imports/{batch_id}/approve",
                headers=h,
                json={"decision": "approved", "idempotency_key": f"seed-6m-{dataset}-{idx}"},
            )
            if not ap.is_success:
                raise RuntimeError(f"Approve failed for {dataset}: {ap.status_code} {ap.text}")
            print(f"Approved {dataset}: {ap.json()}")

        # Configure tenant fixed idle cost
        c.patch("/settings", headers=h, json={"fixed_cost_per_idle_day_inr": 2800}).raise_for_status()

        # Enrich master vehicles with types, capacities, service baselines, and compliance expiry dates
        vlist = c.get("/master/vehicles", headers=h).json()
        veh_meta = {
            "MH12TR1001": {"vehicle_type": "32ft MXL", "capacity_kg": 18000, "last_service_date": "2026-08-10", "insurance_expiry": "2026-12-26", "fitness_expiry": "2027-06-15", "permit_expiry": "2027-09-01", "puc_expiry": "2027-03-10"},
            "MH14KL2040": {"vehicle_type": "20ft Container", "capacity_kg": 12000, "last_service_date": "2026-11-15", "insurance_expiry": "2027-04-20", "fitness_expiry": "2027-05-10", "permit_expiry": "2027-08-01", "puc_expiry": "2026-12-05"},
            "GJ01AB5521": {"vehicle_type": "Trailer 40ft", "capacity_kg": 28000, "last_service_date": "2026-11-20", "insurance_expiry": "2027-07-12", "fitness_expiry": "2027-01-03", "permit_expiry": "2027-10-15", "puc_expiry": "2027-04-20"},
            "KA03MN7789": {"vehicle_type": "32ft MXL", "capacity_kg": 18000, "last_service_date": "2026-10-05", "insurance_expiry": "2027-05-18", "fitness_expiry": "2027-08-22", "permit_expiry": "2027-11-30", "puc_expiry": "2027-02-28"},
            "DL01GC4410": {"vehicle_type": "20ft Container", "capacity_kg": 12000, "last_service_date": "2026-11-01", "insurance_expiry": "2027-03-25", "fitness_expiry": "2027-04-30", "permit_expiry": "2027-06-12", "puc_expiry": "2027-05-01"},
            "TN09PQ8832": {"vehicle_type": "Trailer 40ft", "capacity_kg": 28000, "last_service_date": "2026-10-25", "insurance_expiry": "2027-08-09", "fitness_expiry": "2027-09-14", "permit_expiry": "2027-01-01", "puc_expiry": "2027-04-05"},
        }
        for v in vlist:
            meta = veh_meta.get(v["registration_number"])
            if meta:
                c.patch(f"/master/vehicles/{v['id']}", headers=h, json=meta).raise_for_status()

        # Enrich drivers with names and license expiry dates
        dlist = c.get("/master/drivers", headers=h).json()
        drv_names = {
            "DRV-101": ("Rajesh Sharma", "+91-9822011101", "MH12-2018-00412", "2026-12-29"),
            "DRV-102": ("Suresh Patil", "+91-9822011102", "MH14-2016-00981", "2026-12-01"),
            "DRV-103": ("Vikram Singh", "+91-9811011103", "DL01-2019-04512", "2028-04-15"),
            "DRV-104": ("Karthik Nair", "+91-9845011104", "KA03-2020-07719", "2029-01-20"),
            "DRV-105": ("Arjun Patel", "+91-9825011105", "GJ01-2017-03382", "2027-11-10"),
            "DRV-106": ("Manoj Kumar", "+91-9840011106", "TN09-2021-01290", "2028-09-05"),
            "DRV-107": ("Deepak Verma", "+91-9826011107", "MP09-2019-06640", "2027-07-30"),
        }
        for d in dlist:
            info = drv_names.get(d["driver_code"])
            if info:
                c.patch(
                    f"/master/drivers/{d['id']}",
                    headers=h,
                    json={"full_name": info[0], "phone": info[1], "license_number": info[2], "license_expiry": info[3]},
                ).raise_for_status()

        # Seed sample bookings & external market corridors
        c.post("/optimization/bookings/seed-demo", headers=h).raise_for_status()
        c.post("/market/corridors/seed-demo", headers=h).raise_for_status()

        print("All 6-month seed data uploaded, approved, and enriched.")
        return tid


if __name__ == "__main__":
    csv_paths = generate_csvs()
    upload_and_approve(csv_paths)
