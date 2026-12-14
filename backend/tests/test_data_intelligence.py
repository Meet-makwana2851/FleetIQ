import fitz
import pytest

from app.extraction import (
    extract_pdf_document,
    normalize_indian_vehicle_reg,
    parse_invoice_text,
    validate_document_signature,
)


def test_normalize_indian_vehicle_reg():
    assert normalize_indian_vehicle_reg("GJ-01-AB-1234") == "GJ01AB1234"
    assert normalize_indian_vehicle_reg("mh 12 cd 5678") == "MH12CD5678"
    assert normalize_indian_vehicle_reg(None) is None


def test_validate_document_signature_rejects_spoofed_pdf():
    with pytest.raises(ValueError, match="PDF"):
        validate_document_signature(b"not-a-pdf", "invoice.pdf")
    assert validate_document_signature(b"%PDF-1.4\n...", "invoice.pdf") == ".pdf"


def test_extract_pdf_document_parses_invoice_fields():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "TAX INVOICE\n"
        "Invoice No: INV-2026-091\n"
        "Date: 14/05/2026\n"
        "GSTIN: 24ABCDE1234F1Z5\n"
        "Vehicle: GJ-01-AB-1234\n"
        "Trip ID: T-1055\n"
        "Total: INR 18,500.00\n",
    )
    pdf_bytes = doc.tobytes()

    result = extract_pdf_document(pdf_bytes)
    assert result["extraction_method"] == "pymupdf"
    assert result["needs_ocr"] is False
    assert len(result["rows"]) == 1
    row = result["rows"][0]
    assert row["invoice_number"] == "INV-2026-091"
    assert row["date"] == "14/05/2026"
    assert row["gstin"] == "24ABCDE1234F1Z5"
    assert row["vehicle_id"] == "GJ01AB1234"
    assert row["trip_id"] == "T-1055"
    assert row["amount_inr"] == "18500.00"


def test_parse_invoice_text_handles_missing_fields_without_guessing():
    row = parse_invoice_text("Plain note without numbers", page_number=2)
    assert row["invoice_number"] is None
    assert row["amount_inr"] is None
    assert row["source_page"] == 2
