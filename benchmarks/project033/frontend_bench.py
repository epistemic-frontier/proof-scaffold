"""R22. Compare complete statement streams. Timing excludes audit serialization."""

from __future__ import annotations

import argparse
import json
import tempfile
from collections.abc import Iterator
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter

from mm_frontend import Backend, Counts, backend, capture, compare
from lint_cost import fixture, validate
from resident_bench import FACTS

from skfd.interop.mm import IncludeGraph, Statement, iter_statements, read_statements


def split(data: bytes, folder: Path) -> Path:
    """Cut after seven actual block openings in the pinned set.mm sample."""
    (folder / "parts").mkdir()
    marker = b"\n  ${\n"
    cuts = [0]
    for i in range(1, 8):
        offset = data.index(marker, len(data) * i // 8) + len(marker)
        if offset <= cuts[-1]:
            raise ValueError("split needs seven separate boundaries")
        cuts.append(offset)
    cuts.append(len(data))
    for i in range(8):
        source = data[cuts[i] : cuts[i + 1]]
        if i < 7:
            # Even-numbered parents resolve within parts. Odd use root fallback.
            prefix = "parts/" if i % 2 else ""
            source += f"$[ {prefix}{i+1}.mm $]\n".encode()
        (folder / "parts" / f"{i}.mm").write_bytes(source)
    entry = folder / "book.mm"
    entry.write_bytes(b"$[ parts/0.mm $] $[ ./parts/3.mm $]\n")
    return entry


def audit(engine: Backend, path: Path) -> dict[str, object]:
    plan, result = capture(engine, path.parent, path)
    report = compare(plan, result)
    # No open file or current path can participate in this second traversal.
    if result != plan.replay(engine, audit=True):
        raise ValueError("frozen file plan changed trace")
    return report


def python_counts(entry: Path) -> Counts:
    graph = IncludeGraph(entry.parent)
    peak = 0

    def reader(path: Path) -> Iterator[Statement]:
        nonlocal peak
        peak = max(peak, len(graph.active))
        yield from read_statements(
            path, describe=lambda *_: None, on_comment=lambda _: None
        )

    total = sum(1 for _ in iter_statements(entry, graph, reader=reader))
    return (
        len(graph.seen),
        total,
        len(graph.edges),
        sum(bool(e["reused"]) for e in graph.edges),
        peak,
    )


def timings(engine: Backend, entry: Path, expected: Counts) -> dict[str, object]:
    # Pair adjacent fresh requests and balance first place. No fact or row export.
    rust: list[float] = []
    python: list[float] = []
    for first in (True, False, False, True):
        for native in (first, not first):
            start = perf_counter()
            if native:
                counts = capture(engine, entry.parent, entry, audit=False)[1][1]
            else:
                counts = python_counts(entry)
            elapsed = perf_counter() - start
            if counts != expected:
                raise ValueError(f"unexpected traversal {counts}")
            (rust if native else python).append(elapsed)
    return dict(
        rust_s=rust,
        python_s=python,
        paired_speedup=median(py / rs for py, rs in zip(python, rust, strict=True)),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--project",
        action="store_true",
        help="feed R22 events into the existing analysis consumer",
    )
    modes.add_argument("--time", action="store_true", help="time the two layouts only")
    args = parser.parse_args()
    corpus = args.corpus.resolve()
    native = backend()
    logical = None
    report: dict[str, object]
    for name, case in [("set", "warm"), ("before", "seed"), ("after", "edit")]:
        if args.time and name != "set":
            continue
        pin = sha256(fixture(corpus, case)).hexdigest()
        path = corpus / f"{name}.mm"
        if args.project:
            digest, payload = native.project_frontend(str(path), fixture(corpus, case))
            if digest != FACTS[name]:
                raise ValueError(f"R18 facts changed on {name}")
            review = validate(path, case, 0, payload)
            report = dict(
                facts_sha256=digest,
                source_sha256=pin,
                findings=review["findings"],
                normalized_stdout_sha256=review["normalized_stdout_sha256"],
            )
        elif args.time:
            report = timings(native, path, (1, 257577, 0, 0, 1))
        else:
            report = audit(native, path)
            if report["source_sha256"] != [pin]:
                raise ValueError("input changed during capture")
            if name == "set":
                logical = report["logical_sha256"]
        print(json.dumps(dict(name=name, **report), sort_keys=True), flush=True)
    if args.project:
        return
    with tempfile.TemporaryDirectory() as tmp:
        path = split(fixture(corpus, "warm"), Path(tmp).resolve())
        expected = (9, 257577, 9, 1, 9)
        if args.time:
            report = timings(native, path, expected)
        else:
            report = audit(native, path)
            if report["counts"] != expected or logical != report["logical_sha256"]:
                raise ValueError("split changed the statements or descriptions")
        print(json.dumps(dict(name="split", **report), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
