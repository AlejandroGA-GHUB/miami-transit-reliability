"""Object storage access: R2 via its S3-compatible API, plus an in-memory store for tests."""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Protocol

BUCKET = "transit-reliability-data"


@dataclass(frozen=True)
class ObjectInfo:
    key: str
    size: int


@dataclass(frozen=True)
class StoredObject:
    body: bytes
    content_type: str = ""
    metadata: dict[str, str] = field(default_factory=dict)


class Store(Protocol):
    def list(self, prefix: str) -> list[ObjectInfo]: ...
    def list_prefixes(self, prefix: str) -> list[str]: ...
    def exists(self, key: str) -> bool: ...
    def get(self, key: str) -> StoredObject: ...
    def put(self, key: str, obj: StoredObject) -> None: ...
    def delete(self, keys: Iterable[str]) -> None: ...


class MemoryStore:
    """In-memory Store that counts operations by R2 billing class."""

    def __init__(self) -> None:
        self.objects: dict[str, StoredObject] = {}
        self.ops: Counter[str] = Counter()

    def list(self, prefix: str) -> list[ObjectInfo]:
        self.ops["class_a"] += 1
        return [ObjectInfo(k, len(v.body)) for k, v in sorted(self.objects.items()) if k.startswith(prefix)]

    def list_prefixes(self, prefix: str) -> list[str]:
        self.ops["class_a"] += 1
        found = {
            prefix + k[len(prefix) :].split("/", 1)[0] + "/"
            for k in self.objects
            if k.startswith(prefix) and "/" in k[len(prefix) :]
        }
        return sorted(found)

    def exists(self, key: str) -> bool:
        self.ops["class_b"] += 1
        return key in self.objects

    def get(self, key: str) -> StoredObject:
        self.ops["class_b"] += 1
        return self.objects[key]

    def put(self, key: str, obj: StoredObject) -> None:
        self.ops["class_a"] += 1
        self.objects[key] = obj

    def delete(self, keys: Iterable[str]) -> None:
        for k in keys:
            self.ops["delete"] += 1
            self.objects.pop(k, None)


class S3Store:
    """R2 through boto3. Class A: list, put. Class B: get, head. Deletes are free."""

    def __init__(self, client, bucket: str = BUCKET) -> None:  # noqa: ANN001 - boto3 client is untyped
        self._s3 = client
        self._bucket = bucket

    def list(self, prefix: str) -> list[ObjectInfo]:
        out: list[ObjectInfo] = []
        paginator = self._s3.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self._bucket, Prefix=prefix):
            out.extend(ObjectInfo(o["Key"], o["Size"]) for o in page.get("Contents", []))
        return out

    def list_prefixes(self, prefix: str) -> list[str]:
        out: list[str] = []
        paginator = self._s3.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self._bucket, Prefix=prefix, Delimiter="/"):
            out.extend(p["Prefix"] for p in page.get("CommonPrefixes", []))
        return out

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self._s3.head_object(Bucket=self._bucket, Key=key)
            return True
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise

    def get(self, key: str) -> StoredObject:
        r = self._s3.get_object(Bucket=self._bucket, Key=key)
        return StoredObject(r["Body"].read(), r.get("ContentType", ""), dict(r.get("Metadata", {})))

    def put(self, key: str, obj: StoredObject) -> None:
        # A single PUT (no multipart) keeps it to one Class A op; R2 accepts up to 5 GB.
        self._s3.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=obj.body,
            ContentType=obj.content_type or "application/octet-stream",
            Metadata=obj.metadata,
        )

    def delete(self, keys: Iterable[str]) -> None:
        batch: list[str] = []
        for k in keys:
            batch.append(k)
            if len(batch) == 1000:
                self._delete_batch(batch)
                batch = []
        if batch:
            self._delete_batch(batch)

    def _delete_batch(self, keys: list[str]) -> None:
        r = self._s3.delete_objects(Bucket=self._bucket, Delete={"Objects": [{"Key": k} for k in keys], "Quiet": True})
        if r.get("Errors"):
            raise RuntimeError(f"R2 delete failed for {len(r['Errors'])} objects: {r['Errors'][:3]}")


def r2_store_from_env() -> S3Store:
    """Builds an S3Store from R2_ACCOUNT_ID / R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY."""
    import boto3
    from botocore.config import Config

    missing = [k for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY") if not os.environ.get(k)]
    if missing:
        raise SystemExit(f"missing environment variables: {', '.join(missing)}")
    client = boto3.client(
        "s3",
        endpoint_url=f"https://{os.environ['R2_ACCOUNT_ID'].strip()}.r2.cloudflarestorage.com",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"].strip(),
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"].strip(),
        region_name="auto",
        config=Config(retries={"max_attempts": 5, "mode": "standard"}),
    )
    return S3Store(client)


class DirStore:
    """Read-only Store over a local folder: key "{strip}{rel}" is the file folder/rel. Lets the site-data
    build run from `run --out` / `daily --out` folders (strip="processed/") the same way it runs from R2."""

    def __init__(self, root, strip: str = "") -> None:  # noqa: ANN001 - str or Path
        from pathlib import Path

        self._root = Path(root)
        self._strip = strip

    def _path(self, key: str):  # noqa: ANN202
        if not key.startswith(self._strip):
            raise KeyError(key)
        return self._root / key[len(self._strip) :]

    def list(self, prefix: str) -> list[ObjectInfo]:
        base = self._root
        out = []
        for p in sorted(base.rglob("*")):
            if p.is_file():
                key = self._strip + p.relative_to(base).as_posix()
                if key.startswith(prefix):
                    out.append(ObjectInfo(key, p.stat().st_size))
        return out

    def list_prefixes(self, prefix: str) -> list[str]:
        found = {
            prefix + o.key[len(prefix) :].split("/", 1)[0] + "/"
            for o in self.list(prefix)
            if "/" in o.key[len(prefix) :]
        }
        return sorted(found)

    def exists(self, key: str) -> bool:
        try:
            return self._path(key).is_file()
        except KeyError:
            return False

    def get(self, key: str) -> StoredObject:
        try:
            return StoredObject(self._path(key).read_bytes())
        except (KeyError, FileNotFoundError):
            raise KeyError(key) from None

    def put(self, key: str, obj: StoredObject) -> None:
        raise PermissionError("DirStore is read-only")

    def delete(self, keys: Iterable[str]) -> None:
        raise PermissionError("DirStore is read-only")
