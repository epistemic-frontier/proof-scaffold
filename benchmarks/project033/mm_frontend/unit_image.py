"""Read Rust unit sections by offset. Only selected projections become Python objects."""

from __future__ import annotations

import mmap
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import combinations
from struct import Struct, unpack_from
from types import MappingProxyType
from typing import NamedTuple
from weakref import WeakValueDictionary

from skfd.proof.session import ProofSession
from skfd.proof.slice import Contract, Hypothesis, TheoremSlice

from .unit import KINDS, NONE, OPS, TYPES

_HEADER = Struct("<8s6I")
_UNIT = Struct("<9I")
_SYMBOL = Struct("<6I")
_ROW = Struct("<16I")
_INDEX = Struct("<I")


class Site(NamedTuple):
    unit: int
    op: int
    label: int
    previous: int
    source: int
    start: int
    end: int
    line: int
    body: int
    refs: int
    slots: int
    pairs: int
    stop: int
    text: int
    limit: int
    ordinal: int


@dataclass(frozen=True)
class UnitView:
    name: str
    origin: str
    kind: str
    source: int
    begin: int
    end: int
    exports: tuple[int, ...]


class Reader:
    """An image reader lives within one mapping. No cross-version numeric IDs."""

    def __init__(self, data: bytes | mmap.mmap, offset: int = 0) -> None:
        if offset < 0 or offset + _HEADER.size > len(data):
            raise ValueError("truncated unit image")
        magic, n, s, r, nlabels, w, b = _HEADER.unpack_from(data, offset)
        self._buf = data
        self._artifact = ""
        self._named_lir_checked = False
        self._units = offset + _HEADER.size
        self._symbols = self._units + n * _UNIT.size
        self._rows = self._symbols + s * _SYMBOL.size
        self._labels = self._rows + r * _ROW.size
        self._words = self._labels + nlabels * _INDEX.size
        self._text = self._words + w * _INDEX.size
        if (
            magic != b"SKFDIR23"
            or not n
            or not r
            or nlabels > r
            or self._text + b != len(data)
        ):
            raise ValueError("invalid unit image header")
        self.symbols, self.rows, self.labels, self.words = (
            int(s),
            int(r),
            int(nlabels),
            int(w),
        )
        units = []
        cursor = 0
        for i in range(n):
            lo, mid, hi, kind, origin, start, end, first, last = _UNIT.unpack_from(
                data, self._units + i * _UNIT.size
            )
            if not (kind < len(KINDS) and cursor == start < end <= r):
                raise ValueError("invalid unit range")
            units.append(
                UnitView(
                    self.text(lo, mid),
                    self.text(mid, hi),
                    KINDS[kind],
                    origin,
                    start,
                    end,
                    self.ids(first, last),
                )
            )
            cursor = end
        if cursor != r:
            raise ValueError("incomplete unit directory")
        self.units = tuple(units)

    def text(self, lo: int, hi: int) -> str:
        if not 0 <= lo <= hi <= len(self._buf) - self._text:
            raise ValueError("invalid unit text range")
        return self._buf[self._text + lo : self._text + hi].decode("utf-8")

    def ids(self, lo: int, hi: int) -> tuple[int, ...]:
        if not 0 <= lo <= hi <= self.words:
            raise ValueError("invalid unit word range")
        return unpack_from(f"<{hi-lo}I", self._buf, self._words + 4 * lo)

    def row(self, index: int) -> Site:
        if not 0 <= index < self.rows:
            raise IndexError(index)
        s = Site(*_ROW.unpack_from(self._buf, self._rows + index * _ROW.size))
        if not (
            s.unit < len(self.units)
            and self.units[s.unit].begin <= index < self.units[s.unit].end
            and s.op < len(OPS)
            and (s.previous == NONE or s.previous < index)
            and (s.label < self.symbols if 5 <= s.op <= 8 else s.label == NONE)
            and s.body <= s.refs <= s.slots <= s.pairs <= s.stop <= self.words
            and (s.stop - s.pairs) % 2 == 0
            and s.text <= s.limit <= len(self._buf) - self._text
        ):
            raise ValueError("invalid unit row")
        return s

    def _symbol(self, sid: int) -> tuple[int, int, int, int, int, int]:
        if not 0 <= sid < self.symbols:
            raise ValueError("invalid symbol id")
        lo, mid, hi, kind, source, row = _SYMBOL.unpack_from(
            self._buf, self._symbols + sid * _SYMBOL.size
        )
        if (
            kind >= len(TYPES)
            or not lo <= mid < hi
            or (row != NONE and row >= self.rows)
        ):
            raise ValueError("invalid symbol")
        return lo, mid, hi, kind, source, row

    def symbol(self, sid: int) -> tuple[str, str, str, int, int]:
        lo, mid, hi, kind, source, row = self._symbol(sid)
        return self.text(lo, mid), self.text(mid, hi), TYPES[kind], source, row

    def name(self, sid: int) -> str:
        _, mid, hi, _, _, _ = self._symbol(sid)
        return self.text(mid, hi)

    def formula(self, row: Site) -> tuple[str, ...]:
        return tuple(map(self.name, self.ids(row.body, row.refs)))

    def references(self, row: Site) -> tuple[str, ...]:
        return tuple(map(self.name, self.ids(row.refs, row.slots)))

    def find(self, name: str, unit: int = 0) -> int:
        """Binary search the sorted label directory in place."""
        lo, hi = 0, self.labels
        while lo < hi:
            mid = (lo + hi) // 2
            (index,) = _INDEX.unpack_from(self._buf, self._labels + 4 * mid)
            r = self.row(index)
            key = (r.unit, self.name(r.label))
            if key == (unit, name):
                return int(index)
            if key < (unit, name):
                lo = mid + 1
            else:
                hi = mid
        raise KeyError((unit, name))

    def active(self, index: int) -> Iterator[int]:
        chain: list[int] = []
        prev = self.row(index).previous
        while prev != NONE:
            chain.append(prev)
            r = self.row(prev)
            if r.op not in (2, 3, 4, 5, 6):
                raise ValueError("invalid scope chain")
            prev = r.previous
        yield from reversed(chain)

    def hypothesis(self, index: int) -> Hypothesis:
        row = self.row(index)
        if row.op not in (5, 6):
            raise ValueError("invalid hypothesis")
        return Hypothesis(OPS[row.op], self.name(row.label), self.formula(row))

    def _check_names(self) -> None:
        # Builder vocabulary is typed by origin. A flat projection of even
        # one unit can erase distinctions if it uses two providers.
        seen: dict[str, int] = {}
        for i in range(self.rows):
            row = self.row(i)
            for sid in self.ids(row.body, row.refs):
                name = self.name(sid)
                if seen.setdefault(name, sid) != sid:
                    raise ValueError(
                        "relocate colliding symbols before projecting a named contract"
                    )
        self._named_lir_checked = True

    def contract(self, index: int) -> Contract:
        """Named v1 view for a single namespace. Other units need relocation."""
        if len(self.units) != 1:
            raise ValueError("relocate symbols before projecting a named contract")
        row = self.row(index)
        if not row.line and not self._named_lir_checked:
            self._check_names()
        if row.op not in (7, 8):
            raise ValueError("expected assertion")
        slots = self.ids(row.slots, row.pairs)
        if any(h >= index for h in slots):
            raise ValueError("invalid forward slot")
        pairs = self.ids(row.pairs, row.stop)
        # The typed order uses (origin, spelling). The named v1 view
        # orders by spelling alone, even for two distinct providers.
        names = (
            (self.name(x), self.name(y))
            for x, y in zip(pairs[::2], pairs[1::2], strict=True)
        )
        return Contract(
            tuple(map(self.hypothesis, slots)),
            self.formula(row),
            frozenset((a, b) if a < b else (b, a) for a, b in names),
        )


class Sessions:
    """Read-only authoring or normal seeds. The digest must come from a verified monolith.

    Keep no strong references to completed sessions. Each last active declaration
    of a family fixes the prior declarations of that family, even after a pop.
    """

    def __init__(
        self, reader: Reader, source_digest: str, *, verified_sha256: str
    ) -> None:
        if (
            not isinstance(reader._buf, mmap.mmap)
            or reader._buf.closed
            or reader._artifact != source_digest
        ):
            raise ValueError("session requires a live sealed source binding")
        if (
            len(reader.units) != 1
            or not source_digest
            or source_digest != verified_sha256
        ):
            raise ValueError("verified source digest mismatch")
        self.reader = reader
        self.digest = source_digest
        # Only materialized vocabulary is interned. No labels, frames or
        # revisions are kept alive by this per-reader pool.
        self._vocabulary: dict[int, str] = {}
        self._sets: WeakValueDictionary[int, frozenset[str]] = WeakValueDictionary()
        self._pairs: WeakValueDictionary[int, frozenset[tuple[str, str]]] = (
            WeakValueDictionary()
        )
        self._hyps: WeakValueDictionary[int, Hypothesis] = WeakValueDictionary()
        self._contracts: WeakValueDictionary[int, Contract] = WeakValueDictionary()
        self._environments: WeakValueDictionary[
            tuple[int, bool, tuple[str, ...]], TheoremSlice
        ] = WeakValueDictionary()

    def _terms(self, index: int) -> Iterator[str]:
        row = self.reader.row(index)
        for sid in self.reader.ids(row.body, row.refs):
            if sid not in self._vocabulary:
                self._vocabulary[sid] = self.reader.name(sid)
            yield self._vocabulary[sid]

    def _math(self, rows: list[int]) -> frozenset[str]:
        if not rows:
            return frozenset()
        result = self._sets.get(rows[-1])
        if result is None:
            result = frozenset(t for i in rows for t in self._terms(i))
            self._sets[rows[-1]] = result
        return result

    def _dv(self, rows: list[int]) -> frozenset[tuple[str, str]]:
        if not rows:
            return frozenset()
        result = self._pairs.get(rows[-1])
        if result is None:
            result = frozenset(
                pair for i in rows for pair in combinations(sorted(self._terms(i)), 2)
            )
            self._pairs[rows[-1]] = result
        return result

    def open(
        self, target: str, *, authoring: bool = True, references: Iterable[str] = ()
    ) -> ProofSession:
        if isinstance(references, str):
            raise TypeError("expected a collection of labels")
        r = self.reader
        index = r.find(target)
        requested = tuple(sorted(set(references)))
        key = (index, authoring, requested)
        cached = self._environments.get(key)
        if cached is not None:
            return ProofSession(cached)
        row = r.row(index)
        if row.op != 8 or row.line == 0:
            raise ValueError("session requires a native theorem")
        if not authoring and row.text != row.limit:
            raise ValueError("normal seed requires ordinary RPN")
        proof = () if authoring else r.references(row)
        groups: list[list[int]] = [[] for _ in range(5)]
        for i in r.active(index):
            groups[r.row(i).op - 2].append(i)
        active: dict[str, Hypothesis] = {}
        for i in sorted(groups[3] + groups[4]):
            h = self._hyps.get(i)
            if h is None:
                decl = r.row(i)
                h = Hypothesis(OPS[decl.op], r.name(decl.label), tuple(self._terms(i)))
                self._hyps[i] = h
            active[h.label] = h
        imports: dict[str, Contract] = {}
        for label in sorted(set(requested).union(proof) - active.keys()):
            try:
                earlier = r.find(label)
            except KeyError as exc:
                raise ValueError(f"unknown reference {label}") from exc
            if earlier >= index or r.row(earlier).op not in (7, 8):
                raise ValueError(f"invisible reference {label}")
            frame = self._contracts.get(earlier)
            if frame is None:
                frame = r.contract(earlier)
                self._contracts[earlier] = frame
            imports[label] = frame
        env = TheoremSlice(
            self.digest,
            target,
            r.formula(row),
            proof,
            self._math(groups[0]),
            self._math(groups[1]),
            self._dv(groups[2]),
            MappingProxyType(active),
            MappingProxyType(imports),
        )
        if env.anchors != r.contract(index).anchors(target):
            raise ValueError("public frame disagrees with recovered checking context")
        self._environments[key] = env
        return ProofSession(env)
