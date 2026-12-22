"""R24. Isolated full links and independent verification of the emitted bytes."""

from __future__ import annotations

import argparse
import json
import os
import resource
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Iterator
from hashlib import file_digest, sha256
from pathlib import Path
from time import perf_counter

from frontend_bench import split
from mm_frontend import backend, capture
from mm_frontend.link import native
from mm_frontend.unit import NONE
from static_probe import _AFTER, _BASE, _BEFORE

from skfd.core.origin import OriginTable
from skfd.core.symbols import SymbolInterner
from skfd.core.source_map import SourceMapEntry
from skfd.interop.mm import read_unit
from skfd.linker.api import LinkerV1
from skfd.linker.passes.stage6_relocation import run as relocate
from skfd.web.theorem_browser import build_theorem_graph


def pin(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def digest(items: Iterable[object]) -> str:
    h = sha256()
    for item in items:
        h.update(json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode())
        h.update(b"\n")
    return h.hexdigest()


def raw(path: Path, dest: Path) -> dict[str, object]:
    start = perf_counter()
    plan, _ = capture(backend(), path.parent, path, audit=False)
    read = perf_counter()
    result = native(plan)
    finish = perf_counter()
    hwm = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    paths = [p.relative_to(path.parent).as_posix() for p in plan.paths]

    def locations() -> Iterator[tuple[int, str, int]]:
        for s in result.sites():
            if s.origin == NONE:
                # The two synthesized outer braces inherit the entry's unit origin.
                if not (s.assertion == NONE and s.source_line == 0):
                    raise ValueError("unexpected synthetic assertion")
                yield s.line, paths[0], 1
            else:
                if not s.end <= len(plan.contents[s.origin]):
                    raise ValueError("source range exceeds file")
                yield s.line, paths[s.origin], s.source_line

    with memoryview(result.data)[result.output :] as mm:
        dest.write_bytes(mm)
    return dict(
        read_s=read - start,
        link_s=finish - read,
        peak_kib=hwm,
        image_bytes=len(result.data),
        sha256=result.digest(),
        size=dest.stat().st_size,
        names=digest(result.name(i) for i in range(result.symbols)),
        sites=digest(locations()),
        site_count=result.rows,
        assertions=digest(
            (result.name(s.assertion), s.line)
            for s in result.sites()
            if s.assertion != NONE
        ),
        assertion_count=sum(s.assertion != NONE for s in result.sites()),
        graph=digest(result.graph()),
        theorems=result.proofs,
        edge_count=result.edges,
    )


def reference(path: Path, dest: Path) -> dict[str, object]:
    origins, symbols = OriginTable(), SymbolInterner()
    start = perf_counter()
    unit = read_unit(
        path,
        name="book",
        kind="library",
        interner=symbols,
        origins=origins,
        dependencies={},
        root=path.parent,
    )
    read = perf_counter()
    res = LinkerV1.link(
        units=[unit], origin_table=origins, interner=symbols, conformance_level=1
    )
    finish = perf_counter()
    hwm = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    data = res.mm_text.encode()
    if data != dest.read_bytes():
        raise ValueError("emitted bytes differ")

    def locations(entries: list[SourceMapEntry]) -> Iterator[tuple[int, str, int]]:
        paths: dict[str, str] = {}
        for item in entries:
            origin = origins.get(item.origin)
            if origin.file not in paths:
                paths[origin.file] = (
                    Path(origin.file).relative_to(path.parent).as_posix()
                )
            yield item.line, paths[origin.file], origin.line

    report: dict[str, object] = dict(
        read_s=read - start,
        link_s=finish - read,
        peak_kib=hwm,
        sha256=sha256(data).hexdigest(),
        size=len(data),
        names=digest(relocate(res.ctx.symtab).values()),
        sites=digest(locations(res.source_map.entries)),
        site_count=len(res.source_map.entries),
        assertions=digest(res.label_lines.items()),
        assertion_count=len(res.label_lines),
    )
    del res, data
    graph = build_theorem_graph(
        units=[unit], origin_table=origins, interner=symbols, conformance_level=1
    )
    report.update(
        graph=digest(sorted(graph.edges.items())),
        theorems=len(graph.edges),
        edge_count=sum(map(len, graph.edges.values())),
    )
    return report


def verify(path: Path, expected: str, count: int) -> None:
    for cmd in (
        [sys.executable, "-m", "skfd.verifier.mmverify", str(path)],
        [os.environ["METAMATH_KNIFE"], "--verify", "--split", str(path)],
    ):
        if pin(path) != expected:
            raise ValueError("verification input changed")
        r = subprocess.run(cmd, capture_output=True)
        data = r.stdout + r.stderr
        if (
            r.returncode
            or (
                (cmd[2] == "skfd.verifier.mmverify")
                and data.count(b"verifying ") != count
            )
            or ("--verify" in cmd and b"0 diagnostics issued" not in data)
        ):
            raise ValueError((r.returncode, data[-500:]))
    if pin(path) != expected:
        raise ValueError("linked artifact changed")


def audit(corpus: Path, name: str, root: Path) -> dict[str, object]:
    source = "set" if name == "split" else name
    path = corpus / f"{source}.mm"
    source_pin = pin(path)
    if source_pin != {"set": _BASE, "before": _BEFORE, "after": _AFTER}[source]:
        raise ValueError("source identity mismatch")
    if name == "split":
        path = split(path.read_bytes(), root)
    out = root / "result.mm"

    def run(side: str) -> dict[str, object]:
        r = subprocess.run(
            [sys.executable, __file__, str(path), "--worker", side, "--out", str(out)],
            check=True,
            stdout=subprocess.PIPE,
        )
        return dict(json.loads(r.stdout))

    rust = run("rust")
    py = run("python")
    metrics = {}
    for side, values in (("rust", rust), ("python", py)):
        metrics[side] = {k: values.pop(k) for k in ("read_s", "link_s", "peak_kib")}
    image = rust.pop("image_bytes")
    if rust != py:
        raise ValueError({k: (v, py[k]) for k, v in rust.items() if v != py[k]})
    if pin(out) != rust["sha256"]:
        raise ValueError("artifact changed during comparison")
    if name != "split":
        verify(out, str(rust["sha256"]), int(str(rust["theorems"])))
    return dict(
        case=name, source=source_pin, metrics=metrics, image_bytes=image, **rust
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--worker", choices=("rust", "python"))
    p.add_argument("--out", type=Path)
    p.add_argument(
        "--case", choices=("set", "before", "after", "split"), action="append"
    )
    args = p.parse_args()
    path = args.path.resolve()
    if args.worker:
        print(json.dumps((raw if args.worker == "rust" else reference)(path, args.out)))
        return
    verified: set[str] = set()
    for name in args.case or ("set", "before", "after", "split"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            row = audit(path, name, root)
            key = str(row["sha256"])
            if name == "split" and key not in verified:
                if "set" in (args.case or ["set"]):
                    raise ValueError("split does not reproduce verified monolith")
                verify(root / "result.mm", key, int(str(row["theorems"])))
            verified.add(key)
            print(json.dumps(row, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
