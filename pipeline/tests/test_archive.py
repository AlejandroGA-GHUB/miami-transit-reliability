import hashlib
import io
import os
import tarfile
from datetime import UTC, datetime

import pytest
import zstandard

from transit_pipeline.archive import MANIFEST_NAME, Member, build_archive, read_archive


def members(n: int = 3) -> list[Member]:
    return [
        Member(
            f"{h:02d}0000.pb",
            f"raw/miami/vehicle-positions/2026-11-17/{h:02d}0000.pb",
            os.urandom(64) + b"shared-tail" * 50,
            "application/x-protobuf",
            {"status": "200", "bytes": "614"},
        )
        for h in range(n)
    ]


def test_round_trip_preserves_bodies_and_metadata() -> None:
    src = members()
    manifest, out = read_archive(build_archive("miami", "vehicle-positions", "2026-11-17", src, level=3))
    assert [m.name for m in out] == [m.name for m in src]
    for a, b in zip(src, out, strict=True):
        assert (a.key, a.body, a.content_type, a.metadata) == (b.key, b.body, b.content_type, b.metadata)
    assert manifest["count"] == 3
    assert manifest["members"][0]["sha256"] == hashlib.sha256(src[0].body).hexdigest()


def test_archive_is_byte_identical_regardless_of_input_order() -> None:
    src = members(5)
    a = build_archive("miami", "trip-updates", "2026-11-17", src, level=3)
    b = build_archive("miami", "trip-updates", "2026-11-17", list(reversed(src)), level=3)
    assert a == b


def test_archive_is_a_standard_tar_zst_with_manifest_first() -> None:
    data = build_archive("miami", "trip-updates", "2026-11-17", members(2), level=3)
    raw = zstandard.ZstdDecompressor().decompress(data)  # default decoder settings suffice
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        names = tar.getnames()
        assert names == [MANIFEST_NAME, "000000.pb", "010000.pb"]
        assert tar.getmember("010000.pb").mtime == datetime(2026, 11, 17, 1, tzinfo=UTC).timestamp()


def test_rejects_duplicate_names() -> None:
    m = members(1)[0]
    with pytest.raises(ValueError, match="duplicate"):
        build_archive("miami", "trip-updates", "2026-11-17", [m, m], level=3)


def test_detects_corrupted_member() -> None:
    data = build_archive("miami", "vehicle-positions", "2026-11-17", members(2), level=3)
    raw = bytearray(zstandard.ZstdDecompressor().decompress(data))
    # Flip a byte inside the last member's body (the tail of the tar, before end-of-archive padding).
    idx = raw.rfind(b"shared-tail")
    raw[idx] ^= 0xFF
    tampered = zstandard.ZstdCompressor(level=3).compress(bytes(raw))
    with pytest.raises(ValueError, match="checksum mismatch"):
        read_archive(tampered)
