"""File storage behind one small interface.

Two backends:
- LocalStorage: files on this machine (default, phase 1).
- R2Storage: Cloudflare R2 through its S3-compatible API (phase 2).

Callers use put(), read() and local_copy(). local_copy() returns a readable local
path, downloading into a cache first when the backend is remote.
"""

from __future__ import annotations

import hashlib
from pathlib import Path


def validate_key(key: str) -> str:
    if not key or key.startswith("/") or "\\" in key:
        raise ValueError("invalid storage key")
    if any(part in ("", ".", "..") for part in key.split("/")):
        raise ValueError("invalid storage key")
    return key


class LocalStorage:
    def __init__(self, root: Path | str):
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / validate_key(key)).resolve()
        if self.root not in path.parents:
            raise ValueError("storage key escapes the storage root")
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def read(self, key: str) -> bytes:
        path = self._path(key)
        if not path.is_file():
            raise FileNotFoundError(key)
        return path.read_bytes()

    def local_copy(self, key: str) -> Path:
        path = self._path(key)
        if not path.is_file():
            raise FileNotFoundError(key)
        return path


class R2Storage:
    """Cloudflare R2 via boto3. Keys map directly to object keys in the bucket."""

    def __init__(self, bucket: str, endpoint_url: str, access_key_id: str, secret_access_key: str, cache_dir: Path | str):
        import boto3

        if not (bucket and endpoint_url and access_key_id and secret_access_key):
            raise ValueError("R2 settings are incomplete: bucket, endpoint, key id and secret are required")
        self.bucket = bucket
        self.cache_dir = Path(cache_dir)
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name="auto",
        )

    def put(self, key: str, data: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=validate_key(key), Body=data)

    def read(self, key: str) -> bytes:
        from botocore.exceptions import ClientError

        try:
            obj = self.client.get_object(Bucket=self.bucket, Key=validate_key(key))
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                raise FileNotFoundError(key) from exc
            raise
        return obj["Body"].read()

    def local_copy(self, key: str) -> Path:
        # Cache by a hash of the key so the cache stays flat and safe.
        digest = hashlib.sha256(validate_key(key).encode()).hexdigest()
        local = self.cache_dir / digest[:2] / f"{digest}{Path(key).suffix}"
        if not local.is_file():
            local.parent.mkdir(parents=True, exist_ok=True)
            tmp = local.with_suffix(local.suffix + ".part")
            tmp.write_bytes(self.read(key))
            tmp.replace(local)
        return local


def make_storage(settings) -> LocalStorage | R2Storage:
    if settings.storage_backend == "r2":
        return R2Storage(
            settings.r2_bucket,
            settings.r2_endpoint,
            settings.r2_access_key_id,
            settings.r2_secret_access_key,
            settings.cache_dir,
        )
    if settings.storage_backend != "local":
        raise ValueError(f"unknown STORAGE_BACKEND: {settings.storage_backend}")
    return LocalStorage(settings.data_dir)
