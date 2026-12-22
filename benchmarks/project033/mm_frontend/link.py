"""R24 private link results. Row and symbol IDs belong to one frozen request."""

from __future__ import annotations

import mmap
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from importlib import import_module
from struct import Struct, unpack_from
from typing import NamedTuple, Protocol, cast

from skfd.core.diag import Diagnostic, LinkerDiagError
from skfd.core.origin import OriginTable
from skfd.core.symbols import SymbolInterner
from skfd.core.unit import ProofUnitIR, UnitKind
from skfd.linker.api import resolve
from skfd.linker.passes.stage4_topo_sort import cycle_error, foundation_error
from skfd.verifier.mmverify import MMError

from . import Plan, Resolver
from .unit import KINDS, NONE, Definition, Unit, batch

_HEAD = Struct("<8s7I")
_SITE = Struct("<6I")
_CALL = Struct("<3I")


class Kernel(Protocol):
    def link_units(
        self, defs: list[Definition], units: list[Unit], compressed: bool
    ) -> bytes: ...
    def link_native(
        self, entry: bytes, policy: Resolver, name: str, kind: int, compressed: bool
    ) -> bytes: ...


class Site(NamedTuple):
    line: int
    assertion: int
    origin: int
    start: int
    end: int
    source_line: int


class Result:
    """Read sections in place. Validate directory extents before using any range."""

    def __init__(self, raw: bytes | mmap.mmap) -> None:
        if len(raw) < _HEAD.size:
            raise ValueError("truncated link image")
        magic, n, s, rows, proofs, edges, names, output = _HEAD.unpack_from(raw)
        self.data = raw
        self.symbols, self.rows, self.proofs, self.edges = (
            int(s),
            int(rows),
            int(proofs),
            int(edges),
        )
        self._offsets = _HEAD.size + n * 4
        self._sites = self._offsets + (s + 1) * 4
        self._calls = self._sites + rows * _SITE.size
        self._targets = self._calls + proofs * _CALL.size
        self._names = self._targets + edges * 4
        self.output = self._names + names
        if (
            magic != b"SKFDLK24"
            or not n
            or proofs > rows
            or self.output + output != len(raw)
            or unpack_from("<I", raw, self._offsets)[0]
            or unpack_from("<I", raw, self._offsets + 4 * s)[0] != names
        ):
            raise ValueError("invalid link image")
        self.order: tuple[int, ...] = unpack_from(f"<{n}I", raw, _HEAD.size)
        if sorted(self.order) != list(range(n)):
            raise ValueError("invalid unit order")

    def name(self, sid: int) -> str:
        if not 0 <= sid < self.symbols:
            raise IndexError(sid)
        a, b = unpack_from("<II", self.data, self._offsets + sid * 4)
        if not 0 <= a < b <= self.output - self._names:
            raise ValueError("invalid name range")
        return self.data[self._names + a : self._names + b].decode()

    def sites(self) -> Iterator[Site]:
        previous = 0
        for i in range(self.rows):
            row = Site(*_SITE.unpack_from(self.data, self._sites + i * _SITE.size))
            if (
                row.line <= previous
                or (row.assertion != NONE and row.assertion >= self.symbols)
                or (
                    row.source_line
                    and (row.start >= row.end or row.origin == NONE or row.end == NONE)
                )
            ):
                raise ValueError("invalid source site")
            previous = row.line
            yield row

    def graph(self) -> Iterator[tuple[int, tuple[int, ...]]]:
        cursor = 0
        for i in range(self.proofs):
            sid, start, stop = _CALL.unpack_from(
                self.data, self._calls + i * _CALL.size
            )
            if not (sid < self.symbols and cursor == start <= stop <= self.edges):
                raise ValueError("invalid edge range")
            targets = unpack_from(
                f"<{stop-start}I", self.data, self._targets + start * 4
            )
            if any(t >= self.symbols for t in targets):
                raise ValueError("invalid target")
            yield sid, targets
            cursor = stop
        if cursor != self.edges:
            raise ValueError("incomplete graph")

    def artifact(self) -> bytes:
        return self.data[self.output :]

    def digest(self) -> str:
        with memoryview(self.data)[self.output :] as mm:
            return sha256(mm).hexdigest()


def _failure(exc: ValueError) -> None:
    if len(exc.args) != 3 or not isinstance(exc.args[2], list):
        return
    tag, site, values = exc.args
    site = -1 if site == NONE else site
    if tag == "cycle":
        raise cycle_error(values, site) from exc
    if tag == "foundation":
        raise foundation_error(values[0], values[1], site) from exc
    if tag == "compression":
        raise LinkerDiagError(
            Diagnostic("E_COMPRESSED_PROOF", values[0], site)
        ) from exc
    if tag == "decode":
        raise MMError(values[0]) from exc
    if tag == "unit":
        raise ValueError(values[0]) from exc


def link(
    units: list[ProofUnitIR],
    origins: OriginTable,
    symbols: SymbolInterner,
    *,
    compressed: bool = False,
) -> Result:
    """Strict, resolved units. Access and manifest policy remain host responsibilities."""
    _, resolved = resolve(units, origins, symbols, 1)
    engine = cast(Kernel, import_module("skfd_analysis_baseline"))
    defs, rows = batch(resolved, symbols)
    try:
        return Result(engine.link_units(defs, rows, compressed))
    except ValueError as exc:
        _failure(exc)
        raise


def native(
    plan: Plan,
    *,
    name: str = "book",
    kind: UnitKind = "library",
    compressed: bool = False,
) -> Result:
    """Raw entry or include closure. Sites preserve file IDs and raw byte ranges."""
    engine = cast(Kernel, import_module("skfd_analysis_baseline"))
    try:
        return Result(
            plan._run(
                lambda raw, policy: engine.link_native(
                    raw, policy, name, KINDS.index(kind), compressed
                )
            )
        )
    except ValueError as exc:
        _failure(exc)
        raise


@dataclass(frozen=True)
class Handle:
    fd: int
    digest: str


@contextmanager
def publish(result: Result, *, binding: bytes) -> Iterator[Handle]:
    """One writer supplies the expected request identity out of band."""
    import fcntl

    shared = import_module("benchmarks.project030.native.shared_worker")
    fd = os.memfd_create("skfd-033-link", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    try:
        with os.fdopen(os.dup(fd), "wb") as out:
            out.write(result.data)
        fcntl.fcntl(fd, shared.ADD_SEALS, shared.SEALS)
        pin = sha256(sha256(binding).digest())
        pin.update(result.data)
        yield Handle(fd, pin.hexdigest())
    finally:
        os.close(fd)


@contextmanager
def attach(handle: Handle, *, binding: bytes) -> Iterator[Result]:
    import fcntl

    shared = import_module("benchmarks.project030.native.shared_worker")
    with os.fdopen(os.dup(handle.fd), "rb") as file:
        if fcntl.fcntl(file.fileno(), shared.GET_SEALS) & shared.SEALS != shared.SEALS:
            raise ValueError("unsealed link image")
        with mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as buf:
            pin = sha256(sha256(binding).digest())
            pin.update(buf)
            if pin.hexdigest() != handle.digest:
                raise ValueError("link image binding mismatch")
            yield Result(buf)
