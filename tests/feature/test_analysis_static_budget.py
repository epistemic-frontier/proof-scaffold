"""The private static budget may forget an index, never an input check."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from random import Random

import pytest
from skfd.analysis import AnalysisCache, cache


def write(root: Path, key: bytes, payload: bytes) -> cache.CacheStats:
    handle = AnalysisCache(root)
    with handle.session() as db:
        db.write_block(key, payload, table="static_v1")
    assert not handle.stats.errors
    return handle.stats


def contents(root: Path) -> tuple[int, list[bytes]]:
    with closing(sqlite3.connect(root / cache._DATABASE)) as db:
        rows = db.execute(
            "SELECT key,length(value) FROM static_v1 ORDER BY rowid"
        ).fetchall()
        used = sum(size for _, size in rows)
        upper = db.execute(
            "SELECT charged FROM static_budget_v1 WHERE id=1"
        ).fetchone()[0]
        assert used <= upper <= cache._STATIC_BUDGET
        return used, [key for key, _ in rows]


def test_reconcile_overwrites_before_eviction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = write(tmp_path, b"a", b"x")
    assert first.static_budget_scans == 1
    cost = first.static_write_bytes
    monkeypatch.setattr(cache, "_STATIC_BUDGET", 2 * cost)
    assert not write(tmp_path, b"b", b"x").static_budget_scans
    assert contents(tmp_path) == (2 * cost, [b"a", b"b"])
    overwrite = write(tmp_path, b"a", b"x")
    assert overwrite.static_budget_scans == 1 and not overwrite.static_evictions
    assert contents(tmp_path) == (2 * cost, [b"b", b"a"])
    # More than the small budget triggers a FIFO pass. The newest key fits.
    pressure = write(tmp_path, b"c", b"x")
    assert pressure.static_reclaimed_bytes == 2 * cost
    assert pressure.static_evictions == 2
    assert contents(tmp_path) == (cost, [b"c"])


@pytest.mark.parametrize("remove", ["ledger", "trigger", "entry", "none"])
def test_existing_writer_and_metadata_loss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, remove: str
) -> None:
    first = write(tmp_path, b"a", b"x")
    cost = first.static_write_bytes
    monkeypatch.setattr(cache, "_STATIC_BUDGET", 5 * cost)
    with closing(sqlite3.connect(tmp_path / cache._DATABASE)) as db:
        # R11 did not know the new accounting schema. Its REPLACE pattern
        # must still be charged, even with recursive triggers disabled.
        db.execute("PRAGMA recursive_triggers=OFF")
        db.execute("INSERT OR REPLACE INTO static_v1 VALUES (?,?)", (b"a", b"0" * cost))
        db.execute("UPDATE static_v1 SET value=?", (b"0" * (6 * cost),))
        if remove == "ledger":
            db.execute("DROP TABLE static_budget_v1")
        elif remove == "trigger":
            db.execute("DROP TRIGGER static_charge_INSERT")
            db.execute("UPDATE static_budget_v1 SET charged=0")
        elif remove == "entry":
            db.execute("DELETE FROM static_budget_v1")
        db.commit()
    stats = write(tmp_path, b"b", b"x")
    assert stats.static_budget_scans == 1
    assert stats.static_reclaimed_bytes == 6 * cost and stats.static_evictions == 1
    assert contents(tmp_path) == (cost, [b"b"])
    assert not write(tmp_path, b"c", b"x").static_budget_scans
    assert contents(tmp_path) == (2 * cost, [b"b", b"c"])


def test_read_only_and_rollback_do_not_charge(tmp_path: Path) -> None:
    first = write(tmp_path, b"a", b"x")
    cache_handle = AnalysisCache(tmp_path)
    with pytest.raises(RuntimeError), cache_handle.session() as db:
        db.write_block(b"leak", b"data", table="static_v1")
        raise RuntimeError
    with cache_handle.session() as db:
        assert db.read_block(b"a", table="static_v1") == b"x"
        assert db.read_block(b"leak", table="static_v1") is None
    assert not cache_handle.stats.static_budget_scans
    assert contents(tmp_path) == (first.static_write_bytes, [b"a"])


def test_variable_sizes_frequent_replacement_and_changing_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rng = Random(3312)
    model: dict[bytes, int] = {}
    for step in range(100):
        budget = (1024, 500, 2200, 64, 0)[step // 20]
        monkeypatch.setattr(cache, "_STATIC_BUDGET", budget)
        key = bytes([rng.randrange(10)])
        stats = write(tmp_path, key, rng.randbytes(rng.randrange(1, 300)))
        model.pop(key, None)
        model[key] = stats.static_write_bytes
        used, keys = contents(tmp_path)
        assert list(model)[stats.static_evictions :] == keys
        assert sum(model.values()) == stats.static_reclaimed_bytes + used
        if sum(model.values()) <= budget:
            assert not stats.static_evictions
        if stats.static_write_bytes <= budget:
            assert keys[-1] == key
        model = {k: model[k] for k in keys}


def test_static_only_publication_does_not_walk_the_slot_table(tmp_path: Path) -> None:
    write(tmp_path, b"one", b"x")
    handle = AnalysisCache(tmp_path)
    statements: list[str] = []
    with handle.session() as db:
        assert db.db is not None
        db.db.set_trace_callback(statements.append)
        db.write_block(b"two", b"x", table="static_v1")
    assert not handle.stats.errors and not handle.stats.static_budget_scans
    assert not any(
        "FROM slots" in stmt or "sum(length(value))" in stmt for stmt in statements
    )
