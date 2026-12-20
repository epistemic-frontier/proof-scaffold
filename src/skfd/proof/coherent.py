"""Finite lifts of one Boolean witness and exact shared-DAG pricing.

A public permutation p acts by x'[i] = x[p[i]]. A total reversible map
of one Boolean variable XORs it with a bit depending only on the public
assignment. Enumerate those bits on each orbit, enforcing every product.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import product
from math import prod
from .witness import Perm


def act(p: Perm, i: int) -> int:
    return sum(((i >> k) & 1) << j for j, k in enumerate(p))


def after(g: Perm, h: Perm) -> Perm:
    return tuple(h[i] for i in g)


def at(mask: int, i: int) -> int:
    return (mask >> i) & 1


@dataclass(frozen=True)
class Lift:
    masks: Perm
    coordinates: int | None
    legal_coordinates: bool


@dataclass(frozen=True)
class Space:
    group: tuple[Perm, ...]
    fibers: Perm  # bit 0 means False is admissible, bit 1 means True is admissible
    table: tuple[Perm, ...]
    points: tuple[Perm, ...]
    orbits: tuple[Perm, ...]

    @classmethod
    def build(cls, group: tuple[Perm, ...], fibers: Perm) -> Space:
        if not group or not 1 <= len(group[0]) <= 4 or len(group) > 4:
            raise ValueError(
                "expected at most four public bits and four group elements"
            )
        unit = tuple(range(len(group[0])))
        if (
            group[0] != unit
            or len(set(group)) != len(group)
            or any(
                any(type(x) is not int for x in p) or tuple(sorted(p)) != unit
                for p in group
            )
        ):
            raise ValueError("expected distinct permutations with identity first")
        if len(fibers) != 1 << len(unit) or any(
            type(b) is not int or not 0 <= b <= 3 for b in fibers
        ):
            raise ValueError("expected one Boolean fiber per public assignment")
        if any(after(g, h) not in group for g in group for h in group):
            raise ValueError("public permutations not closed")
        table = tuple(tuple(group.index(after(g, h)) for h in group) for g in group)
        points = tuple(tuple(act(g, i) for i in range(len(fibers))) for g in group)
        orbits = tuple(
            sorted({tuple(sorted(set(a))) for a in zip(*points, strict=True)})
        )
        return cls(group, fibers, table, points, orbits)

    def check(self, masks: Perm, domain: Perm | None = None) -> bool:
        if (
            len(masks) != len(self.group)
            or masks[0] != 0
            or any(
                type(m) is not int or not 0 <= m < 1 << len(self.fibers) for m in masks
            )
        ):
            return False
        for i in domain if domain is not None else range(len(self.fibers)):
            for h, v in enumerate(masks):
                j = self.points[h][i]
                b = at(v, i)
                f = self.fibers[i]
                if self.fibers[j] != (f if not b else (f >> 1) | ((f & 1) << 1)):
                    return False
                for g, w in enumerate(masks):
                    if at(masks[self.table[g][h]], i) != (at(w, j) ^ b):
                        return False
        return True

    def _fixed(self, masks: Perm, domain: Perm) -> bool:
        return all(
            not at(v, i)
            for i in domain
            for v, p in zip(masks, self.points, strict=True)
            if p[i] == i
        )

    def _label(self, masks: Perm) -> Lift:
        ok = legal = True
        label = 0
        for orbit in self.orbits:
            base = orbit[0]
            fixed = self._fixed(masks, orbit)
            ok &= fixed
            legal &= fixed or not self.fibers[base]
            if fixed:
                for m, p in zip(masks, self.points, strict=True):
                    label |= at(m, base) << p[base]
        return Lift(masks, label if ok else None, legal)

    def enumerate(self, limit: int = 65536) -> tuple[Lift, ...]:
        choices = []
        for orbit in self.orbits:
            if not all(
                self.fibers[i].bit_count() == self.fibers[orbit[0]].bit_count()
                for i in orbit
            ):
                return ()
            rows = tuple(
                sum(b << i for b, i in zip(bits, orbit, strict=True))
                for bits in product(range(2), repeat=len(orbit))
            )
            choices.append(
                tuple(
                    (0, *x)
                    for x in product(rows, repeat=len(self.group) - 1)
                    if self.check((0, *x), orbit)
                )
            )
        if prod(map(len, choices)) > limit:
            raise ValueError("lift enumeration budget exceeded")
        return tuple(
            self._label(tuple(map(sum, zip(*picks, strict=True))))
            for picks in product(*choices)
        )


@dataclass(frozen=True)
class Price:
    body: int
    call: int
    root: bool = False

    def __post_init__(self) -> None:
        if any(type(v) is not int or v < 1 for v in (self.body, self.call)):
            raise ValueError("invalid proof price")

    def cost(self, n: int) -> int:
        if n <= 0:
            return 0
        return min(n * self.body, self.body + (n - int(self.root)) * self.call)


@dataclass(frozen=True)
class Plan:
    choice: int
    direct: int
    uses: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class Solution:
    picks: tuple[int, ...]
    cost: int
    evaluated: int
    pruned: int


def totals(plans: Iterable[Plan]) -> tuple[int, Counter[int]]:
    direct = 0
    uses: Counter[int] = Counter()
    for p in plans:
        direct += p.direct
        for k, n in p.uses:
            uses[k] += n
    return direct, uses


def price(plans: Iterable[Plan], prices: Sequence[Price], *, share: bool = True) -> int:
    d, u = totals(plans)
    return d + sum(
        prices[k].cost(n) if share else n * prices[k].body for k, n in u.items()
    )


def optimize(
    groups: Sequence[Sequence[Plan]], prices: Sequence[Price], *, budget: int = 2000000
) -> Solution:
    """Exact over the given menu. No incumbent is returned after exhaustion."""
    if not 1 <= len(groups) <= 32 or any(not g for g in groups):
        raise ValueError("empty or oversized plan family")
    for family in groups:
        if len({p.choice for p in family}) != len(family):
            raise ValueError("duplicate plan")
        for p in family:
            if (
                type(p.direct) is not int
                or p.direct < 0
                or any(
                    type(k) is not int
                    or not 0 <= k < len(prices)
                    or type(n) is not int
                    or n <= 0
                    for k, n in p.uses
                )
            ):
                raise ValueError("invalid dependency")

    def local(p: Plan) -> tuple[int, int]:
        return price((p,), prices), p.choice

    ordered = [sorted(g, key=local) for g in groups]
    first = tuple(g[0] for g in ordered)
    best = price(first, prices), tuple(p.choice for p in first)

    # Adding an occurrence costs at least min(body,call), even when
    # it crosses the threshold at which a helper becomes profitable.
    def floor(p: Plan) -> int:
        return p.direct + sum(
            n * min(prices[k].call, prices[k].body) for k, n in p.uses
        )

    lower = [min(map(floor, g)) for g in ordered]
    count = visits = 0

    def visit(selected: tuple[Plan, ...]) -> None:
        nonlocal best, visits, count
        i = len(selected)
        if i == len(ordered):
            count += 1
            best = min(
                best, (price(selected, prices), tuple(p.choice for p in selected))
            )
            return
        tail = sum(lower[i + 1 :])
        for p in ordered[i]:
            visits += 1
            if visits > budget:
                raise ValueError("DAG search budget exceeded")
            if local(p)[0] + tail > best[0]:
                break
            nxt = (*selected, p)
            if price(nxt, prices) + tail <= best[0]:
                visit(nxt)

    visit(())
    return Solution(best[1], best[0], count, prod(map(len, groups)) - count)
