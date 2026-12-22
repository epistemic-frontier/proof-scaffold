"""R13 physical reclamation, integrity boundaries and collision handling."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path

import pytest
from skfd.analysis import AnalysisCache, cache
from skfd.interop import static_storage as store
from skfd.interop.static_index import ReaderIndex, View, _digest_key


def test_block_cost_not_just_reader_count(tmp_path: Path) -> None:
    # Equal reader counts. One name touches two blocks with a combined
    # 8192 headers. Two occurrences in the other name's block count once.
    handle = AnalysisCache(tmp_path)
    with handle.session() as db:
        index = ReaderIndex(db)
        for start in (0, 4096):
            rows = {i: [f"n{start+i}"] for i in range(4096)}
            rows[0].append("across")
            if not start:
                rows[0].append("within")
                rows[1].append("within")
            index.record(
                bytes([start // 4096]),
                b"guard",
                "",
                {},
                [sha256(str(start + i).encode()).digest() for i in rows],
                {},
                rows,
            )
        index.finish()
        assert handle.stats.static_columns_written == 8194
        assert handle.stats.static_columns_packed == 8193
        raw = db.read_block(b"\x00", table="static_v1")
        assert raw is not None
        view = View.load(raw)
        lookup = ReaderIndex(db)
        assert lookup.select(view, {"across"}) == {"across": [0]}
        assert handle.stats.static_pack_reads == 0
        assert lookup.select(view, {"within"}) == {"within": [0, 1]}
        assert handle.stats.static_pack_hits == 1
        assert lookup.select(view, {"n515"}) == {"n515": [515]}
        assert handle.stats.static_column_pairs == 5
        assert handle.stats.static_route_hits == 0
    assert not handle.stats.errors


@pytest.mark.parametrize(
    ("readers", "work", "band"),
    [
        (1, 127, 0),
        (2, 128, 1),
        (2, 511, 1),
        (3, 512, 2),
        (127, 2047, 2),
        (128, 128, 1),
        (511, 8191, 3),
        (512, 512, None),
        (1, 8192, None),
        (1, 2048, 3),
    ],
)
def test_recovery_bands(readers: int, work: int, band: int | None) -> None:
    assert store._band(readers, work) == band


def test_route_collision_must_check_the_entire_digest(tmp_path: Path) -> None:
    left, right, wrong = [b"same" + bytes([i]) * 28 for i in range(3)]
    handle = AnalysisCache(tmp_path)
    with handle.session() as db:
        segment = sha256(b"batch").digest()
        store.Routes(db).publish(segment, [left, right])
        db.write_block(_digest_key(segment, 0), left + right, table="static_v1")
    with handle.session() as db:
        index = ReaderIndex(db)
        assert index.locate(right) == (segment, 1)
        assert index.locate(wrong) is None
        assert index.locate(left) == (segment, 0)
        assert db.stats.static_route_hits == 2 and db.stats.static_digest_pages == 1
    # Without that page, even an exact short tag has no authority.
    with closing(sqlite3.connect(tmp_path / cache._DATABASE)) as conn:
        conn.execute("DELETE FROM static_v1 WHERE key=?", (_digest_key(segment, 0),))
        conn.commit()
    with handle.session() as db:
        assert ReaderIndex(db).locate(right) is None


def test_pack_collision_unicode_cap_and_missing_page(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(store, "_LARGE", 1)
    monkeypatch.setattr(store, "_PACK_LIMIT", 32)

    def bucket(_segment: bytes, _name: bytes) -> bytes:
        return bytes(32)

    monkeypatch.setattr(store, "_pack_suffix", bucket)
    segment = bytes(32)
    source = {
        "α": [0, 1],
        "ab": [1],
        "oversized" + 100 * "x": [1],
        "common": list(range(128)),
    }
    handle = AnalysisCache(tmp_path)
    with handle.session() as db:
        store.write_columns(db, segment, source, dict.fromkeys(source, 2))
        assert (
            db.stats.static_columns_packed == 2 and db.stats.static_packs_written == 1
        )
        index = ReaderIndex(db)
        for name, values in source.items():
            assert index._column(segment.hex(), name) == tuple(values)
        assert index._column(segment.hex(), "a") is None
        assert db.stats.static_pack_hits == 2
        assert db.stats.static_column_pairs == 132
    with closing(sqlite3.connect(tmp_path / cache._DATABASE)) as conn:
        key = store._pack_key(bytes(32), 0)
        assert (
            conn.execute(
                "UPDATE static_v1 SET value=x'00' WHERE key=?", (key,)
            ).rowcount
            == 1
        )
        conn.commit()
    with handle.session() as db:
        index = ReaderIndex(db)
        assert index._column(segment.hex(), "α") is None
        assert index._column(segment.hex(), "common") == tuple(range(128))
        assert db.stats.errors == 1


def test_discard_a_cheaper_band_before_an_old_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = AnalysisCache(tmp_path)
    low = [store._pack_key(bytes([i]) * 32, 0) for i in range(4)]
    middle = store._pack_key(bytes(32), 1)
    high = store._pack_key(bytes(32), 2)
    with source.session() as db:
        for key in [b"guard", high, middle, *low]:
            db.write_block(key, b"x", table="static_v1")
    size = source.stats.static_write_bytes // 7
    monkeypatch.setattr(cache, "_STATIC_BUDGET", 4 * size)
    handle = AnalysisCache(tmp_path)
    with handle.session() as db:
        db.write_block(b"new", b"x", table="static_v1")
    # The first band suffices for the hard limit. No need to sacrifice
    # the next band for the extra reserve.
    assert handle.stats.static_pack_evictions == handle.stats.static_evictions == 4
    assert handle.stats.static_reclaimed_bytes == 4 * size
    assert handle.stats.static_eviction_batches == 1
    with handle.session() as db:
        for key in (middle, high, b"guard", b"new"):
            assert db.read_block(key, table="static_v1") == b"x"
        assert all(db.read_block(k, table="static_v1") is None for k in low)
    monkeypatch.setattr(cache, "_STATIC_BUDGET", size)
    small = AnalysisCache(tmp_path)
    with small.session() as db:
        db.write_block(b"last", b"x", table="static_v1")
    assert small.stats.static_pack_evictions == 2
    assert (
        small.stats.static_evictions == 4 and small.stats.static_eviction_batches == 3
    )
    with small.session() as db:
        assert db.read_block(b"last", table="static_v1") == b"x"


def test_new_route_can_lose_its_page_without_hiding_older_candidate(
    tmp_path: Path,
) -> None:
    digest = sha256(b"same proof").digest()
    handle = AnalysisCache(tmp_path)
    new, old = [sha256(s).digest() for s in (b"new", b"old")]
    with handle.session() as db:
        store.Routes(db).publish(old, [digest])
        db.write_block(_digest_key(old, 0), digest, table="static_v1")
    with handle.session() as db:
        store.Routes(db).publish(new, [digest])
    with handle.session() as db:
        assert store.Routes(db).candidates(digest) == [(new, 0), (old, 0)]
        assert ReaderIndex(db).locate(digest) == (old, 0)


def test_failed_commit_does_not_report_reclaimed_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    handle = AnalysisCache(tmp_path)
    key = store._pack_key(bytes(32), 0)
    with handle.session() as db:
        db.write_block(key, b"one", table="static_v1")
    monkeypatch.setattr(cache, "_STATIC_BUDGET", handle.stats.static_write_bytes)
    with handle.session() as db:
        assert db.db is not None
        db.db.execute(
            "CREATE TEMP TRIGGER fail_after_trim BEFORE INSERT ON static_budget_v1 "
            "BEGIN SELECT RAISE(ABORT, 'no ledger update'); END"
        )
        db.write_block(b"new", b"two", table="static_v1")
    assert handle.stats.errors == 1
    assert (
        handle.stats.static_pack_evictions == handle.stats.static_eviction_batches == 0
    )
    assert handle.stats.static_evictions == handle.stats.static_reclaimed_bytes == 0
    with handle.session() as db:
        assert db.read_block(key, table="static_v1") == b"one"
        assert db.read_block(b"new", table="static_v1") is None


def test_separate_pressure_after_last_pack_bounds_fifo_reserve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    handle = AnalysisCache(tmp_path)
    core = [sha256(str(i).encode()).digest() for i in range(40)]
    with handle.session() as db:
        for key in core:
            db.write_block(key, b"x", table="static_v1")
        db.write_block(store._pack_key(bytes(32), 0), b"x", table="static_v1")
    size = handle.stats.static_write_bytes // 41
    monkeypatch.setattr(cache, "_STATIC_BUDGET", 41 * size)
    monkeypatch.setattr(cache, "_RESERVE_ROWS", 2)
    with handle.session() as db:
        db.write_block(b"first", b"x", table="static_v1")
    assert handle.stats.static_evictions == handle.stats.static_pack_evictions == 1
    for i, necessary in enumerate((1, 5)):
        writer = AnalysisCache(tmp_path)
        with writer.session() as db:
            # After the first FIFO pass there is one free record.
            for j in range(necessary + i):
                db.write_block(f"{i}/{j}".encode(), b"x", table="static_v1")
        assert writer.stats.static_evictions == max(2, necessary)
        assert not writer.stats.static_pack_evictions
        assert writer.stats.static_eviction_batches == 1
    with handle.session() as db:
        assert db.read_block(core[6], table="static_v1") is None
        assert db.read_block(core[7], table="static_v1") == b"x"
