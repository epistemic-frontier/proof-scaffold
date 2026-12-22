"""Cost-banded name columns and compact candidate addresses for large batches."""

from __future__ import annotations

import struct
from collections import defaultdict
from hashlib import sha256
from itertools import pairwise

from skfd.analysis.cache import _PACK_BANDS, _PACK_PREFIX, _Session

# One large segment can contain up to 65536 rows. Small edits keep the
# R11 formats, without packing or rewriting old column pages.
_LARGE = 1024
_PACK_LIMIT = 64 * 1024
_HEADER = struct.Struct("<IH")
_ROUTE = struct.Struct("<4s32sH")
_ROUTE_LIMIT = 1024
Ref = tuple[bytes, int]


def _column_key(segment: bytes, name: str) -> bytes:
    return sha256(b"skfd.static.column.2\0" + segment + name.encode()).digest()


def _band(readers: int, recovery: int) -> int | None:
    """Recovery estimates the number of proof headers replayed on a miss."""
    if readers >= 512 or recovery >= 8192:
        return None
    if recovery < 128:
        return 0
    if recovery < 512:
        return 1
    return 2 if recovery < 2048 else 3


def _pack_suffix(segment: bytes, name: bytes) -> bytes:
    bucket = sha256(name).digest()[0] >> 1
    return sha256(segment + bytes([bucket])).digest()


def _pack_key(suffix: bytes, band: int) -> bytes:
    return _PACK_PREFIX + bytes([band]) + suffix


def _encode(values: list[int]) -> bytes:
    gaps = [values[0], *(b - a for a, b in pairwise(values))]
    return struct.pack(f"<{len(gaps)}H", *gaps)


def write_columns(
    db: _Session, segment: bytes, postings: dict[str, list[int]], costs: dict[str, int]
) -> None:
    packs: dict[bytes, bytearray] = defaultdict(bytearray)
    for name, values in postings.items():
        raw = _encode(values)
        band = _band(len(values), costs[name]) if len(postings) >= _LARGE else None
        if band is not None:
            label = name.encode()
            key = _pack_key(_pack_suffix(segment, label), band)
            length = _HEADER.size + len(label) + len(raw)
            if len(packs.get(key, b"")) + length <= _PACK_LIMIT:
                page = packs[key]
                page.extend(_HEADER.pack(len(label), len(values)))
                page.extend(label)
                page.extend(raw)
                db.stats.static_columns_packed += 1
                continue
        db.write_block(_column_key(segment, name), raw, table="static_v1")
    for key, page in packs.items():
        db.write_block(key, bytes(page), table="static_v1")
    db.stats.static_packs_written += len(packs)
    db.stats.static_columns_written += len(postings)


def packed_column(
    db: _Session, segment: bytes, name: str, first: int = 0
) -> bytes | None:
    """Only unpack the selected positions. Hash collisions share a page."""
    label = name.encode()
    suffix = _pack_suffix(segment, label)
    # The observed blocks can come from new views of an old segment.
    # Treat their combined length only as an ordering hint. Wrap around
    # on a miss, including after a hash collision or partial eviction.
    db.stats.static_band_skips += first
    for i in range(_PACK_BANDS):
        band = (first + i) % _PACK_BANDS
        if first and not band:
            db.stats.static_band_wraps += 1
        before = db.stats.static_read_bytes
        page = db.read_block(_pack_key(suffix, band), table="static_v1")
        if page is None:
            continue
        db.stats.static_pack_reads += 1
        db.stats.static_pack_bytes += db.stats.static_read_bytes - before
        offset = 0
        while offset + _HEADER.size <= len(page):
            size, count = _HEADER.unpack_from(page, offset)
            offset += _HEADER.size
            start = offset + size
            end = start + 2 * count
            if end > len(page):
                break
            if size == len(label) and page.startswith(label, offset):
                db.stats.static_pack_hits += 1
                return page[start:end]
            offset = end
    return None


def _route_key(digest: bytes) -> bytes:
    prefix = int.from_bytes(digest[:2], "big") >> 6
    return sha256(b"skfd.static.route.1\0" + prefix.to_bytes(2, "big")).digest()


class Routes:
    """A short tag only suggests an address. The digest page must confirm it."""

    def __init__(self, db: _Session) -> None:
        self.db = db
        self._data: dict[bytes, bytes] = {}

    def _read(self, key: bytes) -> bytes:
        if key not in self._data:
            raw = self.db.read_block(key, table="static_v1") or b""
            if len(raw) % _ROUTE.size:
                self.db.stats.errors += 1
                raw = b""
            self.db.stats.static_route_reads += bool(raw)
            self.db.stats.static_route_entries += len(raw) // _ROUTE.size
            self._data[key] = raw
        return self._data[key]

    def candidates(self, digest: bytes) -> list[Ref]:
        raw = self._read(_route_key(digest))
        tag = digest[:4]
        hits: list[Ref] = []
        offset = raw.find(tag)
        while offset >= 0:
            if offset % _ROUTE.size == 0 and offset + _ROUTE.size <= len(raw):
                _, segment, number = _ROUTE.unpack_from(raw, offset)
                hits.append((segment, number))
            offset = raw.find(tag, offset + 1)
        return hits

    def publish(self, segment: bytes, digests: list[bytes]) -> None:
        groups: dict[bytes, bytearray] = defaultdict(bytearray)
        for i, digest in enumerate(digests):
            groups[_route_key(digest)].extend(_ROUTE.pack(digest[:4], segment, i))
        for key, data in groups.items():
            # Multiple old segments can contain the same proof. Prefer
            # recent candidates without displacing unrelated tag collisions.
            old = self._read(key)
            for tag, source, number in _ROUTE.iter_unpack(old):
                if source != segment:
                    data.extend(_ROUTE.pack(tag, source, number))
                if len(data) >= _ROUTE_LIMIT * _ROUTE.size:
                    break
            raw = bytes(data[: _ROUTE_LIMIT * _ROUTE.size])
            self.db.write_block(key, raw, table="static_v1")
            self._data[key] = raw
        self.db.stats.static_routes_written += len(groups)
