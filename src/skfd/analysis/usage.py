"""Persistent contributions to the local assertion call graph."""

from __future__ import annotations

import json
import os
import zlib
from bisect import bisect_left
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING

from .cache import _Session

if TYPE_CHECKING:
    from .snapshot import CallRow

# Keep small roots on the slot-only path. This affects cost, never validity.
_MIN_BYTES = 16 * 1024


@dataclass(frozen=True, slots=True)
class Postings:
    """One immutable transpose. Each byte names one caller in source order."""

    callers: tuple[str, ...]
    names: tuple[str, ...]
    offsets: tuple[int, ...]
    positions: bytes

    def collect(
        self, rows: dict[str, dict[str, int]], calls: Mapping[str, CallRow]
    ) -> None:
        for name, result in rows.items():
            i = bisect_left(self.names, name)
            if i == len(self.names) or self.names[i] != name:
                continue
            for position in self.positions[self.offsets[i] : self.offsets[i + 1]]:
                caller = self.callers[position]
                targets, counts = calls[caller]
                result[caller] = counts[targets.index(name)]


@dataclass(frozen=True, slots=True)
class _Row:
    proof: str
    calls: CallRow
    unused: tuple[str, ...]
    hypotheses: tuple[str, ...]


def transpose(rows: dict[str, _Row]) -> Postings:
    columns: dict[str, bytearray] = {}
    for i, row in enumerate(rows.values()):
        for name in row.calls[0]:
            if name not in columns:
                columns[name] = bytearray()
            columns[name].append(i)
    names = tuple(sorted(columns))
    positions = bytearray()
    offsets = [0]
    for name in names:
        positions.extend(columns[name])
        offsets.append(len(positions))
    return Postings(tuple(rows), names, tuple(offsets), bytes(positions))


def _encode(page: Postings, rows: dict[str, _Row]) -> bytes:
    ids = {name: i for i, name in enumerate(page.names)}
    records = [
        (
            label,
            r.proof,
            list(map(ids.__getitem__, r.calls[0])),
            r.calls[1],
            r.unused,
            r.hypotheses,
        )
        for label, r in rows.items()
    ]
    header = json.dumps(
        [page.names, page.offsets, records], separators=(",", ":")
    ).encode()
    return len(header).to_bytes(4, "big") + header + page.positions


def _page_key(callers: tuple[str, ...]) -> bytes:
    # A moved caller may be needed later in this same transaction. Never
    # overwrite a candidate with a page of different membership or order.
    return sha256(b"skfd.calls.2\0" + " ".join(callers).encode()).digest()


class CallGraph:
    """Partition the current proof stream independently of physical input blocks."""

    def __init__(
        self,
        session: _Session,
        entry: Path,
        exports: Mapping[str, str | None],
        imported_f: set[str],
    ) -> None:
        self.session = session
        self.assertions = set(exports)
        self.imported_f = imported_f
        self._symbols: dict[str, str] = {}
        self._rows: dict[str, _Row] = {}
        self._previous: dict[str, _Row] = {}
        self._prior: Postings | None = None
        self._pages: list[Postings] = []
        # The entry locates a disposable directory. Only the live proof
        # and bindings can validate any row it points to.
        self._directory = (
            b"D" + sha256(b"skfd.directory.1\0" + os.fsencode(entry)).digest()
        )
        self._old = session.read_block(self._directory, table="graph_v1")
        self._index: dict[str, bytes] = {}
        if self._old is not None:
            for group in json.loads(self._old):
                key = _page_key(tuple(group))
                self._index.update(dict.fromkeys(group, key))
        self._key = b""
        self._proof = ""

    def _load(self, key: bytes) -> None:
        self._previous.clear()
        self._prior = None
        self._key = key
        raw = self.session.read_block(self._key, table="graph_v1")
        if raw is None:
            return
        end = 4 + int.from_bytes(raw[:4], "big")
        words, offsets, records = json.loads(raw[4:end])
        intern = self._symbols.setdefault
        names = tuple(intern(w, w) for w in words)
        for caller, proof, ids, counts, unused, hyps in records:
            calls = tuple(map(names.__getitem__, ids)), tuple(counts)
            self._previous[caller] = _Row(proof, calls, tuple(unused), tuple(hyps))
        self._prior = Postings(tuple(self._previous), names, tuple(offsets), raw[end:])

    def restore(
        self, label: str, proof: list[str], mandatory: int, active: set[str]
    ) -> CallRow | None:
        key = self._index.get(label)
        if key is not None and key != self._key:
            self._load(key)
        # Tokens contain no whitespace. Scope affects slots only by the
        # implicit prefix length and the classes of explicit references.
        self._proof = sha256(
            mandatory.to_bytes(8, "big") + " ".join(proof).encode()
        ).hexdigest()
        old = self._previous.get(label)
        if old is None or old.proof != self._proof:
            return None
        if not (
            self.assertions.issuperset(old.calls[0])
            and self.assertions.issuperset(old.unused)
            and self.assertions.isdisjoint(old.hypotheses)
            and all(h in active or h in self.imported_f for h in old.hypotheses)
        ):
            self.session.stats.binding_misses += 1
            return None
        self.session.stats.calls_reused += 1
        self._append(label, old)
        return old.calls

    def record(self, label: str, refs: list[str], calls: CallRow) -> None:
        # All references have been resolved successfully, even the ones
        # never selected by the compressed code.
        explicit = set(refs)
        hyps = explicit - self.assertions
        unused = explicit.difference(hyps, calls[0])
        self._append(
            label, _Row(self._proof, calls, tuple(sorted(unused)), tuple(sorted(hyps)))
        )

    def _append(self, label: str, row: _Row) -> None:
        self._rows[label] = row
        # Content-defined cuts re-synchronize after insertion or deletion.
        if len(self._rows) == 256 or not (zlib.crc32(label.encode()) & 127):
            self._flush()

    def _flush(self) -> None:
        if not self._rows:
            return
        page = self._prior
        if (
            page is not None
            and page.callers == tuple(self._rows)
            and all(self._previous[k] is v for k, v in self._rows.items())
        ):
            self.session.stats.graph_reused += 1
        else:
            page = transpose(self._rows)
            self.session.stats.graph_built += 1
            self.session.write_block(
                _page_key(page.callers), _encode(page, self._rows), table="graph_v1"
            )
        self._pages.append(page)
        self._rows.clear()

    def finish(self) -> tuple[Postings, ...]:
        self._flush()
        directory = json.dumps(
            [page.callers for page in self._pages], separators=(",", ":")
        ).encode()
        if directory != self._old:
            self.session.write_block(self._directory, directory, table="graph_v1")
        return tuple(self._pages)
