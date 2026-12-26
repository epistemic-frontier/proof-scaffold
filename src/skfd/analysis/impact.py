"""Cross-revision evidence for a Metamath entry. No write or verifier authority."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import cached_property
from types import MappingProxyType

from skfd.proof.slice import Formula, Pair

from .annotations import UsageIndex, usage_index
from .facts import Fact, Queries, Unavailable, callers_for


def theorems(q: Queries) -> Iterator[str]:
    return (k for k, d in q.declarations.items() if d.kind == "$p")


def _require(q: Queries, fact: Fact) -> None:
    if fact in q.unavailable:
        raise Unavailable(q.unavailable[fact])


@dataclass(frozen=True)
class Support:
    """Version-local labels, with a common bit assignment for both revisions."""

    labels: tuple[str, ...]
    masks: Mapping[str, int]

    def names(self, bits: int) -> tuple[str, ...]:
        out: list[str] = []
        while bits:
            one = bits & -bits
            out.append(self.labels[one.bit_length() - 1])
            bits ^= one
        return tuple(out)

    def path(self, q: Queries, label: str, axiom: str) -> tuple[str, ...]:
        """One decoded route to a selected $a. No recursive stack or stored paths."""
        bit = self.masks[axiom]
        if not bit or not self.masks[label] & bit:
            raise Unavailable(f"{label}: no path to {axiom}")
        route = [label]
        while label != axiom:
            label = next(k for k in q.direct_calls(label) if self.masks[k] & bit)
            route.append(label)
        return tuple(route)

    def via(self, q: Queries, label: str, bits: int) -> dict[str, str]:
        """One direct witness per changed dependency, in this version only."""
        out: dict[str, str] = {}
        for ref in q.direct_calls(label):
            if not bits:
                break
            covered = bits & self.masks[ref]
            for axiom in self.names(covered):
                out[axiom] = ref
            bits ^= covered
        return out


def support(
    q: Queries,
    labels: tuple[str, ...],
    *,
    replace_calls: Mapping[str, set[str]] | None = None,
) -> Support:
    """Propagate exact reachable $a labels once, in declaration order."""
    _require(q, Fact.CALLS)
    if q.imports:
        raise Unavailable(
            "Axiom closure crosses a package boundary. Compare linked databases."
        )
    slots = {label: i for i, label in enumerate(labels)}
    masks: dict[str, int] = {}
    for k, d in q.declarations.items():
        if d.kind == "$a":
            masks[k] = 1 << slots[k] if k in slots else 0
        elif d.kind == "$p":
            bits = 0
            calls = (
                replace_calls[k]
                if replace_calls and k in replace_calls
                else q.direct_calls(k)
            )
            for ref in calls:
                if ref not in masks:
                    raise Unavailable(f"{k}: missing earlier assertion {ref}")
                bits |= masks[ref]
            masks[k] = bits
    return Support(labels, MappingProxyType(masks))


@dataclass(frozen=True, slots=True)
class CallerChange:
    label: str
    before: Mapping[str, int]
    after: Mapping[str, int]


def caller_changes(before: Queries, after: Queries) -> Iterator[CallerChange]:
    """Transpose only columns touched by changed, added or deleted calls."""
    for q in (before, after):
        _require(q, Fact.CALLS)
    old = set(theorems(before))
    new = set(theorems(after))
    touched = old ^ new
    for k in old | new:
        a = before.direct_calls(k) if k in old else {}
        b = after.direct_calls(k) if k in new else {}
        if a != b:
            touched.update(t for t in a.keys() | b.keys() if a.get(t) != b.get(t))
    left = callers_for(before, sorted(touched & old))
    right = callers_for(after, sorted(touched & new))
    for name in sorted(touched & (old | new)):
        yield CallerChange(name, left.get(name, {}), right.get(name, {}))


@dataclass(frozen=True)
class Impact:
    """Inputs and lazy relations shared by the selected checks in one review."""

    current: Queries
    base: Queries | None = None
    prefixes: tuple[str, ...] = ("ax-",)
    caller_limit: int | None = 2
    probe: tuple[str, ...] = ()

    @cached_property
    def usage(self) -> UsageIndex:
        return usage_index(self.current)

    @cached_property
    def prior_usage(self) -> UsageIndex:
        if self.base is None:
            raise Unavailable("Requires --review-base")
        return usage_index(self.base)

    @cached_property
    def guard_labels(self) -> tuple[str, ...]:
        # A usage comment can name definitions and syntax axioms, irrespective
        # of the configured prefixes for the separate revision comparison.
        names = {k for _, k in self.usage.promises}
        if self.base is not None:
            names.update(k for _, k in self.prior_usage.promises)
        return tuple(sorted(names))

    @cached_property
    def guards(self) -> Support:
        return support(self.current, self.guard_labels)

    @cached_property
    def prior_guards(self) -> Support:
        if self.base is None:
            raise Unavailable("Requires --review-base")
        return support(self.base, self.guard_labels)

    @cached_property
    def labels(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                {
                    k
                    for q in (self.current, self.base)
                    if q is not None
                    for k, d in q.declarations.items()
                    if d.kind == "$a" and k.startswith(self.prefixes)
                }
            )
        )

    @cached_property
    def head_support(self) -> Support:
        return support(self.current, self.labels)

    @cached_property
    def base_support(self) -> Support:
        if self.base is None:
            raise Unavailable("Requires --review-base")
        return support(self.base, self.labels)

    @cached_property
    def common(self) -> tuple[str, ...]:
        if self.base is None:
            raise Unavailable("Requires --review-base")
        old = set(theorems(self.base))
        return tuple(k for k in theorems(self.current) if k in old)

    @cached_property
    def changed(self) -> frozenset[str]:
        """Compare $p conclusion and normalized proof tokens separately from its frame."""
        a, b = self.base, self.current
        if a is None:
            raise Unavailable("Requires --review-base")
        _require(a, Fact.PROOFS)
        _require(b, Fact.PROOFS)
        return frozenset(
            k
            for k in self.common
            if a.declarations[k].formula != b.declarations[k].formula
            or a.proof_digest(k) != b.proof_digest(k)
        )


@dataclass(frozen=True, slots=True)
class Match:
    label: str
    earlier: str
    permutation: tuple[int, ...]
    only_here: tuple[str, ...]
    only_there: tuple[str, ...]


def variants(q: Queries, basis: Support) -> Iterator[Match]:
    """Compare each theorem to its first local peer, preserving $f positions and $e multiplicity."""
    _require(q, Fact.FRAMES)
    seen: dict[
        tuple[
            Formula, tuple[Formula | None, ...], tuple[Formula, ...], frozenset[Pair]
        ],
        str,
    ] = {}
    for k in theorems(q):
        frame = q.contract(k)
        skeleton = tuple(
            h.formula if h.kind == "$f" else None for h in frame.hypotheses
        )
        ordered = tuple(h.formula for h in frame.hypotheses if h.kind == "$e")
        key = (frame.conclusion, skeleton, tuple(sorted(ordered)), frame.disjoint)
        prior = seen.setdefault(key, k)
        if prior == k:
            continue
        other = tuple(h.formula for h in q.contract(prior).hypotheses if h.kind == "$e")
        a, b = basis.masks[k], basis.masks[prior]
        if ordered == other and a == b:
            continue
        positions: dict[Formula, list[int]] = {}
        for i in reversed(range(len(other))):
            positions.setdefault(other[i], []).append(i + 1)
        yield Match(
            k,
            prior,
            tuple(positions[h].pop() for h in ordered),
            basis.names(a & ~b),
            basis.names(b & ~a),
        )
