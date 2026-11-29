"""Object storage boundary.

The design doc leaves the provider open and asks for an abstraction. Only
a private local-filesystem backend exists today, for development. An
S3/MinIO backend implementing the same three methods comes with deployment.
Nothing outside this module touches files directly.
"""

from __future__ import annotations

import os
import re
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


@lru_cache
def get_storage() -> Storage:
    return LocalFileStorage(get_settings().storage_dir)


# FastAPI dependency; tests override `get_storage` to use a temp directory.
StorageDep = Annotated[Storage, Depends(get_storage)]


def upload_key(user_id: object, upload_id: object) -> str:
    return f"users/{user_id}/uploads/{upload_id}.jpg"


def crop_key(user_id: object, job_id: object, index: int) -> str:
    # Deterministic per job + garment, so a retried job overwrites, not duplicates.
    return f"users/{user_id}/crops/{job_id}-{index}.jpg"


def generated_key(user_id: object, job_id: object) -> str:
    # Deterministic per reconstruction job, so a retry overwrites.
    return f"users/{user_id}/generated/{job_id}.png"
