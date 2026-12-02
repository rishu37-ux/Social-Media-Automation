import boto3

from app.core.config import get_settings


def _s3():
    s = get_settings()
    return boto3.client("s3", region_name=s.s3_region, endpoint_url=s.s3_endpoint_url)


def upload_file(path: str, key: str, content_type: str) -> str:
    _s3().upload_file(path, get_settings().s3_bucket, key, ExtraArgs={"ContentType": content_type})
    return key


def download_to(key: str, path: str) -> str:
    _s3().download_file(get_settings().s3_bucket, key, path)
    return path


def presigned_get_url(key: str, expires_s: int = 3600) -> str:
    """Meta pulls videos from this URL; keep the bucket itself private."""
    return _s3().generate_presigned_url(
        "get_object", Params={"Bucket": get_settings().s3_bucket, "Key": key}, ExpiresIn=expires_s
    )
