from decimal import Decimal, InvalidOperation
import xml.etree.ElementTree as ET
from app.extraction import normalize_indian_vehicle_reg, parse_invoice_text


def _tally_date(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return s


def extract_tally_xml(content: bytes) -> dict:
    """Parse Tally Daybook/Voucher XML exports into staged FleetIQ review rows."""
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise ValueError("Invalid Tally XML file") from exc

    vouchers = root.findall(".//VOUCHER")
    rows = []
    sales_count = 0
    for idx, v in enumerate(vouchers, start=1):
        vtype = (v.findtext("VOUCHERTYPENAME") or v.attrib.get("VCHTYPE") or "").strip()
        vnum = (v.findtext("VOUCHERNUMBER") or "").strip() or None
        vdate = _tally_date(v.findtext("DATE"))
        party = (v.findtext("PARTYLEDGERNAME") or "").strip() or None
        narration = (v.findtext("NARRATION") or "").strip()

        amt_val = None
        for tag in ("AMOUNT", "ALLLEDGERENTRIES.LIST/AMOUNT", "LEDGERENTRIES.LIST/AMOUNT"):
            raw_amt = v.findtext(tag)
            if raw_amt is not None and raw_amt.strip():
                try:
                    amt_val = str(abs(Decimal(raw_amt.strip().replace(",", ""))))
                    break
                except InvalidOperation:
                    continue

        parsed_narration = parse_invoice_text(narration, page_number=idx) if narration else {}
        if "sale" in vtype.lower() or "freight" in vtype.lower():
            sales_count += 1

        rows.append(
            {
                "voucher_number": vnum,
                "voucher_type": vtype or "Journal",
                "date": vdate,
                "party_name": party,
                "vehicle_id": normalize_indian_vehicle_reg(parsed_narration.get("vehicle_id")),
                "trip_id": parsed_narration.get("trip_id"),
                "amount_inr": amt_val,
                "narration": narration[:240] if narration else None,
            }
        )

    if not rows:
        raise ValueError("No <VOUCHER> records found in Tally XML")

    suggested = "trips" if sales_count > len(rows) / 2 else "expenses"
    return {
        "extraction_method": "tally_xml",
        "needs_ocr": False,
        "pages": [{"vouchers": len(rows)}],
        "columns": list(rows[0].keys()),
        "rows": rows,
        "suggested_dataset": suggested,
    }


def detect_zoho_books_csv(headers: list[str]) -> str | None:
    """Detect Zoho Books CSV exports by canonical column signatures."""
    lower = {h.strip().lower() for h in headers}
    if {"invoice number", "customer name", "total"} <= lower:
        return "trips"
    if {"expense date", "expense account", "amount"} <= lower:
        return "expenses"
    if {"bill number", "vendor name", "total"} <= lower:
        return "expenses"
    return None
