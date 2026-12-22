"""Compare R12 fanout and R13 from independent copies, timing only reclamation."""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from shutil import copytree, rmtree
from statistics import median
from tempfile import TemporaryDirectory
from time import process_time_ns
from unittest.mock import patch

from priority_probe import _RETAIN, keys, payloads
from retention_probe import classify, prepare

from skfd.analysis import AnalysisCache, cache


def compare(corpus: Path, seed: Path, runs: int, root: Path, policy: str) -> None:
    assert runs > 0
    base = copytree(seed, root / "base")
    if policy == "fanout":
        prepare(base, policy, *classify(corpus / "before.mm"))
        writes = payloads(32, None)
    else:
        writes = payloads(38, _RETAIN)
    before = keys(base)
    original = cache._trim_static
    elapsed: list[float] = []
    removed: set[bytes] | None = None
    for _ in range(runs):
        directory = copytree(base, root / "trial")
        deletes: list[str] = []

        def measured(
            db: sqlite3.Connection, stats: cache.CacheStats
        ) -> tuple[int, int]:
            t0 = process_time_ns()
            result = original(db, stats)
            elapsed.append(round((process_time_ns() - t0) / 1e6, 3))
            return result

        def trace(sql: str) -> None:
            if sql.startswith("DELETE FROM static_v1"):
                deletes.append(sql)

        handle = AnalysisCache(directory)
        with patch.object(cache, "_trim_static", measured), handle.session() as db:
            for key, raw in writes:
                db.write_block(key, raw, table="static_v1")
            assert db.db is not None
            db.db.set_trace_callback(trace)
        s = handle.stats
        assert not s.errors and s.static_budget_scans == 1
        after = keys(directory)
        lost = before.keys() - after.keys()
        if removed is None:
            removed = lost
        assert removed == lost and all(key in after for key, _ in writes)
        assert sum(before[k] for k in lost) == s.static_reclaimed_bytes
        assert len(lost) == s.static_evictions
        assert (len(lost), len(deletes)) == (
            (40295, 1) if policy == "fanout" else (256, 2)
        )
        retained = sum(before.values()) - s.static_reclaimed_bytes
        assert retained <= _RETAIN
        rmtree(directory)
    assert len(elapsed) == runs
    print(
        json.dumps(
            dict(
                policy=policy,
                before=len(before),
                value_bytes=sum(before.values()),
                competing=s.static_write_bytes,
                ceiling=_RETAIN,
                retained=retained,
                removed=s.static_evictions,
                reclaimed=s.static_reclaimed_bytes,
                deletes=len(deletes),
                median_trim_cpu_ms=median(elapsed),
                trim_cpu_ms=elapsed,
            )
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("corpus", type=Path)
    p.add_argument("seed", type=Path)
    p.add_argument("policy", choices=("fanout", "recovery"))
    p.add_argument("--runs", type=int, default=7)
    args = p.parse_args()
    with TemporaryDirectory() as tmp:
        compare(args.corpus, args.seed, args.runs, Path(tmp), args.policy)
