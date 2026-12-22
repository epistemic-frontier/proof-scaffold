"""Recover both #5436 revisions after partial and complete FIFO eviction."""

from __future__ import annotations

import argparse
import io
import json
import sys
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from random import Random
from shutil import copyfile
from tempfile import TemporaryDirectory

from reclaim_probe import inventory
from replay import measure

from skfd.analysis import AnalysisCache
from skfd.analysis.cache import _STATIC_BUDGET


def age(directory: Path, wipe: bool) -> None:
    # Incompressible padding simulates other writers sharing this directory.
    # It never stands in for actual index or proof records.
    before, used, _ = inventory(directory)
    n = (_STATIC_BUDGET - (0 if wipe else used)) // (512 * 1024) + 1
    cache = AnalysisCache(directory)
    rng = Random(3312)
    with cache.session() as session:
        for i in range(n):
            key = sha256(f"pressure-{wipe}-{i}".encode()).digest()
            session.write_block(key, rng.randbytes(512 * 1024), table="static_v1")
    count, remaining, free = inventory(directory)
    s = cache.stats
    assert not s.errors and s.static_evictions
    assert count == before + n - s.static_evictions
    assert remaining == used + s.static_write_bytes - s.static_reclaimed_bytes
    assert remaining <= _STATIC_BUDGET
    assert (s.static_evictions >= before) == wipe
    print(
        json.dumps(
            dict(
                phase="full-pressure" if wipe else "partial-pressure",
                rows_before=before,
                evicted=s.static_evictions,
                bytes_evicted=s.static_reclaimed_bytes,
                bytes_left=remaining,
                sqlite_free_bytes=free,
            )
        ),
        flush=True,
    )


def replay(corpus: Path, root: Path, old: Path | None) -> None:
    entry = root / "set.mm"
    expected: dict[str, bytes] = {}

    def check(
        phase: str, revision: str, python: Path = Path(sys.executable)
    ) -> dict[str, int]:
        copyfile(corpus / f"{revision}.mm", entry)
        report = io.StringIO()
        with redirect_stdout(report):
            data = measure(python, entry, phase, 1, True)
        assert data == expected.setdefault(revision, data)
        print(report.getvalue().strip(), flush=True)
        stats: dict[str, int] = json.loads(report.getvalue())["cache"]
        assert not stats["errors"]
        return stats

    if old is not None:
        check("r15-cold", "before", old)
        x = check("r16-from-r15", "after")
        assert not x["static_budget_scans"]
        assert x["static_predicted_rows"] == 900 and x["static_rows_reused"] == 921
        assert x["static_proofs_checked"] == x["static_proofs_indexed"] == 4
        check("r15-undo", "before", old)
        check("r15-return", "after", old)
        return
    check("cold", "before")
    check("edit", "after")
    assert not check("undo", "before")["static_writes"]
    assert not check("return", "after")["static_writes"]
    for wipe in (False, True):
        age(root / "cache", wipe)
        label = "full" if wipe else "partial"
        stats = check(f"{label}-undo", "before")
        if wipe:
            assert stats["static_proofs_checked"] == 47673
        else:
            assert (
                stats["static_blocks_reused"] == 912
                and not stats["static_replayed_rows"]
            )
        check(f"{label}-return", "after")
        assert not check(f"{label}-warm", "after")["static_writes"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--r15-python", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        replay(
            args.corpus,
            Path(folder),
            args.r15_python.absolute() if args.r15_python else None,
        )
