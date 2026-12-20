"""Select oriented bracket charts from checked contracts, prior to proof synthesis.

Treat point indices as slots, never as variables of the Metamath calculus.
A match is a proposal for abstracting evaluations. A proof must still discharge
each coordinate hypothesis and the verifier must check dummy variables.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import permutations
import re

from .slice import Contract, Formula
from .witness import Row, Perm

_INDICES = "123456"
_PATTERN = re.compile(
    r"\( \( (\S+) ` ([1-6]) \) \( tripp ` \( \1 ` ([1-6]) \) \) \( \1 ` ([1-6]) \) \)"
)
_Frame = tuple[tuple[str, Formula], ...]


def _bracket(f: str, t: str) -> str:
    return f"( ( {f} ` {t[1]} ) ( tripp ` ( {f} ` {t[0]} ) ) ( {f} ` {t[2]} ) )"


def _product(f: str, factors: tuple[str, ...]) -> str:
    u = _bracket(f, factors[0])
    for t in factors[1:]:
        u = f"( {u} x. {_bracket(f,t)} )"
    return u


@dataclass(frozen=True)
class Goal:
    function: str
    factors: tuple[str, ...]
    premises: _Frame


@dataclass(frozen=True)
class Role:
    goal: Goal
    guard: str
    pivot: str


def identify(c: Contract) -> Role | None:
    """Strict six-slot fragment. Retain types and multiplicity, ignore labels."""
    if c.disjoint or not 150 < len(c.conclusion) < 280 or "tripp" not in c.conclusion:
        return None
    text = " ".join(c.conclusion)
    hits = _PATTERN.findall(text)
    if len(hits) not in (8, 9):
        return None
    f = hits[0][0]
    ts = tuple(i + j + k for _, j, i, k in hits)
    factors = ts[-8:]
    if (
        any(len(set(t)) != 3 for t in factors)
        or len({frozenset(t) for t in factors}) != 8
    ):
        return None
    eq = _product(f, factors[:4]) + " = " + _product(f, factors[4:])
    pivot = ""
    if text == "|- " + eq:
        guard = "target"
    else:
        pivot = ts[0]
        guard = next(
            (
                g
                for g in ("=", "=/=")
                if text == f"|- ( {_bracket(f,pivot)} {g} 0 -> {eq} )"
            ),
            "",
        )
        if not guard or pivot not in factors[:4]:
            return None
    if sum(len(h.formula) for h in c.hypotheses) > 8192:
        return None
    frame = tuple(sorted((h.kind, h.formula) for h in c.hypotheses))
    if ("$f", ("class", f)) not in frame:
        return None
    declaration = tuple(f"|- {f} : ( 1 ... 6 ) --> ( RR ^m ( 1 ... 3 ) )".split())
    if ("$e", declaration) not in frame:
        return None
    # Every other use of the map must occur in one of six explicit evaluations.
    use = [h for kind, h in frame if kind == "$e" and h != declaration and f in h]
    for h in use:
        for i, x in enumerate(h):
            if x == f and (
                i < 1
                or i + 3 >= len(h)
                or h[i - 1] != "("
                or h[i + 1] != "`"
                or h[i + 2] not in tuple(_INDICES)
                or h[i + 3] != ")"
            ):
                return None
    return Role(Goal(f, factors, frame), guard, pivot)


def _preserved(g: Goal, p: str) -> bool:
    def apply(seq: Formula) -> Formula:
        return tuple(
            p[int(x) - 1] if i >= 3 and seq[i - 3 : i] == ("(", g.function, "`") else x
            for i, x in enumerate(seq)
        )

    deps = [h for k, h in g.premises if k == "$e" and ("`" in h and g.function in h)]
    return Counter(deps) == Counter(map(apply, deps))


@dataclass(frozen=True, order=True)
class Move:
    cycles: int
    moved: int
    permutation: str
    guard: str
    order: tuple[int, ...]

    def describe(self) -> Row:
        return dict(
            permutation=self.permutation,
            guard=self.guard,
            cyclic_rewrites=self.cycles,
            moved_indices=self.moved,
            factor_order=self.order,
        )


@dataclass(frozen=True)
class Orbit:
    automorphisms: int
    reversing: int
    swaps: int
    directed_swaps: int
    preserving_swaps: int
    choices: tuple[Move, ...]

    def describe(self) -> Row:
        return dict(
            tested=720,
            product_symmetries=self.automorphisms,
            sign_rewrites=self.reversing,
            swaps=self.swaps,
            cyclic_swaps=self.directed_swaps,
            premise_preserving_cyclic_swaps=self.preserving_swaps,
            eligible=[t.describe() for t in self.choices],
        )


def orbit(g: Goal, pivot: str, signs: dict[Perm, int] | None = None) -> Orbit:
    """Count the sign-compatible group. Synthesis only uses cyclic rotations."""
    fs = g.factors
    anchor = fs.index(pivot)
    index = {frozenset(t): i for i, t in enumerate(fs)}
    if anchor >= 4 or len(fs) != 8 or len(index) != 8:
        raise ValueError("expected a left pivot and eight distinct triples")
    total = rev = swaps = oriented = preserved = 0
    choices = []
    for perm in permutations(_INDICES):
        p = "".join(perm)
        t = tuple(s.translate(str.maketrans(_INDICES, p)) for s in fs)
        order = tuple(index.get(frozenset(u), -1) for u in t)
        if -1 in order:
            continue
        swap = order[0] >= 4
        if any(((i >= 4) != (j >= 4)) != swap for i, j in enumerate(order)):
            continue
        if signs is None:
            flips = [u not in fs[j] * 2 for j, u in zip(order, t, strict=True)]
        else:
            flips = [
                signs[tuple(fs[j].index(i) for i in u)] < 0
                for j, u in zip(order, t, strict=True)
            ]
        if sum(flips) % 2:
            continue
        total += 1
        rev += int(any(flips))
        swaps += int(swap)
        if not swap or any(flips):
            continue
        oriented += 1
        if not _preserved(g, p):
            continue
        preserved += 1
        if t[anchor] not in fs[4:]:
            continue
        cycles = sum(u != fs[j] for j, u in zip(order, t, strict=True))
        moved = sum(i != j for i, j in zip(p, _INDICES, strict=True))
        choices.append(Move(cycles, moved, p, t[anchor], order))
    return Orbit(total, rev, swaps, oriented, preserved, tuple(sorted(choices)))


@dataclass(frozen=True)
class Selection:
    target: str
    nonzero: str
    zero: str
    pivot: str
    action: Orbit
    factors: tuple[str, ...]

    @property
    def best(self) -> Move:
        return self.action.choices[0]

    def describe(self) -> Row:
        return dict(
            target=self.target,
            source=self.nonzero,
            replace=self.zero,
            pivot=self.pivot,
            search=self.action.describe(),
            selected=self.best.describe(),
            generalize="abstract six function values and their membership proofs",
            branches=["use source", "use permuted source", "one zero factor per side"],
            status="proposal_requires_replay",
        )


def select(
    hits: dict[str, Role], signs: dict[Perm, int] | None = None
) -> tuple[Selection, ...]:
    groups: dict[Goal, dict[tuple[str, str], list[str]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for label, h in hits.items():
        groups[h.goal][h.guard, h.pivot].append(label)
    results = []
    for g, by in groups.items():
        targets = by.get(("target", ""), [])
        for pivot in g.factors[:4]:
            pos = by.get(("=/=", pivot), [])
            neg = by.get(("=", pivot), [])
            if not targets or not pos or not neg:
                continue
            a = orbit(g, pivot, signs)
            if not a.choices:
                continue
            for k in sorted(targets):
                results.append(Selection(k, min(pos), min(neg), pivot, a, g.factors))
    return tuple(results)


def find(contracts: Iterable[tuple[str, Contract]]) -> tuple[Selection, ...]:
    return select({k: h for k, c in contracts if (h := identify(c))})
