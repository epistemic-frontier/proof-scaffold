"""In-memory implementation. Build reverse edges only on demand."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from types import MappingProxyType

from skfd.proof.slice import Contract

from . import descriptions
from .cache import AnalysisCache
from .descriptions import Note as Note
from .facts import (
    Declaration,
    Demand,
    Directive,
    Distinct,
    Fact,
    Origin,
    References,
    Site,
    Unavailable,
    Words,
)
from .usage import Postings

# Parallel tuples preserve first-use order without a hash table per theorem.
CallRow = tuple[tuple[str, ...], tuple[int, ...]]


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
    _cache: AnalysisCache | None = field(default=None, compare=False, repr=False)
    _notes_cover_names: bool = field(default=False, compare=False, repr=False)
    _name_revision: str | None = field(default=None, compare=False, repr=False)

    _distinct: tuple[Distinct, ...] = ()
    _digests: Mapping[str, bytes] = field(default_factory=dict)

    _demands: Mapping[str, Demand | str] = field(default_factory=dict)

    _directives: tuple[Directive, ...] = ()

    def directives(self) -> tuple[Directive, ...]:
        self._require(Fact.DIRECTIVES)
        return self._directives

    def demand(self, label: str) -> Demand:
        self._require(Fact.FRAMES)
        result = self._demands.get(label)
        if not isinstance(result, Demand):
            raise Unavailable(result or "Unknown or unrequested theorem")
        return result

    def distinct_clauses(self) -> tuple[Distinct, ...]:
        self._require(Fact.DISTINCT)
        return self._distinct

    def proof_digest(self, label: str) -> bytes:
        self._require(Fact.PROOFS)
        return self._digests[label]

    def _require(self, fact: Fact) -> None:
        if fact in self.unavailable:
            raise Unavailable(self.unavailable[fact])

    def description(self, label: str) -> Words:
        self._require(Fact.DESCRIPTIONS)
        start, text = self._description_lines[label]
        return descriptions.words(text, start)

    @cached_property
    def _markup(self) -> descriptions.MarkupIndex:
        return descriptions.project(self._description_lines, self._cache)

    def description_markup(self) -> descriptions.MarkupIndex:
        self._require(Fact.DESCRIPTIONS)
        return self._markup

    def absent_names(self, targets: frozenset[str]) -> frozenset[str]:
        self._require(Fact.NAMES)
        if self._cache is None:
            return frozenset(t for t in targets if not self.has_assertion(t))
        # The reader supplies a note even for assertions without a comment.
        local = (
            self._description_lines.keys()
            if self._notes_cover_names
            else (n for n, d in self.declarations.items() if d.kind in ("$a", "$p"))
        )
        return descriptions.resolve(
            self, self._name_revision, local, self._exports, targets, self._cache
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
