from abc import ABC, abstractmethod
import os
from typing import Any, Optional

from ..config import AutumSettings, get_settings


def _normalize_key(path: str) -> str:
    return path.lstrip("/").replace("\\", "/")


class StorageDriver(ABC):
    """Abstract interface for file storage backends."""

    @abstractmethod
    def save(self, path: str, content: bytes, content_type: str | None = None) -> str:
        """Persist bytes at ``path`` and return the public/accessible URL."""

    @abstractmethod
    def delete(self, path: str) -> None:
        """Delete the object at ``path`` if it exists."""

    @abstractmethod
    def get_url(self, path: str) -> str:
        """Return the public/accessible URL for ``path``."""


class LocalStorageDriver(StorageDriver):
    """Local filesystem storage driver."""

    def __init__(self, base_dir: str = "uploads", base_url: str = "/static") -> None:
        self.base_dir = base_dir
        self.base_url = base_url.rstrip("/")

    def _full_path(self, path: str) -> str:
        key = _normalize_key(path)
        return os.path.join(self.base_dir, key)

    def save(self, path: str, content: bytes, content_type: str | None = None) -> str:
        full_path = self._full_path(path)
        parent = os.path.dirname(full_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(full_path, "wb") as buffer:
            buffer.write(content)
        return self.get_url(path)

    def delete(self, path: str) -> None:
        full_path = self._full_path(path)
        if os.path.exists(full_path):
            os.remove(full_path)

    def get_url(self, path: str) -> str:
        key = _normalize_key(path)
        return f"{self.base_url}/{key}"


class S3StorageDriver(StorageDriver):
    """Amazon S3 (or S3-compatible) storage driver."""

    def __init__(
        self,
        bucket: str,
        region: str = "us-east-1",
        endpoint_url: str = "",
        public_url: str = "",
        client: Any = None,
    ) -> None:
        if not bucket:
            raise ValueError("STORAGE_S3_BUCKET must be configured when using the s3 driver.")
        self.bucket = bucket
        self.region = region
        self.endpoint_url = endpoint_url.rstrip("/")
        self.public_url = public_url.rstrip("/")
        if client is not None:
            self._client = client
        else:
            import boto3

            kwargs: dict[str, Any] = {"region_name": region}
            if self.endpoint_url:
                kwargs["endpoint_url"] = self.endpoint_url
            self._client = boto3.client("s3", **kwargs)

    def save(self, path: str, content: bytes, content_type: str | None = None) -> str:
        key = _normalize_key(path)
        put_kwargs: dict[str, Any] = {
            "Bucket": self.bucket,
            "Key": key,
            "Body": content,
        }
        if content_type:
            put_kwargs["ContentType"] = content_type
        self._client.put_object(**put_kwargs)
        return self.get_url(key)

    def delete(self, path: str) -> None:
        key = _normalize_key(path)
        self._client.delete_object(Bucket=self.bucket, Key=key)

    def get_url(self, path: str) -> str:
        key = _normalize_key(path)
        if self.public_url:
            return f"{self.public_url}/{key}"
        if self.endpoint_url:
            return f"{self.endpoint_url}/{self.bucket}/{key}"
        return f"https://{self.bucket}.s3.{self.region}.amazonaws.com/{key}"


class GCSStorageDriver(StorageDriver):
    """Google Cloud Storage driver."""

    def __init__(
        self,
        bucket: str,
        public_url: str = "",
        client: Any = None,
    ) -> None:
        if not bucket:
            raise ValueError("STORAGE_GCS_BUCKET must be configured when using the gcs driver.")
        self.bucket_name = bucket
        self.public_url = public_url.rstrip("/")
        if client is not None:
            self._client = client
        else:
            from google.cloud import storage

            self._client = storage.Client()
        self._bucket = self._client.bucket(self.bucket_name)

    def save(self, path: str, content: bytes, content_type: str | None = None) -> str:
        key = _normalize_key(path)
        blob = self._bucket.blob(key)
        blob.upload_from_string(content, content_type=content_type)
        return self.get_url(key)

    def delete(self, path: str) -> None:
        key = _normalize_key(path)
        blob = self._bucket.blob(key)
        blob.delete()

    def get_url(self, path: str) -> str:
        key = _normalize_key(path)
        if self.public_url:
            return f"{self.public_url}/{key}"
        return f"https://storage.googleapis.com/{self.bucket_name}/{key}"


class StorageService:
    """High-level storage service delegating to the configured StorageDriver."""

    def __init__(self, driver: StorageDriver) -> None:
        self.driver = driver

    def save(self, path: str, content: bytes, content_type: str | None = None) -> str:
        return self.driver.save(path, content, content_type=content_type)

    def delete(self, path: str) -> None:
        self.driver.delete(path)

    def get_url(self, path: str) -> str:
        return self.driver.get_url(path)


def get_storage_service(
    driver_name: Optional[str] = None,
    *,
    settings: Optional[AutumSettings] = None,
) -> StorageService:
    """Factory that builds a StorageService based on ``STORAGE_DRIVER``."""
    cfg = settings or get_settings()
    selected = (driver_name or cfg.STORAGE_DRIVER).lower().strip()
    if selected == "local":
        return StorageService(
            LocalStorageDriver(
                base_dir=cfg.STORAGE_LOCAL_DIR,
                base_url=cfg.STORAGE_LOCAL_BASE_URL,
            )
        )
    if selected == "s3":
        return StorageService(
            S3StorageDriver(
                bucket=cfg.STORAGE_S3_BUCKET,
                region=cfg.STORAGE_S3_REGION,
                endpoint_url=cfg.STORAGE_S3_ENDPOINT_URL,
                public_url=cfg.STORAGE_S3_PUBLIC_URL,
            )
        )
    if selected == "gcs":
        return StorageService(
            GCSStorageDriver(
                bucket=cfg.STORAGE_GCS_BUCKET,
                public_url=cfg.STORAGE_GCS_PUBLIC_URL,
            )
        )
    raise ValueError(f"Unsupported storage driver: {selected}")
