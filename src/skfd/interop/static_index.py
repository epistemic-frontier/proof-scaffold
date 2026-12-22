"""Immutable proof rows and independently addressable written-name columns."""

from __future__ import annotations

import json
import struct
from bisect import bisect_left
from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from itertools import accumulate, pairwise

from skfd.analysis.cache import _PACK_BANDS, _PROJECTION_PREFIX, _Session

from .static_storage import (
    _LARGE,
    _band,
    Ref as Ref,
    Routes,
    _column_key as _column_key,
    _encode,
    packed_column,
    write_columns,
)

# A segment is the ordered sequence of new, clean proof digests in a batch.
# Native blocks are bounded to 512 KiB and always fit in one fresh batch.
_LIMIT = 1 << 16
_BATCH_BYTES = 16 * 1024 * 1024
_PAGE = 64
# Limit optional persistent repairs and per-walk tracking of requested names.
_MAX_POSITIONS = 64
_REPAIRS_PER_WALK = 16
_RECENT_NAMES = 64
Span = tuple[str, int, int]


def _projection_key(view_key: bytes, name: str) -> bytes:
    return _PROJECTION_PREFIX + sha256(view_key + name.encode()).digest()


def _prefix(digest: bytes) -> int:
    # See the #5436 bucket size sweep in benchmarks/project033.
    return int.from_bytes(digest[:2], "big") >> 4


def _locator_key(prefix: int) -> bytes:
    return sha256(b"skfd.static.rows.2\0" + prefix.to_bytes(2, "big")).digest()


def _digest_key(segment: bytes, page: int) -> bytes:
    return sha256(
        b"skfd.static.digests.1\0" + segment + struct.pack("<I", page)
    ).digest()


@dataclass
class View:
    """The projection of immutable segments into one proof sequence."""

    body: str
    layout: str
    declarations: dict[str, str]
    spans: list[Span]
    # Only mixed segments need explicit coverage. A missing required column
    # means eviction, never a proof that no reader exists.
    owners: dict[str, list[str]]

    def encode(self, segment: bytes) -> bytes:
        data = segment.hex()
        spans = [(s or data, start, size) for s, start, size in self.spans]
        owners = {s or data: names for s, names in self.owners.items()}
        return json.dumps(
            [self.body, self.layout, self.declarations, spans, owners],
            separators=(",", ":"),
        ).encode()

    @classmethod
    def load(cls, raw: bytes) -> View:
        return cls(*json.loads(raw))

    def rows(self) -> list[Ref]:
        return [
            (bytes.fromhex(s), i)
            for s, start, size in self.spans
            for i in range(start, start + size)
        ]


class ReaderIndex:
    """One native walk. All references point directly to immutable rows."""

    def __init__(self, db: _Session) -> None:
        self.db = db
        self._routes = Routes(db)
        self._guards: dict[bytes, bytes] = {}
        self._guard_bytes = 0
        self._costs: dict[str, int] = {}
        self._locations: dict[int, dict[bytes, Ref]] = {}
        self._legacy: dict[int, set[bytes]] = {}
        self._updated: set[int] = set()
        self._columns: OrderedDict[bytes, tuple[int, ...]] = OrderedDict()
        self._deferred: OrderedDict[str, int] = OrderedDict()
        self._repairs = 0
        self._pages: OrderedDict[bytes, bytes] = OrderedDict()
        self._pending: dict[bytes, View] = {}
        self._digests: list[bytes] = []
        self._bytes = 0
        self._postings: dict[str, list[int]] = {}

    def _bucket(self, prefix: int) -> dict[bytes, Ref]:
        if prefix not in self._locations:
            data = self.db.read_block(_locator_key(prefix), table="static_v1") or b""
            self.db.stats.static_locator_buckets += 1
            self.db.stats.static_locator_entries += len(data) // 66
            self._locations[prefix] = {
                digest: (segment, i)
                for digest, segment, i in struct.iter_unpack("<32s32sH", data)
            }
        return self._locations[prefix]

    def locate(self, digest: bytes) -> Ref | None:
        point = self._bucket(_prefix(digest)).get(digest)
        if point is not None:
            return point
        for candidate in self._routes.candidates(digest):
            if self._matches(candidate, digest):
                self.db.stats.static_route_hits += 1
                return candidate
        return None

    def _matches(self, ref: Ref, digest: bytes) -> bool:
        segment, i = ref
        key = _digest_key(segment, i // _PAGE)
        page = self._pages.get(key)
        if page is None:
            page = self.db.read_block(key, table="static_v1") or b""
            self.db.stats.static_digest_pages += bool(page)
            self._pages[key] = page
            if len(self._pages) > 8:
                self._pages.popitem(last=False)
        else:
            self._pages.move_to_end(key)
        return page.startswith(digest, (i % _PAGE) * 32)

    def locations(self, digests: list[bytes]) -> list[Ref | None]:
        """Use a point lookup as an anchor. Order alone is never evidence."""
        result: list[Ref | None] = []
        previous: Ref | None = None
        misses = 0
        for digest in digests:
            if misses < 2 and previous is not None:
                segment, i = previous
                i += 1
                if self._matches((segment, i), digest):
                    self.db.stats.static_predicted_rows += 1
                    misses = 0
                    previous = (segment, i)
                    result.append(previous)
                    continue
                misses += 1
            current = self.locate(digest)
            # After two mismatches wait for two adjacent point hits before
            # trying again. A random permutation rarely benefits from pages.
            if (
                misses
                and current
                and previous
                and current == (previous[0], previous[1] + 1)
            ):
                misses = 0
            previous = current
            result.append(current)
        return result

    def legacy(self, digest: bytes) -> bool:
        """The R9 syntax buckets remain valid on an upgrade."""
        prefix = digest[0]
        if prefix not in self._legacy:
            key = sha256(b"skfd.static.syntax.1\0" + bytes([prefix])).digest()
            data = self.db.read_block(key, table="static_v1") or b""
            self._legacy[prefix] = {data[i : i + 32] for i in range(0, len(data), 32)}
        return digest in self._legacy[prefix]

    def _column(
        self, segment: str, name: str, *, packed: bool = True, first: int = 0
    ) -> tuple[int, ...] | None:
        source = bytes.fromhex(segment)
        key = _column_key(source, name)
        values = self._columns.get(key)
        if values is not None:
            self._columns.move_to_end(key)
            return values
        stats = self.db.stats
        before = stats.static_read_bytes
        raw = self.db.read_block(key, table="static_v1")
        if raw is None:
            if not packed:
                return None
            raw = packed_column(self.db, source, name, first)
            if raw is None:
                return None
        values = tuple(accumulate(struct.unpack(f"<{len(raw) // 2}H", raw)))
        stats.static_column_reads += 1
        stats.static_column_pairs += len(values)
        stats.static_column_bytes += stats.static_read_bytes - before
        self._columns[key] = values
        if len(self._columns) > 16:
            self._columns.popitem(last=False)
        return values

    def select(
        self, view: View, suspect: set[str], *, packed: bool = True, first: int = 0
    ) -> dict[str, list[int]] | None:
        """Project only suspect columns. Never expose deleted rows or old order."""
        found: dict[str, list[int]] = {}
        if not suspect:
            return found
        relevant = {s: suspect.intersection(names) for s, names in view.owners.items()}
        offset = 0
        for s, start, size in view.spans:
            for name in relevant.get(s, suspect):
                values = self._column(s, name, packed=packed, first=first)
                if values is None:
                    return None
                left = bisect_left(values, start)
                right = bisect_left(values, start + size, left)
                if left < right:
                    delta = offset - start
                    found.setdefault(name, []).extend(
                        i + delta for i in values[left:right]
                    )
            offset += size
        return found if found.keys() == suspect else None

    def first_pair(self, names: set[str], size: int) -> bool:
        """Let the first pair share one token pass. Promote repeats."""
        if not names.isdisjoint(self._deferred):
            return False
        for name in sorted(names):
            self.defer(name, size)
        return True

    def defer(self, name: str, size: int) -> None:
        """Remember the cost of one unresolved block, bounded per walk."""
        self._deferred[name] = size
        if len(self._deferred) > _RECENT_NAMES:
            self._deferred.popitem(last=False)

    def shared(self, view: View, name: str, size: int) -> dict[str, list[int]] | None:
        """Estimate the pack band on the second unresolved request."""
        previous = self._deferred.get(name)
        if previous is None:
            self.defer(name, size)
        elif previous:
            # Zero suppresses repeated attempts after an unsuccessful search.
            # Successful columns serve subsequent requests from memory.
            self._deferred[name] = 0
            band = _band(0, previous + size)
            first = _PACK_BANDS - 1 if band is None else band
            return self.select(view, {name}, first=first)
        return None

    def projection(self, key: bytes, name: str, size: int) -> list[int] | None:
        """Only a certified, identical proof sequence can use these ordinals."""
        stats = self.db.stats
        before = stats.static_read_bytes
        raw = self.db.read_block(_projection_key(key, name), table="static_v1")
        if raw is None:
            return None
        stats.static_projection_bytes += stats.static_read_bytes - before
        if 0 < len(raw) <= 2 * _MAX_POSITIONS and len(raw) % 2 == 0:
            values = list(accumulate(struct.unpack(f"<{len(raw)//2}H", raw)))
            if values[-1] < size and all(a < b for a, b in pairwise(values)):
                stats.static_projection_hits += 1
                return values
        stats.errors += 1
        return None

    def remember(self, key: bytes, name: str, values: list[int]) -> None:
        """Memoize a sparse derivative of a clean view, never a verdict."""
        if (
            self._repairs >= _REPAIRS_PER_WALK
            or not 0 < len(values) <= _MAX_POSITIONS
            or values[-1] >= 1 << 16
        ):
            return
        self._repairs += 1
        stats = self.db.stats
        before = stats.static_writes
        written = stats.static_write_bytes
        self.db.write_block(
            _projection_key(key, name), _encode(values), table="static_v1"
        )
        stats.static_projection_writes += stats.static_writes - before
        stats.static_projection_write_bytes += stats.static_write_bytes - written

    def record(
        self,
        key: bytes,
        body: bytes,
        layout: str,
        declarations: dict[str, str],
        digests: list[bytes],
        refs: dict[int, Ref],
        rows: dict[int, list[str]],
    ) -> None:
        """Append only unavailable rows. A view can select any order or subset."""
        count = len(digests) - len(refs)
        if self._bytes >= _BATCH_BYTES or len(self._digests) + count > _LIMIT:
            self._flush()
            self._write_guards()
        spans: list[Span] = []
        touched: set[str] = set()
        stats = self.db.stats
        for i, digest in enumerate(digests):
            if i not in refs:
                names = rows[i]
                ordinal = len(self._digests)
                refs[i] = (b"", ordinal)
                self._digests.append(digest)
                self._bytes += len(" ".join(names).encode())
                touched.update(names)
                for name in names:
                    self._postings.setdefault(name, []).append(ordinal)
                stats.static_proofs_indexed += 1
                stats.static_pairs_indexed += len(names)
            segment, first = refs[i]
            s = segment.hex()
            if spans and spans[-1][0] == s and spans[-1][1] + spans[-1][2] == first:
                _, start, size = spans[-1]
                spans[-1] = (s, start, size + 1)
            else:
                spans.append((s, first, 1))
        # A missing column forces recovery of all proofs in each affected
        # block, even if several of its readers share that same block.
        for name in touched:
            self._costs[name] = self._costs.get(name, 0) + len(digests)
        owners: dict[str, list[str]] = {}
        if len({s for s, _, _ in spans}) > 1:
            sources: dict[str, set[str]] = {}
            for i, names in rows.items():
                sources.setdefault(refs[i][0].hex(), set()).update(names)
            owners = {s: sorted(names) for s, names in sources.items()}
        view = View(body.hex(), layout, declarations, spans, owners)
        if count:
            self._pending[key] = view
        else:
            self.db.write_block(key, view.encode(b""), table="static_v1")

    def guard(self, key: bytes, data: bytes) -> None:
        """Publish guards after reader data, within a bounded staging window."""
        if self._guard_bytes + len(data) > _BATCH_BYTES or len(self._guards) >= _LIMIT:
            self._write_guards()
        self._guards[key] = data
        self._guard_bytes += len(data)

    def _write_guards(self) -> None:
        for key, data in self._guards.items():
            self.db.write_block(key, data, table="static_v1")
        self._guards.clear()
        self._guard_bytes = 0

    def _flush(self) -> None:
        if not self._digests:
            return
        segment = sha256(b"skfd.static.segment.1\0" + b"".join(self._digests)).digest()
        if len(self._digests) >= _LARGE:
            self._routes.publish(segment, self._digests)
        else:
            for i, digest in enumerate(self._digests):
                self._bucket(_prefix(digest))[digest] = (segment, i)
                self._updated.add(_prefix(digest))
        if len(self._digests) > 1:
            for i in range(0, len(self._digests), _PAGE):
                self.db.write_block(
                    _digest_key(segment, i // _PAGE),
                    b"".join(self._digests[i : i + _PAGE]),
                    table="static_v1",
                )
        write_columns(self.db, segment, self._postings, self._costs)
        for key, view in self._pending.items():
            self.db.write_block(key, view.encode(segment), table="static_v1")
        self.db.stats.static_segments_written += 1
        self._costs.clear()
        self._pending.clear()
        self._digests.clear()
        self._postings.clear()
        self._bytes = 0

    def finish(self) -> None:
        self._flush()
        for prefix in sorted(self._updated):
            entries = self._locations[prefix]
            # Bound individual buckets even after a long edit history.
            latest = list(entries.items())[-1024:]
            self.db.write_block(
                _locator_key(prefix),
                b"".join(struct.pack("<32s32sH", d, s, i) for d, (s, i) in latest),
                table="static_v1",
            )
        self._write_guards()
