# FleetIQ source data mapping

This document maps the 14 CSV files in the supplied archive to the entities in `DATABASE_SCHEMA.txt`. Column names match the schema's field names directly unless a note below says otherwise.

## File-to-table map

| Source file | Target entity/table | Key | Relationship fields |
| --- | --- | --- | --- |
| `drivers.csv` | `Drivers` | `driver_id` | — |
| `trucks.csv` | `Trucks` | `truck_id` | — |
| `trailers.csv` | `Trailers` | `trailer_id` | — |
| `customers.csv` | `Customers` | `customer_id` | — |
| `facilities.csv` | `Facilities` | `facility_id` | — |
| `routes.csv` | `Routes` | `route_id` | — |
| `loads.csv` | `Loads` | `load_id` | `customer_id` → `Customers.customer_id`; `route_id` → `Routes.route_id` |
| `trips.csv` | `Trips` | `trip_id` | `load_id` → `Loads.load_id`; `driver_id` → `Drivers.driver_id`; `truck_id` → `Trucks.truck_id`; `trailer_id` → `Trailers.trailer_id` |
| `fuel_purchases.csv` | `Fuel Purchases` | `fuel_purchase_id` | `trip_id` → `Trips.trip_id`; `truck_id` → `Trucks.truck_id`; `driver_id` → `Drivers.driver_id` |
| `maintenance_records.csv` | `Maintenance Records` | `maintenance_id` | `truck_id` → `Trucks.truck_id` |
| `delivery_events.csv` | `Delivery Events` | `event_id` | `load_id` → `Loads.load_id`; `trip_id` → `Trips.trip_id`; `facility_id` → `Facilities.facility_id` |
| `safety_incidents.csv` | `Safety Incidents` | `incident_id` | `trip_id` → `Trips.trip_id`; `truck_id` → `Trucks.truck_id`; `driver_id` → `Drivers.driver_id` |
| `driver_monthly_metrics.csv` | `Driver Monthly Metrics` | (`driver_id`, `month`) | `driver_id` → `Drivers.driver_id` |
| `truck_utilization_metrics.csv` | `Truck Utilization Metrics` | (`truck_id`, `month`) | `truck_id` → `Trucks.truck_id` |

## Column mappings

Every listed source column maps to the same-named column on its target entity. Composite keys are noted above.

| File | Columns |
| --- | --- |
| `drivers.csv` | `driver_id`, `first_name`, `last_name`, `hire_date`, `termination_date`, `license_number`, `license_state`, `date_of_birth`, `home_terminal`, `employment_status`, `cdl_class`, `years_experience` |
| `trucks.csv` | `truck_id`, `unit_number`, `make`, `model_year`, `vin`, `acquisition_date`, `acquisition_mileage`, `fuel_type`, `tank_capacity_gallons`, `status`, `home_terminal` |
| `trailers.csv` | `trailer_id`, `trailer_number`, `trailer_type`, `length_feet`, `model_year`, `vin`, `acquisition_date`, `status`, `current_location` |
| `customers.csv` | `customer_id`, `customer_name`, `customer_type`, `credit_terms_days`, `primary_freight_type`, `account_status`, `contract_start_date`, `annual_revenue_potential` |
| `facilities.csv` | `facility_id`, `facility_name`, `facility_type`, `city`, `state`, `latitude`, `longitude`, `dock_doors`, `operating_hours` |
| `routes.csv` | `route_id`, `origin_city`, `origin_state`, `destination_city`, `destination_state`, `typical_distance_miles`, `base_rate_per_mile`, `fuel_surcharge_rate`, `typical_transit_days` |
| `loads.csv` | `load_id`, `customer_id`, `route_id`, `load_date`, `load_type`, `weight_lbs`, `pieces`, `revenue`, `fuel_surcharge`, `accessorial_charges`, `load_status`, `booking_type` |
| `trips.csv` | `trip_id`, `load_id`, `driver_id`, `truck_id`, `trailer_id`, `dispatch_date`, `actual_distance_miles`, `actual_duration_hours`, `fuel_gallons_used`, `average_mpg`, `idle_time_hours`, `trip_status` |
| `fuel_purchases.csv` | `fuel_purchase_id`, `trip_id`, `truck_id`, `driver_id`, `purchase_date`, `location_city`, `location_state`, `gallons`, `price_per_gallon`, `total_cost`, `fuel_card_number` |
| `maintenance_records.csv` | `maintenance_id`, `truck_id`, `maintenance_date`, `maintenance_type`, `odometer_reading`, `labor_hours`, `labor_cost`, `parts_cost`, `total_cost`, `facility_location`, `downtime_hours`, `service_description` |
| `delivery_events.csv` | `event_id`, `load_id`, `trip_id`, `event_type`, `facility_id`, `scheduled_datetime`, `actual_datetime`, `detention_minutes`, `on_time_flag`, `location_city`, `location_state` |
| `safety_incidents.csv` | `incident_id`, `trip_id`, `truck_id`, `driver_id`, `incident_date`, `incident_type`, `location_city`, `location_state`, `at_fault_flag`, `injury_flag`, `vehicle_damage_cost`, `cargo_damage_cost`, `claim_amount`, `preventable_flag`, `description` |
| `driver_monthly_metrics.csv` | `driver_id`, `month`, `trips_completed`, `total_miles`, `total_revenue`, `average_mpg`, `total_fuel_gallons`, `on_time_delivery_rate`, `average_idle_hours` |
| `truck_utilization_metrics.csv` | `truck_id`, `month`, `trips_completed`, `total_miles`, `total_revenue`, `average_mpg`, `maintenance_events`, `maintenance_cost`, `downtime_hours`, `utilization_rate` |

## Relationships and load order

Load dimensions first: `drivers`, `trucks`, `trailers`, `customers`, `facilities`, and `routes`. Then load `loads`, followed by `trips`. Load fuel purchases, maintenance records, delivery events, and safety incidents after their referenced records. Load monthly metric tables after their driver or truck dimension.

Blank relationship fields should remain nullable or be quarantined for review according to the eventual database constraints. Do not fabricate IDs to satisfy foreign keys.

## Units, currency, and sensitive fields

The files use US customary measures in their headers. Preserve source values and units in raw/staging storage. If projecting into FleetIQ's metric-based canonical fields, convert with explicit recorded rules:

- miles → kilometres: multiply by `1.609344` (`actual_distance_miles`, `typical_distance_miles`, and `total_miles`)
- US gallons → litres: multiply by `3.785411784` (`fuel_gallons_used`, `gallons`, and `total_fuel_gallons`)
- miles per US gallon → kilometres per litre: multiply by `0.425143707` (`average_mpg`)
- pounds → kilograms: multiply by `0.45359237` (`weight_lbs`)

The source does not declare currency. Keep all monetary values in their original source currency and do not label or convert them as INR until the currency and, if needed, conversion date/rate are confirmed. Monetary columns include revenue, charges, rates, costs, claims, and revenue potential. `odometer_reading`, `acquisition_mileage`, `length_feet`, and facility operating hours also need explicit unit/format decisions before canonical conversion.

`fuel_card_number`, driver license numbers, dates of birth, and VINs are sensitive identifiers. Restrict access and avoid including their values in logs, previews, or mapping reports. Consider excluding `fuel_card_number` from analytics storage if the application does not need it.

## Profile findings

Profiled the supplied CSVs (row counts below). Every declared single or composite primary key was unique, and there were no unmatched **nonblank** foreign-key values. Blank foreign keys were found in `trips.csv` (`driver_id`: 1,714; `truck_id`: 1,672; `trailer_id`: 1,680), `fuel_purchases.csv` (`truck_id`: 3,880; `driver_id`: 3,988), and `safety_incidents.csv` (`truck_id`: 1; `driver_id`: 1). `drivers.csv.termination_date` is blank for 124 drivers; this may represent active employees, not invalid data.

| File | Rows |
| --- | ---: |
| `customers.csv` | 200 |
| `delivery_events.csv` | 170,820 |
| `driver_monthly_metrics.csv` | 4,464 |
| `drivers.csv` | 150 |
| `facilities.csv` | 50 |
| `fuel_purchases.csv` | 196,442 |
| `loads.csv` | 85,410 |
| `maintenance_records.csv` | 2,920 |
| `routes.csv` | 58 |
| `safety_incidents.csv` | 170 |
| `trailers.csv` | 180 |
| `trips.csv` | 85,410 |
| `truck_utilization_metrics.csv` | 3,312 |
| `trucks.csv` | 120 |

## FleetIQ implementation and import status

The importer now supports all 14 source entities in addition to the original canonical datasets. Source entities are stored in tenant-scoped `fleet_*` tables with typed business columns, business-key uniqueness, same-tenant foreign keys, and row/batch lineage. Values are stored in the source units; this path does not convert them to FleetIQ's canonical units or assign a currency. Original values are retained in source-row staging for audit and remapping.

Import parent files before dependent files using the order above. Rows with blank foreign keys are retained as null; rows with nonblank references that do not resolve within the tenant are marked invalid and left out of the typed entity table. The CSVs have not yet been loaded into a company workspace. Sign in to FleetIQ, upload each file, confirm its detected entity and exact-header mapping, and process the imports in the documented order. The UI and API accept up to 300,000 rows per file; the largest supplied file has 196,442 rows.

The existing canonical `trips`, `fuel`, `expenses`, and `maintenance` analytics remain separate. These 14 source entities do not automatically populate the canonical analytics projections, preventing US customary measurements or undeclared currency values from being presented as metric units or INR.
