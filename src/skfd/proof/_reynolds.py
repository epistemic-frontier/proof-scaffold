"""Exact dual separation of finite rational hulls with signed permutation symmetry.

An action row gives the signed, one-based input index of each output coordinate.
These representations are orthogonal, so the contragredient uses the same row.
"""

from __future__ import annotations

from fractions import Fraction as Q
from itertools import permutations, product
from math import gcd, lcm
from typing import TypeAlias

from .witness import Row

Vector: TypeAlias = tuple[Q, ...]
Move: TypeAlias = tuple[int, ...]
Group: TypeAlias = tuple[Move, ...]
Cloud: TypeAlias = tuple[Vector, ...]


def act(g: Move, v: Vector) -> Vector:
    return tuple(v[i - 1] if i > 0 else -v[-i - 1] for i in g)


def _compose(g: Move, h: Move) -> Move:
    return tuple(h[i - 1] if i > 0 else -h[-i - 1] for i in g)


def plane() -> Group:
    return tuple(
        (a * i, b * j)
        for i, j in permutations((1, 2))
        for a, b in product((1, -1), repeat=2)
    )


def _validate(group: Group, n: int) -> None:
    identity = tuple(range(1, n + 1))
    if (
        not 1 <= n <= 4
        or not 1 <= len(group) <= 16
        or identity not in group
        or len(set(group)) != len(group)
    ):
        raise ValueError("expected a small group containing the identity")
    if any(tuple(sorted(map(abs, g))) != identity for g in group):
        raise ValueError("not a signed permutation")
    if any(_compose(g, h) not in group for g in group for h in group):
        raise ValueError("action is not closed")


def mean(group: Group, v: Vector) -> Vector:
    return tuple(
        sum(col, Q(0)) / len(group)
        for col in zip(*(act(g, v) for g in group), strict=True)
    )


def dot(x: Vector, y: Vector) -> Q:
    return sum((a * b for a, b in zip(x, y, strict=True)), Q(0))


def primitive(v: Vector) -> tuple[int, ...]:
    d = lcm(*(q.denominator for q in v))
    vals = tuple(int(d * q) for q in v)
    factor = gcd(*vals) or 1
    return tuple(x // factor for x in vals)


def basis(group: Group, n: int) -> Cloud:
    """Reynolds images of the coordinate vectors. Nonzero orbits have disjoint support."""
    _validate(group, n)
    vectors: list[Vector] = []
    for j in range(n):
        projected = mean(group, tuple(Q(i == j) for i in range(n)))
        if not any(projected) or any(dot(projected, b) for b in vectors):
            continue
        vectors.append(tuple(map(Q, primitive(projected))))
    return tuple(vectors)


def _strict(rows: Cloud, n: int) -> Vector | None:
    """Solve all dot(row, x) > 0 by exact elimination with a unit margin."""
    constraints = tuple((r, Q(1)) for r in rows)
    stack = []
    for _ in range(n):
        stack.append(constraints)
        pos = [(a, b) for a, b in constraints if a[-1] > 0]
        neg = [(a, b) for a, b in constraints if a[-1] < 0]
        remaining = {(a[:-1], b) for a, b in constraints if a[-1] == 0}
        for (a, b), (c, d) in product(pos, neg):
            # Lower bound from a must not exceed the upper bound from c.
            remaining.add(
                (
                    tuple(
                        u / a[-1] - v / c[-1]
                        for u, v in zip(a[:-1], c[:-1], strict=True)
                    ),
                    b / a[-1] - d / c[-1],
                )
            )
        constraints = tuple(sorted(remaining))
    if any(b > 0 for _, b in constraints):
        return None
    x: Vector = ()
    for level in reversed(stack):
        lo = [(b - dot(a[:-1], x)) / a[-1] for a, b in level if a[-1] > 0]
        hi = [(b - dot(a[:-1], x)) / a[-1] for a, b in level if a[-1] < 0]
        v = max([Q(0), *lo])
        if hi:
            v = min(v, min(hi))
        x += (v,)
    return x


def show(v: Vector) -> list[str]:
    return list(map(str, v))


def separate(group: Group, pieces: tuple[Cloud, ...], target: Vector) -> Row:
    """Search only in the invariant dual. Test both the premises and the answer."""
    n = len(target)
    fixed = basis(group, n)
    points = {x for part in pieces for x in part}
    if (
        not pieces
        or any(not part for part in pieces)
        or len(points) > 8
        or any(len(x) != n for x in points)
    ):
        raise ValueError("expected nonempty small rational hulls")
    for g in group:
        if act(g, target) != target:
            raise ValueError("nonfixed target")
        if any(act(g, x) not in points for x in points):
            raise ValueError("noninvariant vertices")
    projected = tuple(sorted({mean(group, x) for x in points}))
    gaps = tuple(tuple(dot(v, target) - dot(v, x) for v in fixed) for x in projected)
    coeff = _strict(gaps, len(fixed))
    sep = None
    if coeff is not None:
        result = tuple(
            sum((t * v[j] for t, v in zip(coeff, fixed, strict=True)), Q(0))
            for j in range(n)
        )
        normal = primitive(result)
        w = tuple(map(Q, normal))
        upper = [max(dot(w, x) for x in vs) for vs in pieces]
        value = dot(w, target)
        if value <= max(upper) or any(act(g, w) != w for g in group):
            raise ValueError("failed invariant separator replay")
        sep = dict(
            normal=list(normal),
            upper=list(map(str, upper)),
            target=str(value),
            gap=str(value - max(upper)),
        )
    return dict(
        group=[list(g) for g in group],
        order=len(group),
        dimension=n,
        fixed_dimension=len(fixed),
        basis=[list(primitive(v)) for v in fixed],
        vertex_count=len(points),
        projected_vertices=[show(x) for x in projected],
        target=show(target),
        separator=sep,
    )


def sharp_margin(orbit: Row) -> Row | None:
    """Certify optimality from an internally checked separate() report.

    The foot of the supporting plane must be feasible. Here we certify this
    only when the foot is the average of an input vertex. Nonrecognition
    says nothing about optimality or feasibility of the original witnesses.
    """
    hull = orbit.get("diagonal", orbit)
    if not isinstance(hull, dict):
        return None
    cut = hull["separator"]
    if not isinstance(cut, dict):
        return None
    w = tuple(map(Q, cut["normal"]))
    target = tuple(map(Q, hull["target"]))
    gap = Q(cut["gap"])
    squared = dot(w, w)
    foot = tuple(t - gap * x / squared for t, x in zip(target, w, strict=True))
    if show(foot) not in hull["projected_vertices"]:
        return None
    # Tightness at the foot and the full projected inequality give matching
    # primal and dual bounds for distance to the certified hull.
    support = dot(w, foot)
    if (
        gap <= 0
        or max(dot(w, tuple(map(Q, x))) for x in hull["projected_vertices"]) != support
    ):
        raise ValueError("inconsistent support plane")
    return dict(
        closest=show(foot),
        normal_squared=str(squared),
        distance_squared=str(gap**2 / squared),
    )
