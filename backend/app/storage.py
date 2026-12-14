from pathlib import Path
from app.config import settings


def _s3_client():
    import boto3

    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
    )


def save_upload_bytes(storage_key: str, content: bytes) -> None:
    """Persist uploaded bytes to S3/MinIO when configured, otherwise local upload_dir."""
    if settings.s3_endpoint:
        client = _s3_client()
        try:
            client.head_bucket(Bucket=settings.s3_bucket)
        except Exception:
            client.create_bucket(Bucket=settings.s3_bucket)
        client.put_object(Bucket=settings.s3_bucket, Key=storage_key, Body=content)
        return
    target = Path(settings.upload_dir) / storage_key
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


def read_upload_bytes(storage_key: str) -> bytes:
    """Read uploaded bytes from S3/MinIO or local upload_dir."""
    if settings.s3_endpoint:
        resp = _s3_client().get_object(Bucket=settings.s3_bucket, Key=storage_key)
        return resp["Body"].read()
    return (Path(settings.upload_dir) / storage_key).read_bytes()


def delete_upload_bytes(storage_key: str) -> None:
    """Remove uploaded bytes from S3/MinIO or local upload_dir."""
    if settings.s3_endpoint:
        _s3_client().delete_object(Bucket=settings.s3_bucket, Key=storage_key)
        return
    (Path(settings.upload_dir) / storage_key).unlink(missing_ok=True)


def presign_upload_url(storage_key: str, expires_seconds: int = 300) -> str | None:
    """Return a short-lived signed download URL when S3/MinIO is configured."""
    if not settings.s3_endpoint:
        return None
    return _s3_client().generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.s3_bucket, "Key": storage_key},
        ExpiresIn=expires_seconds,
    )
