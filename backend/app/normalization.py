"""Canonical unit and date conversion helpers shared by import code and tests."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

UNIT_FACTORS: dict[str, dict[str, Decimal]] = {
    "distance_km": {"km": Decimal("1"), "m": Decimal("0.001"), "meter": Decimal("0.001"), "meters": Decimal("0.001"), "mile": Decimal("1.609344"), "mi": Decimal("1.609344")},
    "odometer_km": {"km": Decimal("1"), "mile": Decimal("1.609344"), "mi": Decimal("1.609344")},
    "litres": {"l": Decimal("1"), "litre": Decimal("1"), "liter": Decimal("1"), "us_gallon": Decimal("3.785411784")},
    "amount_inr": {"inr": Decimal("1"), "₹": Decimal("1")},
    "revenue_inr": {"inr": Decimal("1"), "₹": Decimal("1")},
}
NUMERIC_FIELDS = frozenset(UNIT_FACTORS)
DATE_FIELDS = frozenset({"trip_date", "fuel_date", "expense_date", "maintenance_date"})


def normalize_numeric(field: str, value: object, unit: str) -> str:
    if field in UNIT_FACTORS and unit.lower() not in UNIT_FACTORS[field]:
        raise ValueError(f"Unknown unit '{unit}' for {field}")
    try:
        number = Decimal(str(value).replace(",", "").replace("₹", "").strip())
    except InvalidOperation as exc:
        raise ValueError(f"{field} is not a valid number") from exc
    if not number.is_finite():
        raise ValueError(f"{field} must be finite")
    if field in UNIT_FACTORS:
        number *= UNIT_FACTORS[field][unit.lower()]
    return str(number)


def normalize_date(value: object) -> str:
    raw = str(value).strip()
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError("Invalid date")
