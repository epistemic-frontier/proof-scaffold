"""Isolate #5436 proof lookup and row recovery in fresh cache sessions."""

from __future__ import annotations

import argparse
import io
import json
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import median
from time import process_time_ns

from static_probe import _AFTER, _BEFORE

from skfd.analysis import AnalysisCache
from skfd.analysis.blocks import _pieces
from skfd.interop.mm import stream_statements
from skfd.interop.static_blocks import _names
from skfd.interop.static_index import ReaderIndex, Ref

Proof = tuple[str, str]


def changes(corpus: Path) -> list[list[Proof]]:
    before, after = corpus / "before.mm", corpus / "after.mm"
    assert sha256(before.read_bytes()).hexdigest() == _BEFORE
    assert sha256(after.read_bytes()).hexdigest() == _AFTER
    with before.open("rb") as f:
        known = {sha256(raw).digest() for raw in _pieces(f)}
    result = []
    with after.open("rb") as f:
        for raw in _pieces(f):
            if sha256(raw).digest() in known:
                continue
            with io.StringIO(raw.decode(), newline=None) as stream:
                result.append(
                    [
                        (label, " ".join(body))
                        for _, _, label, op, body in stream_statements(after, stream)
                        if op == "$p"
                    ]
                )
    assert len(result) == 9 and sum(map(len, result)) == 925
    return result


def trial(
    cache: AnalysisCache, groups: list[list[Proof]], method: str
) -> tuple[list[float], str]:
    # The live reader splits these for all three paths. Allocate new tokens
    # before each trial so Python cannot reuse hashes from earlier trials.
    proofs = [body.split() for group in groups for _, body in group]
    refs: list[Ref | None] = []
    with cache.session() as db:
        index = ReaderIndex(db)
        start = process_time_ns()
        keys = [
            [sha256((label + "\n" + body).encode()).digest() for label, body in group]
            for group in groups
        ]
        hashed = process_time_ns()
        for digests in keys:
            if method == "predict":
                refs.extend(index.locations(digests))
            else:
                refs.extend(index.locate(d) for d in digests)
        located = process_time_ns()
        if method == "pages":
            row = getattr(index, "row")
            rows = [row(ref) if ref else None for ref in refs]
        else:
            rows = [
                list(dict.fromkeys(_names(tokens))) if ref else None
                for ref, tokens in zip(refs, proofs, strict=True)
            ]
        end = process_time_ns()
    assert not cache.stats.errors
    assert refs.count(None) == rows.count(None) == 4
    assert sum(len(names) for names in rows if names) == 27493
    # Independent extraction in the original checker's order, outside timing.
    for names, tokens in zip(rows, proofs, strict=True):
        if names is None:
            continue
        tail = tokens[tokens.index("$=") + 1 :]
        assert tail[0] == "(" and names == list(
            dict.fromkeys(tail[1 : tail.index(")")])
        )
    digest = sha256(repr(list(zip(refs, rows, strict=True))).encode()).hexdigest()
    return [
        round(v / 1e6, 4)
        for v in (hashed - start, located - hashed, end - located, end - start)
    ], digest


def run(corpus: Path, directory: Path, repeats: int) -> None:
    assert repeats > 0
    groups = changes(corpus)
    # Ordered (segment, ordinal, distinct written names), pinned with R11.
    identities = {
        "edit": "b352aa5247785820a154f98e755168a606507437e46a9a5234b6e90ac9b7138a",
        "shuffle": "c5b3e34628d5b37f38da38a33086dbcedb9f4eefe61a772349920183767bc9ef",
    }
    for order in ("edit", "shuffle"):
        if order == "shuffle":
            rng = Random(3312)
            for group in groups:
                rng.shuffle(group)
        methods = (
            ["points", "predict"] if hasattr(ReaderIndex, "locations") else ["pages"]
        )
        results: dict[str, list[list[float]]] = {name: [] for name in methods}
        details = {}
        for _ in range(repeats):
            methods.reverse()
            for method in methods:
                cache = AnalysisCache(directory)
                times, identity = trial(cache, groups, method)
                assert identity == identities[order]
                results[method].append(times)
                s = cache.stats
                details[method] = dict(
                    bytes=s.static_read_bytes,
                    entries=s.static_locator_entries,
                    route_hits=getattr(s, "static_route_hits", 0),
                    route_pages=getattr(s, "static_route_reads", 0),
                    route_entries=getattr(s, "static_route_entries", 0),
                    name_pages=s.static_row_pages,
                    digest_pages=getattr(s, "static_digest_pages", 0),
                    predicted=getattr(s, "static_predicted_rows", 0),
                )
        for name, samples in results.items():
            print(
                json.dumps(
                    dict(
                        order=order,
                        method=name,
                        identity=identities[order],
                        fields=["digest", "locate", "restore", "total"],
                        median_cpu_ms=[median(x) for x in zip(*samples, strict=True)],
                        samples_ms=samples,
                        **details[name],
                    )
                ),
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("cold_cache", type=Path)
    parser.add_argument("--runs", type=int, default=15)
    args = parser.parse_args()
    run(args.corpus, args.cold_cache, args.runs)
