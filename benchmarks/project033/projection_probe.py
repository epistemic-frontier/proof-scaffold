"""R14 local selection versus global columns and current tokens on the R13 sample."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from shutil import copytree
from statistics import median
from tempfile import TemporaryDirectory
from time import process_time_ns

from column_probe import sample
from value_probe import source

from skfd.analysis import AnalysisCache
from skfd.interop.static_blocks import _names, _reader_key, _select
from skfd.interop.static_index import ReaderIndex, View

Case = tuple[View, bytes, list[tuple[str, str]], set[str], list[list[str]]]
Positions = dict[str, list[int]]


def scan(tokens: list[list[str]], names: set[str]) -> Positions:
    result: Positions = {}
    for i, body in enumerate(tokens):
        row = list(dict.fromkeys(_names(body)))
        for name in names.intersection(row):
            result.setdefault(name, []).append(i)
    return result


def trial(
    directory: Path, cases: list[Case], method: str, expected: list[Positions]
) -> tuple[float, dict[str, int]]:
    handle = AnalysisCache(directory)
    answers = []
    with handle.session() as db:
        assert db.db is not None
        db.db.execute("SAVEPOINT probe")
        index = ReaderIndex(db)
        start = process_time_ns()
        for view, key, proofs, names, tokens in cases:
            matches: Positions | None
            if method == "tokens":
                matches = scan(tokens, names)
            elif method == "columns":
                matches = index.select(view, names)
            else:
                matches = _select(index, view, key, proofs, names)
            answers.append(matches)
        elapsed = process_time_ns() - start
        db.db.execute("ROLLBACK TO probe")
        db.db.execute("RELEASE probe")
    assert answers == expected
    stats = handle.stats
    assert not stats.errors and not stats.static_evictions
    return round(elapsed / 1e6, 4), {
        "read": stats.static_read_bytes,
        "written": stats.static_projection_write_bytes,
        "screened": stats.static_projection_rows,
        "candidates": stats.static_projection_candidates,
        "local_pairs": stats.static_projection_pairs,
        "packs": stats.static_pack_reads,
        "global_pairs": stats.static_column_pairs,
        "writes": stats.static_projection_writes,
    }


def compare(entry: Path, directory: Path, runs: int, singleton: bool) -> None:
    assert runs > 0
    views = sample(entry, AnalysisCache(directory))
    if singleton:
        _, posts, _ = source(entry)
        views = [
            (view, rare, rows)
            for view, names, rows in views
            if len(rare := [n for n in names if len(posts[n]) == 1]) >= 2
        ]
        assert views
    methods = ["columns", "tokens", "local"]
    for width in (1, 2) if singleton else (1, 2, 3, 4):
        cases = [
            (
                view,
                _reader_key(rows),
                rows,
                set(names[:width]),
                [s.split() for _, s in rows],
            )
            for view, names, rows in views
        ]
        expected = [scan(tokens, names) for _, _, _, names, tokens in cases]
        assert all(
            result.keys() == case[3]
            for result, case in zip(expected, cases, strict=True)
        )
        times: dict[str, list[float]] = {m: [] for m in methods}
        counts: dict[str, dict[str, int]] = {}
        for i in range(runs):
            j = i % 3
            for method in methods[j:] + methods[:j]:
                ms, stats = trial(directory, cases, method, expected)
                times[method].append(ms)
                assert counts.setdefault(method, stats) == stats
        print(
            json.dumps(
                dict(
                    singleton=singleton,
                    width=width,
                    blocks=len(cases),
                    matched=sum(
                        len(set().union(*result.values())) for result in expected
                    ),
                    positions=sum(
                        len(v) for result in expected for v in result.values()
                    ),
                    counts=counts,
                    cpu_ms=times,
                    median_ms={m: median(t) for m, t in times.items()},
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entry", type=Path)
    parser.add_argument("seed", type=Path)
    parser.add_argument("--runs", type=int, default=9)
    parser.add_argument("--singleton", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        compare(
            args.entry,
            copytree(args.seed, Path(tmp) / "trial"),
            args.runs,
            args.singleton,
        )
