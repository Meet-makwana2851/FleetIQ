from pathlib import Path
from uuid import UUID
from celery import Celery
from sqlalchemy import delete, select
from app.accounting import extract_tally_xml
from app.config import settings
from app.db import SessionLocal, set_tenant_context
from app.extraction import extract_image_document, extract_pdf_document
from app.models import ImportBatch, ProcessingJob, SourceRow
from app.storage import read_upload_bytes

celery_app = Celery("fleetiq", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_always_eager=settings.celery_always_eager,
    task_eager_propagates=True,
    task_default_queue="ingestion",
)


@celery_app.task(name="fleetiq.process_upload", bind=True, max_retries=3)
def process_upload_task(self, tenant_id_str: str, batch_id_str: str, job_id_str: str) -> dict:
    """Process an uploaded file asynchronously, staging extracted rows for human review."""
    tenant_id = UUID(tenant_id_str)
    batch_id = UUID(batch_id_str)
    job_id = UUID(job_id_str)

    with SessionLocal() as db:
        set_tenant_context(db, tenant_id_str)
        job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.tenant_id == tenant_id))
        batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.tenant_id == tenant_id))
        if not job or not batch:
            return {"status": "missing"}

        job.status = "running"
        job.attempts += 1
        db.commit()
        set_tenant_context(db, tenant_id_str)

        try:
            suffix = Path(batch.filename).suffix.lower()
            if suffix in {".pdf", ".png", ".jpg", ".jpeg", ".xml"}:
                content = read_upload_bytes(batch.storage_key)
                if suffix == ".pdf":
                    extracted = extract_pdf_document(content)
                elif suffix == ".xml":
                    extracted = extract_tally_xml(content)
                else:
                    extracted = extract_image_document(content)
                rows = extracted["rows"]
                profile = {
                    **(batch.profile or {}),
                    "columns": extracted["columns"],
                    "row_count": len(rows),
                    "sample": rows[:5],
                    "extraction_method": extracted["extraction_method"],
                    "needs_ocr": extracted["needs_ocr"],
                    "pages": extracted["pages"],
                    "suggested_dataset": extracted.get("suggested_dataset", "expenses"),
                }
                batch.profile = profile
                batch.status = "review_required"

                db.execute(delete(SourceRow).where(SourceRow.batch_id == batch.id, SourceRow.tenant_id == tenant_id))
                for idx, raw_row in enumerate(rows, start=1):
                    db.add(
                        SourceRow(
                            tenant_id=tenant_id,
                            batch_id=batch.id,
                            row_number=idx,
                            source_values=raw_row,
                            normalized_values=None,
                            validation_status="pending",
                            validation_errors=[],
                            corrections=[],
                        )
                    )
                job.status = "needs_review"
                job.result = {"extracted_rows": len(rows), "extraction_method": extracted["extraction_method"]}
            else:
                job.status = "completed"
                job.result = {"row_count": (batch.profile or {}).get("row_count", 0), "extraction_method": "tabular"}

            db.commit()
            return job.result
        except Exception as exc:
            db.rollback()
            set_tenant_context(db, tenant_id_str)
            failed_job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.tenant_id == tenant_id))
            can_retry = (
                isinstance(exc, (OSError, TimeoutError, ConnectionError))
                and not settings.celery_always_eager
                and getattr(self.request, "retries", 0) < self.max_retries
            )
            if failed_job:
                failed_job.status = "retrying" if can_retry else "failed"
                failed_job.error_message = str(exc)
                if not can_retry:
                    failed_batch = db.scalar(select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.tenant_id == tenant_id))
                    if failed_batch:
                        failed_batch.status = "failed"
                db.commit()
            if can_retry:
                raise self.retry(exc=exc, countdown=min(60, 2 ** (getattr(self.request, "retries", 0) + 1)))
            raise
