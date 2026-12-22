"""Discardable block and proof analysis data. Never read by proof verification."""

from __future__ import annotations

import sqlite3
import struct
import zlib
from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from itertools import chain
from pathlib import Path
from typing import Literal

from skfd.core.proof_steps import named_steps

# Bump for changes to compressed_indices, slot semantics or storage format.
_DATABASE = "skfd-slots-v1.sqlite3"
_LIMIT = 65536
_MAX_RECORD = 256 * 1024
_MAX_BLOCK = 2 * 1024 * 1024
_BLOCK_BUDGET = 128 * 1024 * 1024
_FRAME_BUDGET = 64 * 1024 * 1024
_GRAPH_BUDGET = 32 * 1024 * 1024
_DOC_BUDGET = 16 * 1024 * 1024
_STATIC_BUDGET = 24 * 1024 * 1024
# Use distinct BLOB prefixes for pack bands and optional projections.
# Older exact column keys have length 32. No schema change is needed.
_PACK_PREFIX = b"skfd.static.pack.1\0"
_PACK_BANDS = 4
_PROJECTION_PREFIX = b"skfd.static.projection.1\0"
_PROJECTION_LIMIT = 128
# Bound the work done for headroom alone, including when a previous
# transaction already shed the last pack. The hard byte limit always wins.
_RESERVE_ROWS = 128
_Table = Literal["blocks_v1", "graph_v1", "docs_v1", "static_v1"]


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    writes: int = 0
    errors: int = 0
    evictions: int = 0
    provider_hits: int = 0
    provider_misses: int = 0
    block_hits: int = 0
    block_misses: int = 0
    block_writes: int = 0
    block_evictions: int = 0
    block_fallbacks: int = 0
    scope_misses: int = 0
    frames_reused: int = 0
    frames_built: int = 0
    frame_checks: int = 0
    frames_rebound: int = 0
    frame_writes: int = 0
    frame_evictions: int = 0
    calls_reused: int = 0
    calls_built: int = 0
    binding_misses: int = 0
    graph_reused: int = 0
    graph_built: int = 0
    graph_writes: int = 0
    graph_evictions: int = 0
    texts_scanned: int = 0
    texts_reused: int = 0
    descriptions_shared: int = 0
    targets_checked: int = 0
    targets_reused: int = 0
    doc_writes: int = 0
    doc_evictions: int = 0
    static_blocks_reused: int = 0
    static_guard_misses: int = 0
    static_bodies_checked: int = 0
    static_bodies_reused: int = 0
    static_proofs_checked: int = 0
    static_proofs_reused: int = 0
    static_proofs_rebound: int = 0
    static_proofs_guarded: int = 0
    static_reader_hits: int = 0
    static_layout_hits: int = 0
    static_proofs_indexed: int = 0
    static_pairs_indexed: int = 0
    static_locator_entries: int = 0
    static_locator_buckets: int = 0
    static_digest_pages: int = 0
    static_predicted_rows: int = 0
    static_replayed_rows: int = 0
    static_route_reads: int = 0
    static_route_entries: int = 0
    static_route_hits: int = 0
    static_routes_written: int = 0
    static_projection_rows: int = 0
    static_projection_candidates: int = 0
    static_projection_pairs: int = 0
    static_projection_hits: int = 0
    static_projection_bytes: int = 0
    static_projection_writes: int = 0
    static_projection_write_bytes: int = 0
    static_projection_evictions: int = 0
    static_pair_streams: int = 0
    static_pair_rows: int = 0
    static_joint_streams: int = 0
    static_joint_mixed: int = 0
    static_joint_names: int = 0
    static_joint_rows: int = 0
    static_joint_pairs: int = 0
    static_band_skips: int = 0
    static_band_wraps: int = 0
    static_pack_reads: int = 0
    static_pack_bytes: int = 0
    static_pack_hits: int = 0
    static_packs_written: int = 0
    static_columns_packed: int = 0
    static_pack_evictions: int = 0
    static_eviction_batches: int = 0
    static_segments_written: int = 0
    static_columns_written: int = 0
    static_column_reads: int = 0
    static_column_pairs: int = 0
    static_column_bytes: int = 0
    static_dense_scans: int = 0
    static_row_pages: int = 0
    static_rows_reused: int = 0
    static_row_pairs: int = 0
    static_read_bytes: int = 0
    static_write_bytes: int = 0
    static_name_checks: int = 0
    static_writes: int = 0
    static_evictions: int = 0
    static_budget_scans: int = 0
    static_reclaimed_bytes: int = 0


def _trim(
    db: sqlite3.Connection,
    table: _Table | Literal["frames_v1"],
    budget: int,
) -> int:
    return db.execute(
        f"DELETE FROM {table} WHERE rowid IN ("
        "SELECT id FROM (SELECT rowid AS id,"
        " sum(length(value)) OVER (ORDER BY rowid DESC) AS used"
        f" FROM {table}) WHERE used > ?)",
        (budget,),
    ).rowcount


def _shed_packs(db: sqlite3.Connection, band: int, limit: int) -> tuple[int, int]:
    """Drop oldest pages in one band, with a single range delete."""
    bounds = (
        _PACK_PREFIX + bytes([band]),
        _PACK_PREFIX + bytes([band + 1]),
        len(_PACK_PREFIX) + 1 + 32,
    )
    clause = "key >= ? AND key < ? AND length(key)=?"
    rows = db.execute(
        f"SELECT rowid,length(value) FROM static_v1 WHERE {clause} ORDER BY rowid",
        bounds,
    )
    cutoff = None
    freed = 0
    for rowid, size in rows:
        cutoff = rowid
        freed += size
        if freed >= limit:
            break
    rows.close()
    if cutoff is None:
        return 0, 0
    removed = db.execute(
        f"DELETE FROM static_v1 WHERE {clause} AND rowid<=?", (*bounds, cutoff)
    ).rowcount
    return removed, freed


def _shed_projections(
    db: sqlite3.Connection, stats: CacheStats, *, pressure: bool
) -> tuple[int, int]:
    """Bound optional view fragments and release them before any R13 fact."""
    prefix = _PROJECTION_PREFIX
    bounds = (prefix, prefix[:-1] + b"\1", len(prefix) + 32)
    clause = "key >= ? AND key < ? AND length(key)=?"
    # At capacity make room for the next quarter in one range deletion.
    keep = 0 if pressure else _PROJECTION_LIMIT * 3 // 4
    rows = db.execute(
        f"SELECT rowid,length(value) FROM static_v1 WHERE {clause} "
        "ORDER BY rowid DESC LIMIT -1 OFFSET ?",
        (*bounds, keep),
    ).fetchall()
    if not rows or (not pressure and len(rows) + keep <= _PROJECTION_LIMIT):
        return 0, 0
    count = db.execute(
        f"DELETE FROM static_v1 WHERE {clause} AND rowid<=?", (*bounds, rows[0][0])
    ).rowcount
    stats.static_projection_evictions += count
    stats.static_eviction_batches += 1
    return count, sum(size for _, size in rows)


def _trim_static(db: sqlite3.Connection, stats: CacheStats) -> tuple[int, int]:
    """Charge new values transactionally, including writes from older clients.

    Deletes and overwrites can only overstate this upper bound. Reconcile
    before evicting. Bootstrap on the first write, never on a read-only hit.
    """
    row = db.execute(
        "SELECT charged FROM static_budget_v1 WHERE id=1 AND "
        "(SELECT count(*) FROM sqlite_master WHERE type='trigger' AND "
        "tbl_name='static_v1' AND name IN ('static_charge_INSERT','static_charge_UPDATE'))=2"
    ).fetchone()
    if row is not None and type(row[0]) is int and 0 <= row[0] <= _STATIC_BUDGET:
        if stats.static_projection_writes:
            # Deletions conservatively leave the ledger overcharged.
            return _shed_projections(db, stats, pressure=False)
        return 0, 0
    for op in ("INSERT", "UPDATE"):
        db.execute(
            f"CREATE TRIGGER IF NOT EXISTS static_charge_{op} AFTER {op} ON static_v1 "
            "BEGIN UPDATE static_budget_v1 SET charged=charged+length(new.value) "
            "WHERE id=1; END"
        )
    stats.static_budget_scans += 1
    used = db.execute(
        "SELECT coalesce(sum(length(value)),0) FROM static_v1"
    ).fetchone()[0]
    local_count = local_bytes = 0
    if used > _STATIC_BUDGET or stats.static_projection_writes:
        local_count, local_bytes = _shed_projections(
            db, stats, pressure=used > _STATIC_BUDGET
        )
        used -= local_bytes
    freed = count = 0
    target = _STATIC_BUDGET * 7 // 8
    if used > _STATIC_BUDGET:
        # Leave some headroom for subsequent edits. Preserve a single
        # unusually large newest record if it fits the hard limit.
        # Take the reserve only within the last necessary cost band.
        # Never enter a more expensive band just to fill the reserve.
        for band in range(_PACK_BANDS):
            removed, size = _shed_packs(db, band, used - freed - target)
            count += removed
            freed += size
            stats.static_pack_evictions += removed
            stats.static_eviction_batches += bool(removed)
            if used - freed <= _STATIC_BUDGET:
                break
    if used - freed > _STATIC_BUDGET:
        if freed:
            # Cheap pages were exhausted. Sacrifice only what is still
            # required from the core, without another reserve.
            target = _STATIC_BUDGET
        cursor = db.execute("SELECT rowid,length(value) FROM static_v1 ORDER BY rowid")
        cutoff = None
        for removed_core, (rowid, size) in enumerate(cursor):
            remaining = used - freed
            if remaining <= target or (
                remaining <= _STATIC_BUDGET
                and (remaining == size or removed_core >= _RESERVE_ROWS)
            ):
                break
            cutoff = rowid
            freed += size
        cursor.close()
        count += db.execute("DELETE FROM static_v1 WHERE rowid<=?", (cutoff,)).rowcount
        stats.static_eviction_batches += 1
    db.execute("INSERT OR REPLACE INTO static_budget_v1 VALUES (1,?)", (used - freed,))
    return count + local_count, freed + local_bytes


@dataclass
class AnalysisCache:
    """Explicit private cache. Counters cover all sessions on this handle."""

    directory: Path
    stats: CacheStats = field(default_factory=CacheStats, init=False)

    @contextmanager
    def session(self) -> Iterator[_Session]:
        db: sqlite3.Connection | None = None
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            db = sqlite3.connect(self.directory / _DATABASE, timeout=0.1)
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA cache_size=-8192")
            db.execute(
                "CREATE TABLE IF NOT EXISTS slots "
                "(key BLOB UNIQUE NOT NULL, value BLOB NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS blocks_v1 "
                "(key BLOB UNIQUE NOT NULL, value BLOB NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS frames_v1 "
                "(key BLOB UNIQUE NOT NULL, value BLOB NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS graph_v1 "
                "(key BLOB UNIQUE NOT NULL, value BLOB NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS docs_v1 "
                "(key BLOB UNIQUE NOT NULL, value BLOB NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS static_v1 "
                "(key BLOB UNIQUE NOT NULL, value BLOB NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS static_budget_v1 "
                "(id INTEGER PRIMARY KEY, charged INTEGER NOT NULL)"
            )
            db.execute("BEGIN")
        except (OSError, sqlite3.Error):
            self.stats.errors += 1
            if db is not None:
                db.close()
            db = None

        try:
            before = (
                self.stats.writes,
                self.stats.block_writes,
                self.stats.frame_writes,
                self.stats.graph_writes,
                self.stats.doc_writes,
                self.stats.static_writes,
            )
            yield _Session(db, self.stats)
            if db is not None and before != (
                self.stats.writes,
                self.stats.block_writes,
                self.stats.frame_writes,
                self.stats.graph_writes,
                self.stats.doc_writes,
                self.stats.static_writes,
            ):
                projections = self.stats.static_projection_evictions
                packed = self.stats.static_pack_evictions
                batches = self.stats.static_eviction_batches
                try:
                    removed = 0
                    if before[0] != self.stats.writes:
                        removed = db.execute(
                            "DELETE FROM slots WHERE rowid <= "
                            "(SELECT rowid FROM slots ORDER BY rowid DESC LIMIT 1 OFFSET ?)",
                            (_LIMIT,),
                        ).rowcount
                    blocks = frames = pages = notes = checks = freed = 0
                    if before[1] != self.stats.block_writes:
                        blocks = _trim(db, "blocks_v1", _BLOCK_BUDGET)
                    if before[2] != self.stats.frame_writes:
                        frames = _trim(db, "frames_v1", _FRAME_BUDGET)
                    if before[3] != self.stats.graph_writes:
                        pages = _trim(db, "graph_v1", _GRAPH_BUDGET)
                    if before[4] != self.stats.doc_writes:
                        notes = _trim(db, "docs_v1", _DOC_BUDGET)
                    if before[5] != self.stats.static_writes:
                        checks, freed = _trim_static(db, self.stats)
                    db.commit()
                    self.stats.evictions += removed
                    self.stats.block_evictions += blocks
                    self.stats.frame_evictions += frames
                    self.stats.graph_evictions += pages
                    self.stats.doc_evictions += notes
                    self.stats.static_evictions += checks
                    self.stats.static_reclaimed_bytes += freed
                except sqlite3.Error:
                    self.stats.static_projection_evictions = projections
                    self.stats.static_pack_evictions = packed
                    self.stats.static_eviction_batches = batches
                    self.stats.errors += 1
        finally:
            if db is not None:
                db.close()


def _read(key: bytes, record: object, size: int) -> list[tuple[int, int]] | None:
    if not isinstance(record, bytes) or len(record) > _MAX_RECORD:
        return None
    raw = record[32:]
    if sha256(key + raw).digest() != record[:32]:
        return None
    if len(raw) % 8 or len(raw) > size * 8:
        return None
    pairs: list[tuple[int, int]] = list(struct.iter_unpack("<II", raw))
    if any(i >= size or not n for i, n in pairs):
        return None
    return pairs


class _Session:
    def __init__(self, db: sqlite3.Connection | None, stats: CacheStats) -> None:
        self.db = db
        self.stats = stats

    def read_frame(self, key: bytes) -> bytes | None:
        if self.db is None:
            return None
        try:
            row = self.db.execute(
                "SELECT value FROM frames_v1 WHERE key=? AND length(value)<=?",
                (key, _MAX_RECORD),
            ).fetchone()
            if row is None:
                return None
            record = row[0]
            if (
                isinstance(record, bytes)
                and sha256(key + record[32:]).digest() == record[:32]
            ):
                return record[32:]
        except sqlite3.Error:
            self.db = None
        self.stats.errors += 1
        return None

    def write_frame(self, key: bytes, raw: bytes) -> None:
        if self.db is None or len(raw) + 32 > _MAX_RECORD:
            return
        try:
            self.db.execute(
                "INSERT OR REPLACE INTO frames_v1(key, value) VALUES (?, ?)",
                (key, sha256(key + raw).digest() + raw),
            )
            self.stats.frame_writes += 1
        except sqlite3.Error:
            self.stats.errors += 1
            self.db = None

    def read_block(self, key: bytes, *, table: _Table = "blocks_v1") -> bytes | None:
        if self.db is None:
            return None
        try:
            row = self.db.execute(
                f"SELECT value FROM {table} WHERE key=? AND length(value)<=?",
                (key, _MAX_BLOCK + 32),
            ).fetchone()
            if row is None:
                return None
            record = row[0]
            if (
                isinstance(record, bytes)
                and sha256(key + record[32:]).digest() == record[:32]
            ):
                decoder = zlib.decompressobj()
                raw = decoder.decompress(record[32:], _MAX_BLOCK + 1)
                if decoder.eof and not decoder.unused_data and len(raw) <= _MAX_BLOCK:
                    if table == "static_v1":
                        self.stats.static_read_bytes += len(record)
                    return raw
        except sqlite3.Error:
            self.db = None
        except zlib.error:
            pass
        self.stats.errors += 1
        return None

    def write_block(
        self, key: bytes, raw: bytes, *, table: _Table = "blocks_v1"
    ) -> None:
        if self.db is None or len(raw) > _MAX_BLOCK:
            return
        payload = zlib.compress(raw, level=1)
        if len(payload) > _MAX_BLOCK:
            return
        try:
            self.db.execute(
                f"INSERT OR REPLACE INTO {table}(key, value) VALUES (?, ?)",
                (key, sha256(key + payload).digest() + payload),
            )
            if table == "static_v1":
                self.stats.static_writes += 1
                self.stats.static_write_bytes += len(payload) + 32
            elif table == "docs_v1":
                self.stats.doc_writes += 1
            elif table == "graph_v1":
                self.stats.graph_writes += 1
            else:
                self.stats.block_writes += 1
        except sqlite3.Error:
            self.stats.errors += 1
            self.db = None

    def _histogram(self, size: int, parts: Sequence[str]) -> list[tuple[int, int]]:
        key = sha256(size.to_bytes(8, "big") + "".join(parts).encode()).digest()
        if self.db is not None:
            try:
                row = self.db.execute(
                    "SELECT value FROM slots WHERE key=?", (key,)
                ).fetchone()
                if row is not None:
                    parsed = _read(key, row[0], size)
                    if parsed is not None:
                        self.stats.hits += 1
                        return parsed
                    self.stats.errors += 1
            except sqlite3.Error:
                self.stats.errors += 1
                self.db = None
        self.stats.misses += 1
        # Use the same decoder with ordinal labels. It validates recalls and Z.
        pairs = list(Counter(named_steps(range(size), parts)).items())
        if self.db is not None:
            if (
                len(pairs) * 8 + 32 > _MAX_RECORD
                or size > 0xFFFFFFFF
                or sum(map(len, parts)) > 0xFFFFFFFF
            ):
                return pairs
            raw = struct.pack(f"<{2 * len(pairs)}I", *chain.from_iterable(pairs))
            record = sha256(key + raw).digest() + raw
            try:
                self.db.execute(
                    "INSERT OR REPLACE INTO slots(key, value) VALUES (?, ?)",
                    (key, record),
                )
                self.stats.writes += 1
            except sqlite3.Error:
                self.stats.errors += 1
                self.db = None
        return pairs

    def counts(
        self, slots: Sequence[str | None], parts: Sequence[str]
    ) -> dict[str, int]:
        result: dict[str, int] = {}
        for index, count in self._histogram(len(slots), parts):
            name = slots[index]
            if name is not None:
                result[name] = result.get(name, 0) + count
        return result
