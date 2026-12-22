"""Replay a fixed write trace over identical copies of an R11 static table."""

from __future__ import annotations

import argparse
import json
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from random import Random
from shutil import copytree
from statistics import median
from tempfile import TemporaryDirectory
from time import process_time_ns

from skfd.analysis import AnalysisCache
from skfd.analysis.cache import _STATIC_BUDGET


def inventory(directory: Path) -> tuple[int, int, int]:
    with closing(sqlite3.connect(next(directory.glob("*.sqlite3")))) as db:
        count, used = db.execute(
            "SELECT count(*),sum(length(value)) FROM static_v1"
        ).fetchone()
        free = db.execute("PRAGMA freelist_count").fetchone()[0]
        page = db.execute("PRAGMA page_size").fetchone()[0]
        return count, used, free * page


def experiment(directory: Path) -> None:
    rng = Random(3312)
    initial = inventory(directory)
    assert initial[:2] == (49451, 10780244), "use a clean R11 #5436 before.mm cache"
    prior = initial
    # The payloads measure SQLite churn, not the frequencies of real edits.
    # Replacements cross the pessimistic charge threshold without growing
    # the table. Distinct keys then cross the actual production limit.
    for case, rounds, size in [
        ("bootstrap", 1, 512),
        ("small", 40, 512),
        ("replace", 32, 512 * 1024),
        ("pressure", 48, 512 * 1024),
    ]:
        elapsed: list[float] = []
        maintenance: list[float] = []
        scans = evictions = passes = written = charged = 0
        for i in range(rounds):
            key = sha256(
                f"probe-{case}-{0 if case=='replace' else i}".encode()
            ).digest()
            data = rng.randbytes(size)
            cache = AnalysisCache(directory)
            start = process_time_ns()
            with cache.session() as session:
                session.write_block(key, data, table="static_v1")
                after_write = process_time_ns()
            end = process_time_ns()
            s = cache.stats
            assert s.static_writes == 1 and not s.errors
            assert not s.static_evictions or case == "pressure"
            elapsed.append(round((end - start) / 1e6, 4))
            maintenance.append(round((end - after_write) / 1e6, 4))
            scans += getattr(s, "static_budget_scans", 1)
            written += s.static_write_bytes
            evictions += s.static_evictions
            passes += bool(s.static_evictions)
            charged += getattr(s, "static_reclaimed_bytes", 0)
            # Verify every committed bound and newest payload outside timing.
            with AnalysisCache(directory).session() as check:
                assert check.read_block(key, table="static_v1") == data
            assert inventory(directory)[1] <= _STATIC_BUDGET
        now = inventory(directory)
        if case == "pressure":
            assert passes and prior[0] + rounds - evictions == now[0]
            removed = prior[1] + written - now[1]
            if hasattr(s, "static_reclaimed_bytes"):
                assert charged == removed
        else:
            removed = 0
        print(
            json.dumps(
                dict(
                    case=case,
                    rounds=rounds,
                    scans=scans,
                    eviction_sessions=passes,
                    evicted_records=evictions,
                    evicted_value_bytes=removed,
                    written_value_bytes=written,
                    remaining_value_bytes=now[1],
                    sqlite_free_bytes=now[2],
                    median_session_ms=median(elapsed),
                    total_session_ms=round(sum(elapsed), 4),
                    median_commit_ms=median(maintenance),
                    total_commit_ms=round(sum(maintenance), 4),
                    commit_cpu_ms=maintenance,
                )
            ),
            flush=True,
        )
        prior = now


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("r11_cache", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as root:
        experiment(copytree(args.r11_cache, Path(root) / "trace"))
