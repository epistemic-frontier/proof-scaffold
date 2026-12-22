"""Measure two ways to find readers on a systematic sample of the full database."""

from __future__ import annotations

import argparse
import io
import json
from hashlib import sha256
from itertools import chain
from pathlib import Path
from random import Random
from statistics import median
from time import process_time_ns

from static_probe import _BASE

from skfd.analysis import AnalysisCache
from skfd.analysis.blocks import _pieces
from skfd.interop.mm import stream_statements
from skfd.interop.static_blocks import _reader_key
from skfd.interop.static_index import ReaderIndex, View


def sample(entry: Path, cache: AnalysisCache) -> list[tuple[View, list[str]]]:
    assert sha256(entry.read_bytes()).hexdigest() == _BASE
    result: list[tuple[View, list[str]]] = []
    rng = Random(3311)
    with cache.session() as db, entry.open("rb") as chunks:
        index = ReaderIndex(db)
        for i, raw in enumerate(_pieces(chunks)):
            if i % 8:
                continue
            with io.StringIO(raw.decode(), newline=None) as stream:
                proofs = [
                    (label, " ".join(body))
                    for _, _, label, op, body in stream_statements(entry, stream)
                    if op == "$p"
                ]
            data = db.read_block(_reader_key(proofs), table="static_v1")
            assert data is not None
            view = View.load(data)
            keys: set[str] = set()
            for ref in view.rows():
                row = index.row(ref)
                assert row is not None
                keys.update(row)
            names = sorted(keys)
            rng.shuffle(names)
            result.append((view, names))
    assert len(result) == 118 and not cache.stats.errors
    return result


def compare(entry: Path, directory: Path, runs: int) -> None:
    assert runs > 0
    views = sample(entry, AnalysisCache(directory))
    for width in (1, 4, 8, 16, 32, 64, 128, 512):
        cases = [(view, set(names[:width])) for view, names in views]
        times: dict[str, list[float]] = {"columns": [], "rows": []}
        sizes: dict[str, int] = {}
        expected: list[set[int]] = []
        for i in range(runs):
            for method in ("rows", "columns") if i % 2 else ("columns", "rows"):
                cache = AnalysisCache(directory)
                result: list[set[int]] = []
                with cache.session() as db:
                    index = ReaderIndex(db)
                    start = process_time_ns()
                    for view, suspect in cases:
                        if method == "columns":
                            hits = index.select(view, suspect)
                            assert hits is not None
                            result.append(set(chain.from_iterable(hits.values())))
                        else:
                            matches = set()
                            for j, ref in enumerate(view.rows()):
                                row = index.row(ref)
                                assert row is not None
                                if not suspect.isdisjoint(row):
                                    matches.add(j)
                            result.append(matches)
                    times[method].append(round((process_time_ns() - start) / 1e6, 3))
                assert not cache.stats.errors
                sizes[method] = cache.stats.static_read_bytes
                if expected:
                    assert result == expected
                expected = result
        print(
            json.dumps(
                dict(
                    blocks=len(cases),
                    cap=width,
                    selected=sum(len(names) for _, names in cases),
                    matched=sum(map(len, expected)),
                    cpu_ms=times,
                    medians_ms={k: median(v) for k, v in times.items()},
                    value_bytes=sizes,
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("warm_cache", type=Path)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    compare(args.database, args.warm_cache, args.runs)
