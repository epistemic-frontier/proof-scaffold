"""Stress shared views across edits, old revisions, omissions and FIFO pressure."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from time import process_time_ns
from unittest.mock import patch

from row_sweep import Row, run

from skfd.analysis import blocks, cache


def history(root: Path, budget: int) -> None:
    rng = Random(3312)
    totals: dict[str, Counter[str]] = {}
    high = 0

    def fresh(i: int) -> Row:
        return f"p{i}", "a" + "".join(rng.choices("abcdefghijk", k=5))

    def compare(case: str, rows: list[Row], removed: str = "") -> None:
        nonlocal high
        # run compares the complete diagnostic order against both an
        # uncached native check and a hand-derived first-error list.
        t0 = process_time_ns()
        handle = run(root, rows, removed, pressure=True)
        elapsed = process_time_ns() - t0
        s = handle.stats
        stats = totals.setdefault(case, Counter())
        stats.update(
            calls=1,
            cpu_us=elapsed // 1000,
            guards=s.static_blocks_reused,
            syntax_checks=s.static_proofs_checked,
            appended=s.static_proofs_indexed,
            rows=s.static_rows_reused,
            pairs=s.static_column_pairs,
            ordered=s.static_proofs_rebound,
            read_bytes=s.static_read_bytes,
            written_bytes=s.static_write_bytes,
            scans=getattr(s, "static_budget_scans", int(s.static_writes > 0)),
            evictions=s.static_evictions,
            eviction_sessions=int(bool(s.static_evictions)),
        )
        with closing(sqlite3.connect(next(handle.directory.glob("*.sqlite3")))) as db:
            size = db.execute(
                "SELECT coalesce(sum(length(value)),0) FROM static_v1"
            ).fetchone()[0]
        assert size <= budget
        high = max(high, size)

    rows = [fresh(i) for i in range(32)]
    compare("seed", rows)
    first = rows.copy()
    for i in range(200):
        previous = rows.copy()
        rng.shuffle(rows)
        rows[i % 32] = fresh(i + 32)
        compare("edit", rows)
        compare("one", rows, "a")
        compare("six", rows, "abcdef")
        if i % 20 == 19:
            compare("oldest", first)
        else:
            compare("previous", previous)
        compare("return", rows)
    assert sum(v["calls"] for v in totals.values()) == 1001
    if budget >= 24 * 1024 * 1024:
        assert not sum(v["evictions"] for v in totals.values())
        assert totals["edit"]["appended"] == 200
        assert totals["oldest"]["guards"] == 50
    else:
        assert sum(v["evictions"] for v in totals.values())
    print(
        json.dumps(
            dict(
                budget=budget, max_value_bytes=high, ordered_errors=12800, cases=totals
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    for limit in (24 * 1024 * 1024, 64 * 1024):
        with TemporaryDirectory() as root, patch.object(
            blocks, "_MIN", 1
        ), patch.object(blocks, "_WINDOW", 1024), patch.object(
            cache, "_STATIC_BUDGET", limit
        ):
            history(Path(root), limit)
