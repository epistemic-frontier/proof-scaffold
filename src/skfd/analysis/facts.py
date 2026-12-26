"""Read-only Metamath facts. Nothing in this module depends on a lint rule."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable

from skfd.proof.slice import Contract, Formula, Pair

Words = tuple[tuple[int, str], ...]


class Fact(StrEnum):
    DESCRIPTIONS = "descriptions"
    NAMES = "names"
    FRAMES = "frames"
    MATCHES = "matches"
    OWNERS = "owners"
    REFERENCES = "references"
    CALLS = "calls"
    DISTINCT = "distinct"
    PROOFS = "proofs"
    DIRECTIVES = "directives"


def requirements(requested: Set[Fact]) -> frozenset[Fact]:
    selected = set(requested)
    if Fact.CALLS in requested:
        selected.update((Fact.FRAMES, Fact.NAMES))
    if Fact.MATCHES in requested or Fact.DISTINCT in requested:
        selected.add(Fact.FRAMES)
    return frozenset(selected)


class Unavailable(LookupError):
    """An entire relation is missing or incomplete, so absence is not evidence."""


@dataclass(frozen=True, slots=True)
class Site:
    path: str
    line: int
    label: str


@dataclass(frozen=True, slots=True)
class Directive:
    """An inter-statement $j comment, with physical file and local predecessor."""

    path: str
    line: int
    text: str
    preceding: Site | None


@dataclass(frozen=True, slots=True)
class Demand:
    """A successful local replay and the first step reading each active pair."""

    used: tuple[tuple[Pair, int, str], ...]
    unused: tuple[Pair, ...]


@dataclass(frozen=True, slots=True)
class Distinct:
    """A source $d and the earlier, still-active declarations covering every pair."""

    site: Site
    variables: tuple[str, ...]
    types: tuple[str | None, ...]
    covered_by: tuple[Site, ...]


@dataclass(frozen=True, slots=True)
class Declaration:
    site: Site
    kind: str
    formula: Formula


@dataclass(frozen=True, slots=True)
class Origin:
    owner: str
    site: Site


@dataclass(frozen=True, slots=True)
class References:
    compressed: bool
    labels: tuple[str, ...]


class Queries(Protocol):
    """One immutable entry. Labels in graph queries are local to this entry."""

    @property
    def entry(self) -> str: ...
    @property
    def imports(self) -> Mapping[str, str]: ...
    @property
    def compared_imports(self) -> tuple[str, ...]: ...
    @property
    def declarations(self) -> Mapping[str, Declaration]: ...
    @property
    def unavailable(self) -> Mapping[Fact, str]: ...
    def demand(self, label: str) -> Demand: ...
    def directives(self) -> tuple[Directive, ...]: ...
    def proof_digest(self, label: str) -> bytes: ...
    def distinct_clauses(self) -> tuple[Distinct, ...]: ...
    def description(self, label: str) -> Words: ...
    def has_assertion(self, label: str) -> bool: ...
    def contract(self, label: str) -> Contract: ...
    def earlier(self, label: str) -> Site | None: ...
    def owner(self, label: str) -> Origin | None: ...
    def constant_owner(self, token: str) -> Origin | None: ...
    def provider(self, reference: str) -> str | None: ...
    def references(self, label: str) -> References: ...
    def direct_calls(self, label: str) -> Mapping[str, int]: ...
    def callers(self, label: str) -> Mapping[str, int]: ...
    def closure(self, root: str) -> frozenset[str]: ...


@runtime_checkable
class _BatchCallers(Protocol):
    def callers_for(self, labels: Iterable[str]) -> Mapping[str, Mapping[str, int]]: ...


def callers_for(q: Queries, labels: Iterable[str]) -> Mapping[str, Mapping[str, int]]:
    """A sparse batch with a fallback for any R3 backend."""
    if isinstance(q, _BatchCallers):
        return q.callers_for(labels)
    return {label: q.callers(label) for label in labels}
