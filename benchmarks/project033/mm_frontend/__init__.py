"""R22. File access policy, frozen inputs and independent differential checks."""

from __future__ import annotations

import io
import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from contextlib import contextmanager
from contextvars import ContextVar
from types import ModuleType
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from struct import Struct
from typing import Protocol, TypeVar, cast

from skfd.interop.mm import (
    Comment,
    IncludeGraph,
    Statement,
    iter_statements,
    stream_statements,
)

Place = tuple[int, int, int, int]
Fault = tuple[str, Place, list[Place]]
Counts = tuple[int, int, int, int, int]
Response = tuple[str, int, bytes]
Resolver = Callable[[int, int, str], Response]
Result = tuple[Fault | None, Counts, str, list[str]]
_T = TypeVar("_T")
_U32 = Struct("<I")
_SITE = Struct("<III")
_EDGE = Struct("<IIII")


class Backend(Protocol):
    def index_frontend(self, entry: bytes, policy: Resolver, count: int) -> bytes: ...

    def project_frontend(self, path: str, entry: bytes) -> tuple[str, bytes]: ...

    def frontend(self, entry: bytes, policy: Resolver, audit: bool) -> Result: ...


_installed: ContextVar[ModuleType | None] = ContextVar(
    "installed_mm_backend", default=None
)


def binding() -> ModuleType:
    return _installed.get() or import_module("skfd_analysis_baseline")


@contextmanager
def installed() -> Iterator[None]:
    """Pin the complete frontend through replay to one negotiated binary."""
    from skfd.kernel import negotiate

    choice = negotiate(
        "frontend", "units", "link", "replay", "calls", "edits", backend="native"
    )
    token = _installed.set(choice.require_native())
    try:
        yield
    finally:
        _installed.reset(token)


def backend() -> Backend:
    return cast(Backend, binding())


@dataclass(frozen=True)
class Edge:
    parent: int
    line: int
    name: str
    child: int
    reused: bool


@dataclass(frozen=True)
class Plan:
    root: Path
    paths: tuple[Path, ...]
    contents: tuple[bytes, ...]
    edges: tuple[Edge, ...]

    def identity(self) -> str:
        """Experimental plan identity, independent of checkout location and mtime."""
        digest = sha256(b"skfd.frontend.r22")
        digest.update(_U32.pack(len(self.paths)))
        for path, data in zip(self.paths, self.contents, strict=True):
            digest.update(_field(path.relative_to(self.root).as_posix()))
            digest.update(sha256(data).digest())
        for edge in self.edges:
            digest.update(_EDGE.pack(edge.parent, edge.line, edge.child, edge.reused))
            digest.update(_field(edge.name))
        return digest.hexdigest()

    def replay(self, engine: Backend, *, audit: bool) -> Result:
        return self._run(lambda entry, resolve: engine.frontend(entry, resolve, audit))

    def index(self, engine: Backend, count: int) -> bytes:
        return self._run(
            lambda entry, resolve: engine.index_frontend(entry, resolve, count)
        )

    def _run(self, invoke: Callable[[bytes, Resolver], _T]) -> _T:
        """Replay exactly the pinned requests, without consulting the filesystem."""
        edges = iter(self.edges)
        if not self.contents or len(self.paths) != len(self.contents):
            raise ValueError("inconsistent frozen file directory")
        discovered = 1

        def resolve(parent: int, line: int, name: str) -> Response:
            nonlocal discovered
            edge = next(edges, None)
            if edge is None or (parent, line, name) != (
                edge.parent,
                edge.line,
                edge.name,
            ):
                raise ValueError("include differs from the frozen plan")
            if edge.reused:
                if not 0 <= edge.child < discovered:
                    raise ValueError("unknown frozen file")
                return "known", edge.child, b""
            if edge.child != discovered or discovered >= len(self.contents):
                raise ValueError("nonconsecutive frozen file")
            discovered += 1
            return "new", edge.child, self.contents[edge.child]

        result = invoke(self.contents[0], resolve)
        if next(edges, None) is not None or discovered != len(self.contents):
            raise ValueError("incomplete frozen plan traversal")
        return result


class Rejected(ValueError):
    def __init__(self, error: Fault, paths: list[Path]) -> None:
        self.code, self.site, self.chain = error
        self.paths = tuple(paths)
        file, start, end, line = self.site
        super().__init__(f"{paths[file]}:{line} [{start},{end}) {self.code}")


def capture(
    engine: Backend, root: Path, entry: Path, *, audit: bool = True
) -> tuple[Plan, Result]:
    """Only Python may open files. A failed traversal publishes no plan or prefix."""
    root = root.resolve()
    entry = Path(os.path.abspath(entry))
    if not entry.is_relative_to(root) or entry.resolve() != entry:
        raise ValueError("entry outside package or through a symlink")
    paths, contents, known = [entry], [entry.read_bytes()], {entry: 0}
    edges: list[Edge] = []
    graph = IncludeGraph(root)

    def resolve(parent: int, line: int, name: str) -> Response:
        try:
            path = graph.resolve(paths[parent], name, line)
        except ValueError as exc:
            message = str(exc).removeprefix(f"{paths[parent]}:{line}: ")
            for prefix, code in (
                ("absolute include", "absolute"),
                ("include outside", "outside"),
                ("missing inclusion", "missing"),
            ):
                if message.startswith(prefix):
                    return code, 0, b""
            raise
        reused = path in known
        if not reused:
            known[path] = len(paths)
            paths.append(path)
            contents.append(path.read_bytes())
        child = known[path]
        edges.append(Edge(parent, line, name, child, reused))
        if reused:
            return "known", child, b""
        return "new", child, contents[child]

    result = engine.frontend(contents[0], resolve, audit)
    if result[0] is not None:
        if result[1:] != ((0, 0, 0, 0, 0), "", []):
            raise AssertionError("failed input published results")
        raise Rejected(result[0], paths)
    return Plan(root, tuple(paths), tuple(contents), tuple(edges)), result


def _field(text: str) -> bytes:
    raw = text.encode()
    return _U32.pack(len(raw)) + raw


def _words(words: Comment) -> bytes:
    return _U32.pack(len(words)) + b"".join(_U32.pack(n) + _field(s) for n, s in words)


def _events(
    plan: Plan, emit: Callable[[bytes], None], logical: Callable[[bytes], None]
) -> Counts:
    """Run the pre-existing Python reader on the same bytes, resolving paths anew."""
    ids = {path: i for i, path in enumerate(plan.paths)}

    class ReferenceGraph(IncludeGraph):
        def resolve(self, parent: Path, filename: str, line: int) -> Path:
            child = super().resolve(parent, filename, line)
            emit(
                b"I"
                + _EDGE.pack(ids[parent], line, ids[child], child in self.seen)
                + _field(filename)
            )
            return child

    graph = ReferenceGraph(plan.root)
    peak = 0

    def reader(path: Path) -> Iterator[Statement]:
        nonlocal peak
        peak = max(peak, len(graph.active))
        i = ids[path]

        def comment(words: Comment) -> None:
            emit(b"C" + _U32.pack(i) + _words(words))

        def describe(file: Path, line: int, name: str, op: str, note: Comment) -> None:
            emit(b"D" + _words(note))
            logical(b"D" + _field(" ".join(w for _, w in note)))

        with io.TextIOWrapper(io.BytesIO(plan.contents[i]), encoding="utf-8") as stream:
            yield from stream_statements(
                path, stream, describe=describe, on_comment=comment
            )

    n = 0
    for path, line, label, op, body in iter_statements(
        plan.paths[0], graph, reader=reader
    ):
        row = _field(label) + _field(op) + _field(" ".join(body))
        emit(b"S" + _U32.pack(ids[path]) + _U32.pack(line) + row)
        logical(b"S" + row)
        n += 1
    return (
        len(graph.seen),
        n,
        len(graph.edges),
        sum(bool(x["reused"]) for x in graph.edges),
        peak,
    )


def _positions(raw: bytes, actual: str) -> int:
    """Independent raw token positions, including every delimiter and comment word."""
    text = raw.decode("utf-8")
    ascii_only = text.isascii()
    position = previous = count = 0
    line = 1
    digest = sha256()
    chunk = bytearray()
    for m in re.finditer(r"\r\n?|\n|\S+", text):
        if ascii_only:
            start, end = m.span()
        else:
            start = position + len(text[previous : m.start()].encode())
            end = start + len(m[0].encode())
            previous, position = m.end(), end
        if text[m.start()] in "\r\n":
            line += 1
            continue
        chunk.extend(_SITE.pack(start, end, line))
        count += 1
        if len(chunk) >= 1 << 20:
            digest.update(chunk)
            chunk.clear()
    digest.update(chunk)
    if actual != digest.hexdigest():
        raise AssertionError(f"position mismatch {actual} vs {digest.hexdigest()}")
    return count


def compare(plan: Plan, result: Result) -> dict[str, object]:
    error, counts, trace, positions = result
    if error or not trace or len(positions) != len(plan.contents):
        raise ValueError("need a complete audited traversal")
    digest = sha256()
    logical = sha256()
    reference = _events(plan, digest.update, logical.update)
    if counts != reference or digest.hexdigest() != trace:
        raise AssertionError(
            f"counts {counts} vs {reference}, events {trace} vs {digest.hexdigest()}"
        )
    words = sum(_positions(raw, positions[i]) for i, raw in enumerate(plan.contents))
    return dict(
        counts=counts,
        plan_sha256=plan.identity(),
        words=words,
        logical_sha256=logical.hexdigest(),
        events_sha256=trace,
        positions_sha256=positions,
        source_sha256=[sha256(b).hexdigest() for b in plan.contents],
    )
