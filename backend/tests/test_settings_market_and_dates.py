from datetime import date
from types import SimpleNamespace

from app.main import _filter_by_date, _reporting_period


def test_filter_by_date_range_and_reporting_period():
    rows = [
        SimpleNamespace(trip_date=date(2026, 2, 10)),
        SimpleNamespace(trip_date=date(2026, 3, 15)),
        SimpleNamespace(trip_date=date(2026, 4, 20)),
        SimpleNamespace(trip_date=None),
    ]
    filtered = _filter_by_date(rows, "trip_date", date(2026, 3, 1), date(2026, 3, 31))
    assert len(filtered) == 1
    assert filtered[0].trip_date == date(2026, 3, 15)

    assert _reporting_period(date(2026, 3, 1), date(2026, 3, 31)) == "2026-03-01 to 2026-03-31"
    assert _reporting_period(None, None) == "All imported records"
