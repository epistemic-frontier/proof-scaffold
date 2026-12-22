"""In-memory implementation. Build reverse edges only on demand."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from types import MappingProxyType

from skfd.proof.slice import Contract

from .facts import Declaration, Fact, Origin, References, Site, Unavailable, Words
from .usage import Postings

# Parallel tuples preserve first-use order without a hash table per theorem.
CallRow = tuple[tuple[str, ...], tuple[int, ...]]
Note = tuple[int, str]


@dataclass(frozen=True)
class Snapshot:
    entry: str
    imports: Mapping[str, str]
    compared_imports: tuple[str, ...]
    declarations: Mapping[str, Declaration]
    unavailable: Mapping[Fact, str]
    _description_lines: Mapping[str, Note]
    _exports: Mapping[str, str | None]
    _contracts: Mapping[str, Contract]
    _earlier: Mapping[str, Site]
    _labels: Mapping[str, Origin]
    _constants: Mapping[str, Origin]
    _references: Mapping[str, References]
    _calls: Mapping[str, CallRow]
    _postings: tuple[Postings, ...] = field(default=(), compare=False, repr=False)

    def _require(self, fact: Fact) -> None:
        if fact in self.unavailable:
            raise Unavailable(self.unavailable[fact])

    def description(self, label: str) -> Words:
        self._require(Fact.DESCRIPTIONS)
        start, text = self._description_lines[label]
        return tuple(
            (number, word)
            for number, line in enumerate(text.split("\n"), start)
            if line
            for word in line.split(" ")
        )

    def has_assertion(self, label: str) -> bool:
        self._require(Fact.NAMES)
        local = self.declarations.get(label)
        return (
            local is not None and local.kind in ("$a", "$p")
        ) or label in self._exports

    def provider(self, reference: str) -> str | None:
        self._require(Fact.NAMES)
        return self._exports.get(reference)

    def contract(self, label: str) -> Contract:
        self._require(Fact.FRAMES)
        return self._contracts[label]

    def earlier(self, label: str) -> Site | None:
        self._require(Fact.MATCHES)
        return self._earlier.get(label)

    def owner(self, label: str) -> Origin | None:
        self._require(Fact.OWNERS)
        return self._labels.get(label)

    def constant_owner(self, token: str) -> Origin | None:
        self._require(Fact.OWNERS)
        return self._constants.get(token)

    def references(self, label: str) -> References:
        self._require(Fact.REFERENCES)
        return self._references[label]

    def direct_calls(self, label: str) -> Mapping[str, int]:
        self._require(Fact.CALLS)
        return MappingProxyType(dict(zip(*self._calls[label], strict=True)))

    @cached_property
    def _incoming(self) -> Mapping[str, Mapping[str, int]]:
        return self.callers_for(
            key for key, d in self.declarations.items() if d.kind in ("$a", "$p")
        )

    def callers_for(self, labels: Iterable[str]) -> Mapping[str, Mapping[str, int]]:
        """Build a temporary reverse index restricted to requested assertions."""
        self._require(Fact.CALLS)
        rows: dict[str, dict[str, int]] = {}
        for label in labels:
            if self.declarations[label].kind not in ("$a", "$p"):
                raise KeyError(label)
            rows[label] = {}
        if not rows:
            return {}
        # For dense requests a sequential traversal wins over repeated seeks.
        if self._postings and len(rows) <= 128:
            for page in self._postings:
                page.collect(rows, self._calls)
        else:
            for caller, calls in self._calls.items():
                for name, count in zip(*calls, strict=True):
                    if name in rows:
                        rows[name][caller] = count
        return MappingProxyType({k: MappingProxyType(v) for k, v in rows.items()})

    def callers(self, label: str) -> Mapping[str, int]:
        self._require(Fact.CALLS)
        return self._incoming[label]

    def closure(self, root: str) -> frozenset[str]:
        self._require(Fact.CALLS)
        if root not in self._calls:
            raise KeyError(root)
        visited: set[str] = set()
        pending = [root]
        while pending:
            key = pending.pop()
            if key not in visited:
                visited.add(key)
                if key in self._calls:
                    pending.extend(
                        name
                        for name in self._calls[key][0]
                        if name in self.declarations
                    )
        return frozenset(visited)
