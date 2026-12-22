"""R15 within-process ablations of band ordering and streaming pairs."""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path
from shutil import copytree
from statistics import median
from tempfile import TemporaryDirectory
from time import process_time_ns
from unittest.mock import patch

from choice_cases import Corpus, Query, read
from column_probe import sample

from skfd.analysis import AnalysisCache, cache
from skfd.analysis.blocks import Event
from skfd.interop import static_blocks, static_index, static_storage
from skfd.interop.static_blocks import StaticBlocks, _names, _Readers, _select
from skfd.interop.static_index import ReaderIndex, View


def zero(_readers: int, _work: int) -> int:
    return 0


def no_pairs(_index: ReaderIndex, _names: set[str], _size: int) -> bool:
    return False


def force_pair(_index: ReaderIndex, _names: set[str], _size: int) -> bool:
    return True


def immediate(
    index: ReaderIndex,
    view: View,
    _key: bytes,
    _proofs: list[tuple[str, str]],
    suspect: set[str],
) -> dict[str, list[int]] | None:
    return index.select(view, suspect)


def joint_immediate(
    index: ReaderIndex,
    view: View,
    _key: bytes,
    _size: int,
    names: set[str],
    prior: list[list[str]] | None,
) -> _Readers:
    # This control uses the intact corpus. Require both complete columns.
    positions = index.select(view, names)
    assert positions is not None and positions.keys() == names
    return _Readers(index, None, positions, prior)


def stats(s: cache.CacheStats) -> dict[str, int]:
    assert not s.errors
    return dict(
        read=s.static_read_bytes,
        written=s.static_write_bytes,
        packs=s.static_pack_reads,
        skipped=getattr(s, "static_band_skips", 0),
        wraps=getattr(s, "static_band_wraps", 0),
        paired=getattr(s, "static_pair_streams", 0),
        streamed=getattr(s, "static_pair_rows", 0),
        screened=s.static_projection_rows,
        hits=s.static_pack_hits,
        pairs=s.static_column_pairs,
    )


def singles(
    conn: sqlite3.Connection, queries: list[Query]
) -> tuple[int, dict[str, int]]:
    db = cache._Session(conn, cache.CacheStats())
    elapsed = 0
    for q in queries:
        conn.execute("SAVEPOINT label")
        names = {q.name}
        start = process_time_ns()
        index = ReaderIndex(db)
        results = [_select(index, b.view, b.key, b.proofs, names) for b in q.blocks]
        elapsed += process_time_ns() - start
        assert results == [{q.name: v} for v in q.expected]
        conn.execute("ROLLBACK TO label")
        conn.execute("RELEASE label")
    return elapsed, stats(db.stats)


Pair = tuple[list[Event], set[str], list[list[str]], dict[str, list[int]]]


def pairs(conn: sqlite3.Connection, cases: list[Pair]) -> tuple[int, dict[str, int]]:
    db = cache._Session(conn, cache.CacheStats())
    empty: set[str] = set()
    owner = StaticBlocks([], [], empty, empty, empty)
    elapsed = 0
    conn.execute("SAVEPOINT walk")
    for events, names, rows, expected in cases:
        start = process_time_ns()
        reader = owner._prepare(db, events, empty, True, names)
        observed = [i for i, r in enumerate(rows) if reader.advance(empty, empty, r)[1]]
        elapsed += process_time_ns() - start
        assert reader.positions == expected
        assert observed == sorted({i for v in expected.values() for i in v})
    conn.execute("ROLLBACK TO walk")
    conn.execute("RELEASE walk")
    return elapsed, stats(db.stats)


def controls(entry: Path, directory: Path) -> dict[str, list[Pair]]:
    result: dict[str, list[Pair]] = {"mixed": [], "short": [], "repeat-hot": []}
    for _, names, proofs in sample(entry, AnalysisCache(directory)):
        rows = [s.split() for _, s in proofs]
        events: list[Event] = [
            (i, label, "$p", text, 0, "") for i, (label, text) in enumerate(proofs)
        ]
        for kind, targets in (
            ("mixed", set(names[:2])),
            ("repeat-hot", {"wcel", "wi"}),
        ):
            expected = {
                n: [i for i, r in enumerate(rows) if n in _names(r)] for n in targets
            }
            if len(targets) == 2 and all(expected.values()):
                case = (events, targets, rows, expected)
                result[kind].append(case)
                if kind == "mixed" and len(rows) < 32:
                    result["short"].append(case)
    assert len(result["mixed"]) == 118 and len(result["short"]) == 51
    return result


def compare(
    conn: sqlite3.Connection,
    band: str,
    runs: int,
    queries: list[Query],
    cases: list[Pair],
    paths: bool = False,
) -> None:
    timings: dict[str, list[float]] = defaultdict(list)
    counts: dict[str, dict[str, int]] = {}
    # Both modes include selection, value reads, projection writes and the
    # ordering decision. The control always starts the search at band zero.
    methods = ["normal", "ordered"] if hasattr(ReaderIndex, "first_pair") else ["r14"]
    if paths:
        assert cases and hasattr(ReaderIndex, "first_pair")
        methods.extend(["now", "tokens"])
    for _ in range(runs):
        for mode in methods:
            with ExitStack() as stack:
                if mode in ("normal", "now"):
                    stack.enter_context(patch.object(static_index, "_band", zero))
                    stack.enter_context(
                        patch.object(ReaderIndex, "first_pair", no_pairs)
                    )
                if mode == "now" and hasattr(static_blocks, "_joint"):
                    stack.enter_context(
                        patch.object(static_blocks, "_joint", joint_immediate)
                    )
                elif mode == "now":
                    stack.enter_context(
                        patch.object(static_blocks, "_select", immediate)
                    )
                if mode == "tokens":
                    stack.enter_context(
                        patch.object(static_blocks, "_MIN_PROJECTION", 1 << 20)
                    )
                    stack.enter_context(
                        patch.object(ReaderIndex, "first_pair", force_pair)
                    )
                cpu, work = singles(conn, queries) if queries else pairs(conn, cases)
            timings[mode].append(round(cpu / 1e6, 4))
            assert counts.setdefault(mode, work) == work
        methods.append(methods.pop(0))
    print(
        json.dumps(
            dict(
                group=band,
                queries=len(queries) or len(cases),
                counts=counts,
                cpu_ms=timings,
                median_ms={k: median(v) for k, v in timings.items()},
            )
        ),
        flush=True,
    )


def decision_cost(corpus: Corpus) -> None:
    """Upper cost of recomputing the start from two lengths including the loop."""
    lengths = [
        (len(q.blocks[0].proofs), len(q.blocks[1].proofs))
        for name, qs in corpus.groups.items()
        if name != "hot"
        for q in qs
        if len(q.blocks) > 1
    ]
    trials = []
    for _ in range(11):
        start = process_time_ns()
        bands = [static_storage._band(0, x + y) for x, y in lengths]
        trials.append(round((process_time_ns() - start) / 1e6, 5))
        assert len(bands) == len(lengths)
    print(
        json.dumps(
            dict(decisions=len(lengths), cpu_ms=trials, median_ms=median(trials))
        ),
        flush=True,
    )


def run(entry: Path, directory: Path, runs: int, limit: int, mixed: bool) -> None:
    assert runs > 0 and limit >= 0
    double = controls(entry, directory) if mixed else {}
    with AnalysisCache(directory).session() as session:
        conn = session.db
        assert conn is not None
        corpus = read(entry, session, limit)
        if hasattr(ReaderIndex, "first_pair"):
            decision_cost(corpus)
        for band, qs in sorted(corpus.groups.items()):
            compare(conn, band, runs, qs, [])
        for band, cases in double.items():
            compare(conn, band, runs, [], cases)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("entry", type=Path)
    p.add_argument("seed", type=Path)
    p.add_argument("--runs", type=int, default=6)
    p.add_argument("--limit", type=int, default=384)
    p.add_argument("--mixed", action="store_true")
    p.add_argument(
        "--pair-paths",
        action="store_true",
        help="Compare four dispatch modes on identical real pair queries",
    )
    args = p.parse_args()
    with TemporaryDirectory() as tmp:
        directory = copytree(args.seed, Path(tmp) / "trial")
        if args.pair_paths:
            assert args.runs > 0
            double = controls(args.entry, directory)
            with AnalysisCache(directory).session() as session:
                assert session.db is not None
                for label, cases in double.items():
                    compare(session.db, label, args.runs, [], cases, paths=True)
        else:
            run(args.entry, directory, args.runs, args.limit, args.mixed)
