"""Logical source entities and their CSV keys/relationships."""

ENTITY_FIELDS = {
    "customers": "customer_id customer_name customer_type credit_terms_days primary_freight_type account_status contract_start_date annual_revenue_potential",
    "delivery_events": "event_id load_id trip_id event_type facility_id scheduled_datetime actual_datetime detention_minutes on_time_flag location_city location_state",
    "driver_monthly_metrics": "driver_id month trips_completed total_miles total_revenue average_mpg total_fuel_gallons on_time_delivery_rate average_idle_hours",
    "drivers": "driver_id first_name last_name hire_date termination_date license_number license_state date_of_birth home_terminal employment_status cdl_class years_experience",
    "facilities": "facility_id facility_name facility_type city state latitude longitude dock_doors operating_hours",
    "fuel_purchases": "fuel_purchase_id trip_id truck_id driver_id purchase_date location_city location_state gallons price_per_gallon total_cost fuel_card_number",
    "loads": "load_id customer_id route_id load_date load_type weight_lbs pieces revenue fuel_surcharge accessorial_charges load_status booking_type",
    "maintenance_records": "maintenance_id truck_id maintenance_date maintenance_type odometer_reading labor_hours labor_cost parts_cost total_cost facility_location downtime_hours service_description",
    "routes": "route_id origin_city origin_state destination_city destination_state typical_distance_miles base_rate_per_mile fuel_surcharge_rate typical_transit_days",
    "safety_incidents": "incident_id trip_id truck_id driver_id incident_date incident_type location_city location_state at_fault_flag injury_flag vehicle_damage_cost cargo_damage_cost claim_amount preventable_flag description",
    "trailers": "trailer_id trailer_number trailer_type length_feet model_year vin acquisition_date status current_location",
    "trips": "trip_id load_id driver_id truck_id trailer_id dispatch_date actual_distance_miles actual_duration_hours fuel_gallons_used average_mpg idle_time_hours trip_status",
    "truck_utilization_metrics": "truck_id month trips_completed total_miles total_revenue average_mpg maintenance_events maintenance_cost downtime_hours utilization_rate",
    "trucks": "truck_id unit_number make model_year vin acquisition_date acquisition_mileage fuel_type tank_capacity_gallons status home_terminal",
}
ENTITY_KEYS = {
    "customers": ("customer_id",), "delivery_events": ("event_id",),
    "driver_monthly_metrics": ("driver_id", "month"), "drivers": ("driver_id",),
    "facilities": ("facility_id",), "fuel_purchases": ("fuel_purchase_id",),
    "loads": ("load_id",), "maintenance_records": ("maintenance_id",),
    "routes": ("route_id",), "safety_incidents": ("incident_id",),
    "trailers": ("trailer_id",), "trips": ("trip_id",),
    "truck_utilization_metrics": ("truck_id", "month"), "trucks": ("truck_id",),
}
ENTITY_FOREIGN_KEYS = {
    "delivery_events": {"load_id": "loads", "trip_id": "trips", "facility_id": "facilities"},
    "driver_monthly_metrics": {"driver_id": "drivers"},
    "fuel_purchases": {"trip_id": "trips", "truck_id": "trucks", "driver_id": "drivers"},
    "loads": {"customer_id": "customers", "route_id": "routes"},
    "maintenance_records": {"truck_id": "trucks"},
    "safety_incidents": {"trip_id": "trips", "truck_id": "trucks", "driver_id": "drivers"},
    "trips": {"load_id": "loads", "driver_id": "drivers", "truck_id": "trucks", "trailer_id": "trailers"},
    "truck_utilization_metrics": {"truck_id": "trucks"},
}
ENTITY_IMPORT_ORDER = (
    "drivers", "trucks", "trailers", "customers", "facilities", "routes", "loads",
    "trips", "fuel_purchases", "maintenance_records", "delivery_events", "safety_incidents",
    "driver_monthly_metrics", "truck_utilization_metrics",
)

ENTITY_FIELD_SETS = {name: frozenset(fields.split()) for name, fields in ENTITY_FIELDS.items()}

ENTITY_DATE_FIELDS = frozenset({
    "acquisition_date", "contract_start_date", "date_of_birth", "hire_date", "incident_date",
    "load_date", "maintenance_date", "purchase_date", "termination_date",
})
ENTITY_DATETIME_FIELDS = frozenset({"actual_datetime", "scheduled_datetime", "dispatch_date"})
ENTITY_NUMERIC_FIELDS = frozenset({
    "accessorial_charges", "acquisition_mileage", "actual_distance_miles", "actual_duration_hours",
    "annual_revenue_potential", "average_idle_hours",
    "average_mpg", "base_rate_per_mile", "cargo_damage_cost", "claim_amount", "credit_terms_days",
    "detention_minutes", "dock_doors", "downtime_hours", "fuel_gallons_used", "fuel_surcharge",
    "fuel_surcharge_rate", "gallons", "labor_cost", "labor_hours", "length_feet", "longitude",
    "idle_time_hours", "latitude", "maintenance_cost", "maintenance_events", "odometer_reading", "on_time_delivery_rate",
    "parts_cost", "pieces", "price_per_gallon", "revenue", "total_cost", "total_fuel_gallons",
    "total_miles", "total_revenue", "tank_capacity_gallons", "typical_distance_miles",
    "typical_transit_days", "trips_completed", "utilization_rate", "vehicle_damage_cost",
    "weight_lbs", "years_experience",
})
ENTITY_BOOLEAN_FIELDS = frozenset({"at_fault_flag", "injury_flag", "on_time_flag", "preventable_flag"})
