"""Object storage boundary.

The design doc leaves the provider open and asks for an abstraction. Two
backends implement the same three methods:

- LocalFileStorage: a private directory, for development.
- S3Storage: any S3-compatible store (AWS S3, Cloudflare R2, MinIO). The
  bucket must be private; objects are written with server-side encryption
  and never given public URLs. Images reach users only through authorised
  API routes.

Nothing outside this module touches files directly.
"""

from __future__ import annotations

import os
import re
import shutil
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Protocol

from fastapi import Depends

from mylo_api.config import get_settings

_KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9/_.-]{0,500}$")


class Storage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...
    def delete_prefix(self, prefix: str) -> int:
        """Delete every object under `prefix` (must end with "/"). Returns the count."""
        ...


def _check_prefix(prefix: str) -> str:
    if not prefix.endswith("/") or not _KEY_PATTERN.match(prefix) or ".." in prefix:
        raise ValueError(f"invalid storage prefix: {prefix!r}")
    return prefix


class LocalFileStorage:
    """Files under a private directory. Keys are validated against path traversal."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        if not _KEY_PATTERN.match(key) or ".." in key:
            raise ValueError(f"invalid storage key: {key!r}")
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise ValueError(f"invalid storage key: {key!r}")
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)  # atomic: readers never see a half-written file

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def delete_prefix(self, prefix: str) -> int:
        folder = self._path(_check_prefix(prefix).rstrip("/"))
        if not folder.is_dir():
            return 0
        count = sum(1 for p in folder.rglob("*") if p.is_file())
        shutil.rmtree(folder)
        return count


class S3Storage:
    def __init__(
        self,
        bucket: str,
        *,
        endpoint_url: str | None = None,
        region: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        client=None,
    ) -> None:
        import boto3

        self.bucket = bucket
        self._client = client or boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=region,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
        )

    @staticmethod
    def _check(key: str) -> str:
        if not _KEY_PATTERN.match(key) or ".." in key:
            raise ValueError(f"invalid storage key: {key!r}")
        return key

    def put(self, key: str, data: bytes) -> None:
        self._client.put_object(
            Bucket=self.bucket,
            Key=self._check(key),
            Body=data,
            ServerSideEncryption="AES256",
            ContentType="image/png" if key.endswith(".png") else "image/jpeg",
        )

    def get(self, key: str) -> bytes:
        from botocore.exceptions import ClientError

        try:
            obj = self._client.get_object(Bucket=self.bucket, Key=self._check(key))
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                raise FileNotFoundError(key) from exc
            raise
        return obj["Body"].read()

    def delete(self, key: str) -> None:
        self._client.delete_object(Bucket=self.bucket, Key=self._check(key))

    def delete_prefix(self, prefix: str) -> int:
        paginator = self._client.get_paginator("list_objects_v2")
        deleted = 0
        for page in paginator.paginate(Bucket=self.bucket, Prefix=_check_prefix(prefix)):
            keys = [{"Key": obj["Key"]} for obj in page.get("Contents", [])]
            if not keys:
                continue
            # list_objects_v2 pages hold at most 1000 keys: one delete call each.
            result = self._client.delete_objects(
                Bucket=self.bucket, Delete={"Objects": keys, "Quiet": True}
            )
            if result.get("Errors"):
                raise RuntimeError(f"{len(result['Errors'])} objects not deleted under {prefix}")
            deleted += len(keys)
        return deleted


@lru_cache
def get_storage() -> Storage:
    settings = get_settings()
    if settings.storage_backend == "s3":
        if not settings.s3_bucket:
            raise RuntimeError("MYLO_S3_BUCKET must be set when MYLO_STORAGE_BACKEND=s3.")
        return S3Storage(
            settings.s3_bucket,
            endpoint_url=settings.s3_endpoint_url,
            region=settings.s3_region,
            access_key_id=settings.s3_access_key_id,
            secret_access_key=settings.s3_secret_access_key,
        )
    return LocalFileStorage(settings.storage_dir)


# FastAPI dependency; tests override `get_storage` to use a temp directory.
StorageDep = Annotated[Storage, Depends(get_storage)]


def user_prefix(user_id: object) -> str:
    """Every object belonging to a user lives under this prefix."""
    return f"users/{user_id}/"


def upload_key(user_id: object, upload_id: object) -> str:
    return f"users/{user_id}/uploads/{upload_id}.jpg"


def crop_key(user_id: object, job_id: object, index: int) -> str:
    # Deterministic per job + garment, so a retried job overwrites, not duplicates.
    return f"users/{user_id}/crops/{job_id}-{index}.jpg"


def generated_key(user_id: object, job_id: object) -> str:
    # Deterministic per reconstruction job, so a retry overwrites.
    return f"users/{user_id}/generated/{job_id}.png"
