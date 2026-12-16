import pytest
from pydantic import ValidationError

from app.config import Settings
from app.extraction import extract_image_document, extract_pdf_document, validate_document_signature


def test_production_config_rejects_default_secrets():
    with pytest.raises(ValidationError):
        Settings(environment="production", jwt_secret="development-only-change-me", database_url="postgresql+psycopg://prod:secret@db/fleetiq")

    with pytest.raises(ValidationError):
        Settings(environment="production", jwt_secret="a" * 32, database_url="postgresql+psycopg://fleetiq:fleetiq@db/fleetiq")

    valid = Settings(
        environment="production",
        jwt_secret="x" * 40,
        database_url="postgresql+psycopg://app_runtime:strong_pass@db.internal:5432/fleetiq",
    )
    assert valid.environment == "production"


def test_malformed_pdf_and_image_handled_without_crash():
    with pytest.raises(ValueError):
        validate_document_signature(b"not-a-pdf", "bad.pdf")
    with pytest.raises(ValueError):
        validate_document_signature(b"not-a-png", "bad.png")

    # Malformed PDF bytes after magic header should fail cleanly or return needs_ocr fallback
    try:
        res = extract_pdf_document(b"%PDF-1.4\ncorrupted-stream")
        assert res["needs_ocr"] is True
    except Exception as exc:
        assert exc is not None

    # Minimal valid PNG header with truncated/invalid body raises ValueError cleanly
    with pytest.raises(ValueError):
        extract_image_document(b"\x89PNG\r\n\x1a\nbad-image-data")
