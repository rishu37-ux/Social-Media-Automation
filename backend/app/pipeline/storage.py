import boto3

from app.core.integrations import setting


def _bucket() -> str:
    return setting("s3_bucket") or "social-studio-media"


def _s3():
    # Keys from the Setup page if set; otherwise boto3's usual chain (env vars, instance role).
    return boto3.client(
        "s3",
        region_name=setting("s3_region"),
        endpoint_url=setting("s3_endpoint_url"),
        aws_access_key_id=setting("aws_access_key_id"),
        aws_secret_access_key=setting("aws_secret_access_key"),
    )


def upload_file(path: str, key: str, content_type: str) -> str:
    _s3().upload_file(path, _bucket(), key, ExtraArgs={"ContentType": content_type})
    return key


def download_to(key: str, path: str) -> str:
    _s3().download_file(_bucket(), key, path)
    return path


def presigned_get_url(key: str, expires_s: int = 3600) -> str:
    """Meta pulls videos from this URL; keep the bucket itself private."""
    return _s3().generate_presigned_url(
        "get_object", Params={"Bucket": _bucket(), "Key": key}, ExpiresIn=expires_s
    )


def delete_object(key: str) -> None:
    _s3().delete_object(Bucket=_bucket(), Key=key)
