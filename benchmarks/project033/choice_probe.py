"""R15, independent single-label invalidations on pinned native blocks."""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from statistics import median
from tempfile import TemporaryDirectory
from time import process_time_ns

from choice_cases import Corpus, Input, Query, read

from skfd.analysis import AnalysisCache, cache
from skfd.interop.static_blocks import _names
from skfd.interop.static_index import ReaderIndex


def page(segment: bytes, label: bytes) -> bytes:
    return b"r15.trial." + segment + sha256(label).digest()[:1]


def publish(db: cache._Session, corpus: Corpus, threshold: int) -> None:
    """Charge the extra pass from R13's already available column costs."""
    buckets: dict[bytes, bytearray] = {}
    for name, work in corpus.work.items():
        if work >= threshold:
            encoded = name.encode()
            raw = buckets.setdefault(page(corpus.segment, encoded), bytearray(b" "))
            raw.extend(encoded + b" ")
    for key, raw in buckets.items():
        db.write_block(key, bytes(raw), table="static_v1")


def advise(db: cache._Session, segment: bytes, name: str) -> bool:
    encoded = name.encode()
    raw = db.read_block(page(segment, encoded), table="static_v1")
    return raw is not None and b" " + encoded + b" " in raw


def tokens(block: Input, name: str) -> list[int]:
    return [
        i
        for i, body in enumerate(block.tokens)
        if name in body and name in _names(body)
    ]


def run_query(
    db: cache._Session, blocks: list[Input], name: str, method: str
) -> list[list[int]]:
    """No method can inspect the tail to decide. One new reader per deletion."""
    index = ReaderIndex(db)
    result = []
    names = {name}
    load = method == "now"
    for block in blocks:
        if load:
            selected = index.select(block.view, names)
            if selected is not None:
                result.append(selected[name])
                continue
            # All views in the pinned seed are from a single segment.
            # Repeating the same failed search would not help.
            load = False
        result.append(tokens(block, name))
        if method == "later":
            load = True
            method = "now"
    return result


def record(
    conn: sqlite3.Connection, corpus: Corpus, queries: list[Query], method: str
) -> tuple[float, float, dict[str, int]]:
    stats = cache.CacheStats()
    db = cache._Session(conn, stats)
    decision = 0
    positives = 0
    hint_bytes = 0
    start = process_time_ns()
    for q in queries:
        strategy = method
        if method == "forecast":
            before = stats.static_read_bytes
            a = process_time_ns()
            call = advise(db, corpus.segment, q.name)
            strategy = "now" if call else "tokens"
            decision += process_time_ns() - a
            positives += int(call)
            hint_bytes += stats.static_read_bytes - before
        result = run_query(db, q.blocks, q.name, strategy)
        assert result == q.expected
    cost = process_time_ns() - start
    assert not stats.errors
    return (
        cost / 1e6,
        decision / 1e6,
        dict(
            read=stats.static_read_bytes,
            packs=stats.static_pack_reads,
            column_pairs=stats.static_column_pairs,
            immediate=positives,
            hint_bytes=hint_bytes,
        ),
    )


def bench(
    conn: sqlite3.Connection, corpus: Corpus, state: str, runs: int, threshold: int
) -> None:
    methods = ["now", "later", "tokens", "forecast"]
    if state in ("absent", "half"):
        p = cache._PACK_PREFIX
        assert conn.execute(
            "DELETE FROM static_v1 WHERE key >= ? AND key < ?",
            (p, p + b"\2" if state == "half" else p[:-1] + b"\1"),
        ).rowcount == (256 if state == "half" else 512)
    for band, queries in sorted(corpus.groups.items()):
        counts: dict[str, dict[str, int]] = {}
        times: dict[str, list[float]] = defaultdict(list)
        plan = []
        for i in range(runs):
            j = i % len(methods)
            for method in methods[j:] + methods[:j]:
                elapsed, decision, work = record(conn, corpus, queries, method)
                assert counts.setdefault(method, work) == work
                times[method].append(round(elapsed, 4))
                if method == "forecast":
                    plan.append(round(decision, 4))
        print(
            json.dumps(
                dict(
                    state=state,
                    threshold=threshold,
                    group=band,
                    queries=len(queries),
                    blocks=sum(len(q.blocks) for q in queries),
                    positions=sum(len(v) for q in queries for v in q.expected),
                    counts=counts,
                    cpu_ms=times,
                    median_ms={m: median(v) for m, v in times.items()},
                    plan_ms=plan,
                    plan_median_ms=median(plan),
                )
            ),
            flush=True,
        )


def compare(
    entry: Path,
    directory: Path,
    runs: int,
    limit: int,
    thresholds: list[int],
    states: list[str],
) -> None:
    assert runs > 0 and limit >= 0
    assert all(t > 0 for t in thresholds)
    with AnalysisCache(directory).session() as session:
        conn = session.db
        assert conn is not None
        corpus = read(entry, session, limit)
        for threshold in thresholds:
            build = []
            stats = cache.CacheStats()
            for i in range(7):
                conn.execute("SAVEPOINT experiment")
                stats = cache.CacheStats()
                db = cache._Session(conn, stats)
                start = process_time_ns()
                publish(db, corpus, threshold)
                elapsed = process_time_ns() - start
                build.append(round(elapsed / 1e6, 4))
                assert not stats.errors
                if i < 6:
                    conn.execute("ROLLBACK TO experiment")
                    conn.execute("RELEASE experiment")
            print(
                json.dumps(
                    dict(
                        threshold=threshold,
                        publication_ms=median(build),
                        publication_trials=build,
                        snapshot=entry.name,
                        records=stats.static_writes,
                        written=stats.static_write_bytes,
                    )
                ),
                flush=True,
            )
            for state in states:
                conn.execute("SAVEPOINT state")
                bench(conn, corpus, state, runs, threshold)
                conn.execute("ROLLBACK TO state")
                conn.execute("RELEASE state")
            conn.execute("ROLLBACK TO experiment")
            conn.execute("RELEASE experiment")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("entry", type=Path)
    p.add_argument("seed", type=Path)
    p.add_argument("--limit", type=int, default=256)
    p.add_argument("--runs", type=int, default=4)
    p.add_argument("--thresholds", nargs="+", type=int, default=[128])
    p.add_argument(
        "--states",
        nargs="+",
        choices=["intact", "half", "absent"],
        default=["intact", "absent"],
    )
    args = p.parse_args()
    with TemporaryDirectory() as tmp:
        compare(
            args.entry,
            copytree(args.seed, Path(tmp) / "trial"),
            args.runs,
            args.limit,
            args.thresholds,
            args.states,
        )
