from io import BytesIO
from pathlib import Path
import re
import fitz
from PIL import Image, UnidentifiedImageError

SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".xls", ".pdf", ".png", ".jpg", ".jpeg", ".xml"}

_INVOICE_NO_RE = re.compile(r"(?:invoice\s*(?:no|number|#)|inv\s*no)[:\s#-]*([A-Z0-9/-]{3,32})", re.I)
_DATE_RE = re.compile(r"(?:date|dated|dt)[:\s-]*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})", re.I)
_GSTIN_RE = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
_VEHICLE_RE = re.compile(r"\b([A-Z]{2}[-\s]?\d{1,2}[-\s]?[A-Z]{1,3}[-\s]?\d{3,4})\b")
_TRIP_RE = re.compile(r"(?:trip\s*(?:id|no|#)|lr\s*no)[:\s#-]*([A-Z0-9-]{2,32})", re.I)
_AMOUNT_RE = re.compile(r"(?:total|grand\s*total|freight\s*amount|amount|net\s*payable)[:\s₹INR]*([0-9][0-9,]*(?:\.\d{1,2})?)", re.I)


def normalize_indian_vehicle_reg(value: str | None) -> str | None:
    """Normalize Indian vehicle registrations (e.g. GJ-01-AB-1234 -> GJ01AB1234)."""
    if value is None:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", str(value)).upper()
    return cleaned or None


def validate_document_signature(content: bytes, filename: str) -> str:
    """Validate magic bytes against file extension; return normalized suffix."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError("Unsupported file type; use CSV, Excel, PDF, PNG, or JPG")
    if suffix == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise ValueError("PDF file contents do not match a valid PDF signature")
    elif suffix == ".png":
        if not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("PNG file contents do not match a valid PNG signature")
    elif suffix in {".jpg", ".jpeg"}:
        if not content.startswith(b"\xff\xd8\xff"):
            raise ValueError("JPG file contents do not match a valid JPEG signature")
    elif suffix == ".xml":
        if not content.lstrip().startswith(b"<"):
            raise ValueError("XML file contents do not start with a valid XML tag")
    return suffix


def parse_invoice_text(text: str, page_number: int = 1) -> dict:
    """Extract structured invoice/transport candidate fields from plain text."""
    inv_match = _INVOICE_NO_RE.search(text)
    date_match = _DATE_RE.search(text)
    gstin_match = _GSTIN_RE.search(text)
    veh_match = _VEHICLE_RE.search(text)
    trip_match = _TRIP_RE.search(text)
    amt_match = _AMOUNT_RE.search(text)

    row = {
        "invoice_number": inv_match.group(1).strip() if inv_match else None,
        "date": date_match.group(1).strip() if date_match else None,
        "gstin": gstin_match.group(1).strip() if gstin_match else None,
        "vehicle_id": normalize_indian_vehicle_reg(veh_match.group(1)) if veh_match else None,
        "trip_id": trip_match.group(1).strip() if trip_match else None,
        "amount_inr": amt_match.group(1).replace(",", "") if amt_match else None,
        "source_page": page_number,
    }
    return row


def extract_pdf_document(content: bytes) -> dict:
    """Extract text and invoice candidate rows from a digital PDF via PyMuPDF."""
    doc = fitz.open(stream=content, filetype="pdf")
    pages = []
    rows = []
    for index, page in enumerate(doc, start=1):
        text = page.get_text("text") or ""
        pages.append({"page": index, "char_count": len(text.strip())})
        if text.strip():
            candidate = parse_invoice_text(text, page_number=index)
            candidate["raw_excerpt"] = " ".join(text.split())[:240]
            rows.append(candidate)

    needs_ocr = len(rows) == 0
    if needs_ocr:
        rows = [
            {
                "invoice_number": None,
                "date": None,
                "gstin": None,
                "vehicle_id": None,
                "trip_id": None,
                "amount_inr": None,
                "source_page": 1,
                "raw_excerpt": "Scanned PDF detected; manual review or OCR required.",
            }
        ]
    columns = list(rows[0].keys())
    return {
        "extraction_method": "ocr_required" if needs_ocr else "pymupdf",
        "needs_ocr": needs_ocr,
        "pages": pages,
        "columns": columns,
        "rows": rows,
    }


def extract_image_document(content: bytes) -> dict:
    """Validate image and extract text via pytesseract if installed, else stage for review."""
    try:
        img = Image.open(BytesIO(content))
        width, height = img.size
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ValueError("Uploaded image file is unreadable or corrupted") from exc

    extracted_text = ""
    method = "manual_review_required"
    try:
        import pytesseract  # type: ignore

        extracted_text = pytesseract.image_to_string(img) or ""
        method = "pytesseract"
    except Exception:
        extracted_text = ""

    if extracted_text.strip():
        row = parse_invoice_text(extracted_text, page_number=1)
        row["raw_excerpt"] = " ".join(extracted_text.split())[:240]
    else:
        row = {
            "invoice_number": None,
            "date": None,
            "gstin": None,
            "vehicle_id": None,
            "trip_id": None,
            "amount_inr": None,
            "source_page": 1,
            "raw_excerpt": f"Image ({width}x{height}) staged for human review.",
        }
    return {
        "extraction_method": method,
        "needs_ocr": method != "pytesseract",
        "pages": [{"page": 1, "width": width, "height": height}],
        "columns": list(row.keys()),
        "rows": [row],
    }
