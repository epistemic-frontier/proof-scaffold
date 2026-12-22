"""R13 and R14 real eviction under fixed competing load and fixed retained-byte limits."""

from __future__ import annotations

import argparse
import io
import json
import sqlite3
import zlib
from contextlib import closing, redirect_stdout
from hashlib import sha256
from pathlib import Path
from random import Random
from shutil import copytree
from tempfile import TemporaryDirectory
from time import process_time_ns
from unittest.mock import patch

from retention_probe import trials

from skfd.analysis import AnalysisCache, cache

# 32 independent 512 KiB inputs from R12. A 24 MiB budget with 1/8
# headroom left this many bytes for *all* #5436 facts in R12.
_RETAIN = 5236544


def payloads(count: int, retained: int | None) -> list[tuple[bytes, bytes]]:
    rng = Random(3312)
    result = []
    room = cache._STATIC_BUDGET - (retained or 0)
    for i in range(count):
        key = sha256(f"pressure-False-{i}".encode()).digest()
        raw = rng.randbytes(512 * 1024)
        size = 32 + len(zlib.compress(raw, 1))
        if retained is not None and i == count - 1:
            # Match the storage ceiling even if the installed zlib differs.
            length = len(raw) + room - size
            for _ in range(8):
                size = 32 + len(zlib.compress(raw[:length], 1))
                if size == room:
                    break
                length += room - size
            raw = raw[:length]
        room -= size
        result.append((key, raw))
    assert retained is None or room == 0
    return result


def keys(directory: Path) -> dict[bytes, int]:
    with closing(sqlite3.connect(directory / cache._DATABASE)) as db:
        return dict(db.execute("SELECT key, length(value) FROM static_v1"))


_COUNTS = {
    "same": 32,
    "band": 38,
    "matched": 38,
    "fifo": 38,
    "tight": 39,
    "severe": 40,
    "steps": 40,
    "unbounded": 40,
}


def compete(base: Path, case: str) -> None:
    before = keys(base)
    assert len(before) == 4872
    writes = payloads(
        _COUNTS[case], {"band": 5500000, "matched": _RETAIN, "fifo": _RETAIN}.get(case)
    )
    original = cache._trim_static
    maintenance = 0
    deletes: list[str] = []

    def timed(db: sqlite3.Connection, stats: cache.CacheStats) -> tuple[int, int]:
        nonlocal maintenance
        t0 = process_time_ns()
        result = original(db, stats)
        maintenance += process_time_ns() - t0
        return result

    def trace(statement: str) -> None:
        if statement.startswith("DELETE FROM static_v1"):
            deletes.append(statement)

    handle = AnalysisCache(base)
    elapsed = 0
    steps = case in ("steps", "unbounded")
    # Two ablations. Keep R13's physical layout in both. Disable the
    # priority selection or remove the cap on extra FIFO work.
    bands = 0 if case == "fifo" else cache._PACK_BANDS
    reserve = 10**9 if case == "unbounded" else cache._RESERVE_ROWS
    with (
        patch.object(cache, "_trim_static", timed),
        patch.object(cache, "_PACK_BANDS", bands),
        patch.object(cache, "_RESERVE_ROWS", reserve),
    ):
        for batch in [[item] for item in writes] if steps else [writes]:
            with handle.session() as session:
                for key, data in batch:
                    session.write_block(key, data, table="static_v1")
                assert session.db is not None
                session.db.set_trace_callback(trace)
                start = process_time_ns()
            elapsed += process_time_ns() - start
            if steps:
                assert sum(keys(base).values()) <= cache._STATIC_BUDGET
    after = keys(base)
    lost = before.keys() - after.keys()
    s = handle.stats
    assert len(deletes) == s.static_eviction_batches
    assert not s.errors and len(lost) == s.static_evictions
    assert all(key in after for key, _ in writes)
    assert sum(after.values()) <= cache._STATIC_BUDGET
    assert sum(before[k] for k in lost) == s.static_reclaimed_bytes
    if case in ("same", "band", "matched", "tight"):
        assert all(k.startswith(cache._PACK_PREFIX) for k in lost)
        assert (
            s.static_pack_evictions
            == {"same": 0, "band": 128, "matched": 256, "tight": 512}[case]
        )
    if case == "matched":
        assert cache._STATIC_BUDGET - s.static_write_bytes == _RETAIN
        assert s.static_eviction_batches == 2
    if case in ("severe", "steps"):
        assert (len(lost), len(deletes)) == (1542, 5)
    if case == "fifo":
        assert not s.static_pack_evictions and len(deletes) == 1
    print(
        json.dumps(
            dict(
                case=case,
                lost_sha256=sha256(b"".join(sorted(lost))).hexdigest(),
                trim_cpu_ms=round(maintenance / 1e6, 3),
                exit_cpu_ms=round(elapsed / 1e6, 3),
                competitor_bytes=s.static_write_bytes,
                ceiling=cache._STATIC_BUDGET - s.static_write_bytes,
                retained=sum(before.values()) - s.static_reclaimed_bytes,
                evicted_bytes=s.static_reclaimed_bytes,
                evicted=s.static_evictions,
                pack_evictions=s.static_pack_evictions,
                deletes=s.static_eviction_batches,
                scans=s.static_budget_scans,
            )
        ),
        flush=True,
    )


def run(corpus: Path, seed: Path, case: str, root: Path) -> None:
    base = copytree(seed, root / "aged")
    compete(base, case)
    output = io.StringIO()
    with redirect_stdout(output):
        trials(corpus, base, case, root)
    print(output.getvalue().strip(), flush=True)
    results = list(map(json.loads, output.getvalue().splitlines()))
    assert [x["diagnostics"] for x in results] == [0, 0, 35919, 1]
    stats = [r["cache"] for r in results]
    assert not any(s["errors"] for s in stats)
    revisit, edit, hot, rare = stats
    if case in ("severe", "steps", "fifo"):
        assert revisit["static_blocks_reused"] == 912
        assert edit["static_proofs_checked"] == 925
        assert hot["static_column_pairs"] == 35919
    if case in ("same", "band", "matched", "tight"):
        assert revisit["static_blocks_reused"] == 912 and not revisit["static_writes"]
        assert edit["static_predicted_rows"] == 900 and edit["static_route_hits"] == 21
        assert edit["static_proofs_indexed"] == edit["static_proofs_checked"] == 4
        assert (
            edit["static_replayed_rows"] == 921 and edit["static_pairs_indexed"] == 225
        )
        assert hot["static_column_reads"] == 1 and not hot["static_replayed_rows"]
        assert hot["static_column_pairs"] == 35919
        if "static_projection_rows" in rare:
            assert rare["static_projection_rows"] == 243
            assert (
                rare["static_projection_pairs"]
                == rare["static_projection_candidates"]
                == 1
            )
            assert rare["static_projection_write_bytes"] == 42
            assert not rare["static_pack_reads"] and not rare["static_replayed_rows"]
        else:
            assert rare["static_replayed_rows"] == (
                243 if case in ("matched", "tight") else 0
            )
            assert rare["static_pack_hits"] == int(case not in ("matched", "tight"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("seed", type=Path)
    parser.add_argument("case", choices=list(_COUNTS))
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        run(args.corpus, args.seed, args.case, Path(tmp))
