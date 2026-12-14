from datetime import date
from types import SimpleNamespace

from app.accounting import detect_zoho_books_csv, extract_tally_xml
from app.master_service import compute_master_alerts
from app.storage import delete_upload_bytes, read_upload_bytes, save_upload_bytes


def test_extract_tally_xml_parses_vouchers():
    xml = b"""
    <ENVELOPE><BODY><DATA><TALLYMESSAGE>
      <VOUCHER VCHTYPE="Payment">
        <DATE>20260410</DATE>
        <VOUCHERNUMBER>VCH-101</VOUCHERNUMBER>
        <VOUCHERTYPENAME>Payment</VOUCHERTYPENAME>
        <PARTYLEDGERNAME>HPCL Fuel Station</PARTYLEDGERNAME>
        <NARRATION>Diesel fill for GJ-01-AB-1234 Trip ID: T-2001</NARRATION>
        <AMOUNT>-8500.50</AMOUNT>
      </VOUCHER>
    </TALLYMESSAGE></DATA></BODY></ENVELOPE>
    """
    res = extract_tally_xml(xml)
    assert res["extraction_method"] == "tally_xml"
    assert res["suggested_dataset"] == "expenses"
    assert len(res["rows"]) == 1
    row = res["rows"][0]
    assert row["date"] == "2026-04-10"
    assert row["voucher_number"] == "VCH-101"
    assert row["vehicle_id"] == "GJ01AB1234"
    assert row["trip_id"] == "T-2001"
    assert row["amount_inr"] == "8500.50"


def test_detect_zoho_books_csv():
    assert detect_zoho_books_csv(["Invoice Number", "Customer Name", "Invoice Date", "Total"]) == "trips"
    assert detect_zoho_books_csv(["Expense Date", "Expense Account", "Amount"]) == "expenses"
    assert detect_zoho_books_csv(["trip_id", "distance_km"]) is None


def test_compute_master_alerts_flags_maintenance_and_license_expiry():
    vehicles = [SimpleNamespace(registration_number="MH12AB1234", last_service_date=date(2026, 1, 1))]
    drivers = [SimpleNamespace(full_name="Rajesh", license_expiry=date(2026, 5, 1))]
    facts = [SimpleNamespace(vehicle_reg="MH12AB1234", fact_date=date(2026, 4, 10), distance_km="12000")]
    alerts = compute_master_alerts(vehicles, drivers, facts, [], today=date(2026, 4, 20))
    types = {a["alert_type"] for a in alerts}
    assert "maintenance_due" in types
    assert "driver_license_expiry" in types


def test_local_storage_roundtrip(tmp_path, monkeypatch):
    from app import config

    monkeypatch.setattr(config.settings, "upload_dir", str(tmp_path))
    monkeypatch.setattr(config.settings, "s3_endpoint", None)
    save_upload_bytes("tenant-1/test.txt", b"hello-fleetiq")
    assert read_upload_bytes("tenant-1/test.txt") == b"hello-fleetiq"
    delete_upload_bytes("tenant-1/test.txt")
