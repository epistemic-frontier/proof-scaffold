"""In-memory implementation. Build reverse edges only on demand."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cached_property
from types import MappingProxyType

from skfd.proof.slice import Contract

from .facts import Declaration, Fact, Origin, References, Site, Unavailable, Words


@dataclass(frozen=True)
class Snapshot:
    entry: str
    imports: Mapping[str, str]
    compared_imports: tuple[str, ...]
    declarations: Mapping[str, Declaration]
    unavailable: Mapping[Fact, str]
    _description_lines: Mapping[str, tuple[tuple[int, str], ...]]
    _exports: Mapping[str, str | None]
    _contracts: Mapping[str, Contract]
    _earlier: Mapping[str, Site]
    _labels: Mapping[str, Origin]
    _constants: Mapping[str, Origin]
    _references: Mapping[str, References]
    _calls: Mapping[str, Mapping[str, int]]

    def _require(self, fact: Fact) -> None:
        if fact in self.unavailable:
            raise Unavailable(self.unavailable[fact])

    def description(self, label: str) -> Words:
        self._require(Fact.DESCRIPTIONS)
        return tuple(
            (number, word)
            for number, text in self._description_lines[label]
            for word in text.split(" ")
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
        return self._calls[label]

    @cached_property
    def _incoming(self) -> Mapping[str, Mapping[str, int]]:
        rows: dict[str, dict[str, int]] = {
            key: {} for key, d in self.declarations.items() if d.kind in ("$a", "$p")
        }
        for caller, calls in self._calls.items():
            for name, count in calls.items():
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
                        name for name in self._calls[key] if name in self.declarations
                    )
        return frozenset(visited)
