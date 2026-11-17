"""Deterministic day archives: a tar of raw objects plus a manifest, compressed with zstd.

Identical inputs always produce byte-identical archives, so re-runs are idempotent and verifiable.
"""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from dataclasses import dataclass, field
from datetime import UTC, datetime

import zstandard

MANIFEST_NAME = "manifest.json"
ARCHIVE_FORMAT_VERSION = 1
DEFAULT_LEVEL = 19
# Long-distance matching across consecutive, near-identical snapshots. A 2^27 (128 MiB) window is the
# largest that standard zstd decoders accept without extra flags.
WINDOW_LOG = 27


@dataclass(frozen=True)
class Member:
    """One raw object inside a day archive."""

    name: str  # file name within the day, e.g. "204500.pb"
    key: str  # original R2 key
    body: bytes
    content_type: str = ""
    metadata: dict[str, str] = field(default_factory=dict)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()


def _mtime(day: str, name: str) -> int:
    """Seconds since epoch for the member's UTC fetch slot (deterministic tar mtime)."""
    hhmmss = name[:6]
    if len(hhmmss) == 6 and hhmmss.isdigit():
        dt = datetime.strptime(f"{day}{hhmmss}", "%Y-%m-%d%H%M%S").replace(tzinfo=UTC)
    else:
        dt = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=UTC)
    return int(dt.timestamp())


def _tarinfo(name: str, size: int, mtime: int) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.size = size
    info.mtime = mtime
    info.mode = 0o644
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def build_manifest(agency: str, feed: str, day: str, members: list[Member]) -> dict:
    return {
        "format_version": ARCHIVE_FORMAT_VERSION,
        "agency": agency,
        "feed": feed,
        "service_day_utc": day,
        "count": len(members),
        "total_bytes": sum(len(m.body) for m in members),
        "members": [
            {
                "name": m.name,
                "key": m.key,
                "size": len(m.body),
                "sha256": m.sha256,
                "content_type": m.content_type,
                "metadata": dict(sorted(m.metadata.items())),
            }
            for m in members
        ],
    }


def build_archive(agency: str, feed: str, day: str, members: list[Member], level: int = DEFAULT_LEVEL) -> bytes:
    members = sorted(members, key=lambda m: m.name)
    names = [m.name for m in members]
    if len(set(names)) != len(names):
        raise ValueError("duplicate member names")
    if MANIFEST_NAME in names:
        raise ValueError(f"member may not be named {MANIFEST_NAME}")

    manifest = json.dumps(build_manifest(agency, feed, day, members), indent=1, sort_keys=True).encode()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        tar.addfile(_tarinfo(MANIFEST_NAME, len(manifest), _mtime(day, "")), io.BytesIO(manifest))
        for m in members:
            tar.addfile(_tarinfo(m.name, len(m.body), _mtime(day, m.name)), io.BytesIO(m.body))

    params = zstandard.ZstdCompressionParameters.from_level(
        level, window_log=WINDOW_LOG, enable_ldm=True, write_content_size=True, write_checksum=True
    )
    return zstandard.ZstdCompressor(compression_params=params).compress(buf.getvalue())


def read_archive(data: bytes) -> tuple[dict, list[Member]]:
    """Decompresses an archive and returns its manifest and members, checking every SHA-256."""
    raw = zstandard.ZstdDecompressor(max_window_size=2**WINDOW_LOG).decompress(data)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
        files: dict[str, bytes] = {}
        for info in tar.getmembers():
            if not info.isfile():
                raise ValueError(f"unexpected tar entry {info.name!r}")
            f = tar.extractfile(info)
            assert f is not None
            files[info.name] = f.read()

    manifest = json.loads(files.pop(MANIFEST_NAME))
    members: list[Member] = []
    for entry in manifest["members"]:
        body = files.pop(entry["name"])
        member = Member(entry["name"], entry["key"], body, entry["content_type"], entry["metadata"])
        if member.sha256 != entry["sha256"] or len(body) != entry["size"]:
            raise ValueError(f"checksum mismatch for {entry['name']}")
        members.append(member)
    if files:
        raise ValueError(f"files not listed in manifest: {sorted(files)[:5]}")
    if manifest["count"] != len(members):
        raise ValueError("manifest count mismatch")
    return manifest, members
