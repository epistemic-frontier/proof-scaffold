"""Independent edit histories over certified native blocks. Compare complete traces."""

from __future__ import annotations

import argparse
import io
import json
import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from random import Random
from shutil import copytree
from statistics import median
from tempfile import TemporaryDirectory
from time import process_time_ns
from unittest.mock import patch

from static_probe import _BASE, _BEFORE
from joint_edit import _NAMES, _STEPS
from skfd.analysis import AnalysisCache, cache
from skfd.analysis.blocks import Event, _pieces
from skfd.interop import static_blocks
from skfd.interop.mm import stream_statements
from skfd.interop.static_blocks import StaticBlocks, _key

_PHASES = ("first", "retry", "swap", "back", "undo", "redo")


@dataclass
class Block:
    events: list[Event]
    tokens: list[list[str]]
    external: list[str]
    sites: dict[str, list[int]]
    depth: int


def blocks(
    entry: Path, session: cache._Session, stride: int, required: tuple[str, ...] = ()
) -> list[Block]:
    assert sha256(entry.read_bytes()).hexdigest() in (_BASE, _BEFORE)
    result = []
    rng = Random(3316)
    with entry.open("rb") as stream:
        for i, piece in enumerate(_pieces(stream)):
            if i % stride or any(n.encode() not in piece for n in required):
                continue
            events: list[Event] = []
            rows: list[list[str]] = []
            sites: dict[str, list[int]] = defaultdict(list)
            with io.StringIO(piece.decode(), newline=None) as source:
                for _, line, label, op, body in stream_statements(entry, source):
                    events.append((line, label, op, " ".join(body), 0, ""))
                    if op == "$p":
                        start = body.index("$=") + 1
                        assert body[start] == "("
                        for n in set(body[start + 1 : body.index(")", start + 1)]):
                            sites[n].append(len(rows))
                        rows.append(body)
            raw = session.read_block(_key(events), table="static_v1")
            assert raw is not None
            stages: list[list[str]] = json.loads(raw)
            external = sorted(set(sites).difference(e[1] for e in events))
            assert external == sorted({n for group in stages for n in group})
            rng.shuffle(external)
            result.append(Block(events, rows, external, dict(sites), len(stages)))
    return result


@dataclass
class Query:
    names: set[str]
    visible: set[str]
    positions: dict[str, list[int]]
    rebound: list[int]


def query(block: Block, names: list[str]) -> Query:
    selected = {n: block.sites[n] for n in names}
    return Query(
        set(names),
        set(block.external).difference(names),
        selected,
        sorted({i for v in selected.values() for i in v}),
    )


def workload(block: Block, width: int) -> list[Query]:
    original = query(block, block.external[:width])
    swapped = query(block, block.external[1 : width + 1])
    return [original, original, swapped, original, query(block, []), original]


def counts(s: cache.CacheStats) -> dict[str, int]:
    assert not s.errors and not s.static_proofs_indexed
    return dict(
        guards=s.static_blocks_reused,
        views=s.static_reader_hits,
        read=s.static_read_bytes,
        written=s.static_write_bytes,
        checks=s.static_name_checks,
        rows=s.static_replayed_rows,
        screened=s.static_projection_rows,
        hits=s.static_projection_hits,
        saved=s.static_projection_writes,
        local_read=s.static_projection_bytes,
        local_write=s.static_projection_write_bytes,
        columns=s.static_column_reads,
        joint_rows=getattr(s, "static_joint_rows", 0),
        joint_names=getattr(s, "static_joint_names", 0),
        mixed=getattr(s, "static_joint_mixed", 0),
    )


Trace = tuple[Block, list[Query]]


class TimedBlocks(StaticBlocks):
    start: int = 0

    def _prepare(
        self,
        db: cache._Session,
        events: Sequence[Event],
        local: set[str],
        clean: bool,
        suspect: set[str] | None,
    ) -> static_blocks._Readers:
        self.start = process_time_ns()
        return super()._prepare(db, events, local, clean, suspect)


def trial(
    conn: sqlite3.Connection, traces: list[Trace]
) -> tuple[list[int], list[int], list[dict[str, int]]]:
    times = [0] * len(traces[0][1])
    choose = times.copy()
    sessions = [cache._Session(conn, cache.CacheStats()) for _ in times]
    for block, steps in traces:
        conn.execute("SAVEPOINT trace")
        for j, (db, query) in enumerate(zip(sessions, steps, strict=True)):
            # Supply only current visibility. Keep every proof of an invalid
            # input, including multiple simultaneous failures in one header.
            scopes = [(Path(), 1, set[str]()) for _ in range(block.depth)]
            start = process_time_ns()
            owner = TimedBlocks([], scopes, set(), set(), query.visible)
            with owner.observe(db, block.events):
                reader = owner._readers
                rebound = (
                    []
                    if owner.reuse
                    else [
                        i for i, body in enumerate(block.tokens) if owner.proof(body)[1]
                    ]
                )
                if owner.start:
                    choose[j] += process_time_ns() - owner.start
            owner.finish(db)
            times[j] += process_time_ns() - start
            assert rebound == query.rebound
            if reader is None:
                assert not query.names
            else:
                found = reader.positions
                if found is None:
                    found = {
                        n: [i for i, row in reader.rows.items() if n in row]
                        for n in query.names
                    }
                assert found == query.positions
        conn.execute("ROLLBACK TO trace")
        conn.execute("RELEASE trace")
    results = [counts(session.stats) for session in sessions]
    for j, result in enumerate(results):
        guarded = sum(not steps[j].names for _, steps in traces)
        assert result["guards"] == guarded
        assert result["views"] == len(traces) - guarded
    return times, choose, results


def tokens_only(size: int, width: int) -> bool:
    return False


def memoize(size: int, width: int) -> bool:
    return size >= 32


def compare(
    conn: sqlite3.Connection,
    kind: str,
    traces: list[Trace],
    width: int | None,
    runs: int,
    phases: tuple[str, ...] = _PHASES,
) -> None:
    modes = ["r15"]
    if hasattr(static_blocks, "_joint"):
        modes = ["r16", "tokens", "memo"] if kind != "short" else ["r16"]
    timings: dict[str, list[list[int]]] = defaultdict(list)
    selections: dict[str, list[list[int]]] = defaultdict(list)
    counters: dict[str, list[dict[str, int]]] = {}
    for _ in range(runs):
        for mode in modes:
            with ExitStack() as stack:
                if mode == "tokens":
                    stack.enter_context(
                        patch.object(static_blocks, "_keep_joint", tokens_only)
                    )
                if mode == "memo":
                    stack.enter_context(
                        patch.object(static_blocks, "_keep_joint", memoize)
                    )
                nanos, chosen, measured = trial(conn, traces)
            assert measured == counters.setdefault(mode, measured)
            timings[mode].append(nanos)
            selections[mode].append(chosen)
        modes.append(modes.pop(0))
    identity = sha256()
    for b, steps in traces:
        identity.update(_key(b.events))
        for q in steps:
            identity.update(json.dumps(q.positions, sort_keys=True).encode())
    print(
        json.dumps(
            dict(
                kind=kind,
                width=width,
                blocks=len(traces),
                proofs=sum(len(b.tokens) for b, _ in traces),
                reference=identity.hexdigest(),
                phases=phases,
                counts=counters,
                cpu_ns=timings,
                selection_ns=selections,
                selection_ms={
                    k: round(median(sum(v) for v in times) / 1e6, 4)
                    for k, times in selections.items()
                },
                total_ms={
                    k: round(median(sum(v) for v in times) / 1e6, 4)
                    for k, times in timings.items()
                },
            )
        ),
        flush=True,
    )


def run(
    entry: Path,
    directory: Path,
    runs: int,
    stride: int,
    widths: list[int],
    split: bool,
    edited: bool,
) -> None:
    assert runs > 0 and stride > 0 and min(widths) >= 2
    with AnalysisCache(directory).session() as db:
        assert db.db is not None
        if edited:
            # Isolate the seven-step CLI workload on the sole affected
            # reader block. Preserve the view, guard and exact header sites.
            candidates = blocks(entry, db, 1, _NAMES)
            (block,) = (b for b in candidates if set(_NAMES) <= set(b.external))
            assert len(block.tokens) == 109
            steps = [
                query(block, [_NAMES[int(i)] for i in change]) for _, change in _STEPS
            ]
            assert [len(q.rebound) for q in steps] == [5, 5, 9, 8, 3, 0, 5]
            compare(
                db.db,
                "edited",
                [(block, steps)],
                None,
                runs,
                tuple(phase for phase, _ in _STEPS),
            )
            return
        sample = blocks(entry, db, stride)
        for width in widths:
            bands = {"long": (32, 65536), "short": (0, 32)}
            if split:
                bands = {"32-63": (32, 64), "64+": (64, 65536)}
            for kind, (start, stop) in bands.items():
                traces = [
                    (b, workload(b, width))
                    for b in sample
                    if len(b.external) > width and start <= len(b.tokens) < stop
                ]
                if traces:
                    compare(db.db, kind, traces, width, runs)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("entry", type=Path)
    p.add_argument("seed", type=Path)
    p.add_argument(
        "--edited", action="store_true", help="Isolate the joint_edit.py proof block"
    )
    p.add_argument("--split", action="store_true")
    p.add_argument("--stride", type=int, default=8)
    p.add_argument("--runs", type=int, default=9)
    p.add_argument("--widths", nargs="+", type=int, default=[2, 3, 4, 8, 16, 32])
    args = p.parse_args()
    with TemporaryDirectory() as root:
        run(
            args.entry,
            copytree(args.seed, Path(root) / "seed"),
            args.runs,
            args.stride,
            args.widths,
            args.split,
            args.edited,
        )
