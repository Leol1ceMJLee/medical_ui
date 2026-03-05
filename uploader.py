import os
from typing import Optional
from logger import LOG_PATH


class Uploader:
    def upload_file(self, local_path: str, remote_path: str) -> bool:
        raise NotImplementedError()


class S3Uploader(Uploader):
    def __init__(self, bucket: str, prefix: str = ""):
        try:
            import boto3
        except Exception:
            raise RuntimeError("boto3 is required for S3Uploader")
        self.s3 = boto3.client("s3")
        self.bucket = bucket
        self.prefix = prefix

    def upload_file(self, local_path: str, remote_path: str) -> bool:
        key = f"{self.prefix.rstrip('/')}/{remote_path.lstrip('/')}" if self.prefix else remote_path
        try:
            self.s3.upload_file(local_path, self.bucket, key)
            return True
        except Exception:
            return False


def get_uploader_from_env() -> Optional[Uploader]:
    provider = os.getenv("LOG_UPLOAD_PROVIDER", "").lower()
    if provider == "s3":
        bucket = os.getenv("LOG_S3_BUCKET")
        prefix = os.getenv("LOG_S3_PREFIX", "")
        if not bucket:
            return None
        return S3Uploader(bucket=bucket, prefix=prefix)
    return None


def upload_logs_now() -> bool:
    """Attempt to upload current log file to configured provider.

    Returns True on success, False otherwise.
    """
    uploader = get_uploader_from_env()
    if not uploader:
        return False
    # remote filename includes timestamp
    import time

    remote_name = f"patients-{int(time.time())}.log"
    return uploader.upload_file(LOG_PATH, remote_name)
