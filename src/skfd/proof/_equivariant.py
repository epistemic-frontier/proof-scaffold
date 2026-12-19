"""Exact interpolation and left-kernel witnesses for two local tower charts."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as Q
from itertools import product

from ._reynolds import Vector, dot, primitive, show
from ._scope_syntax import Call, Point
from .witness import Row


@dataclass(frozen=True)
class Fit:
    coefficients: Vector | None
    dual: tuple[int, ...] | None


def solve(rows: tuple[Vector, ...], rhs: Vector) -> Fit:
    """Row reduce with provenance. An inconsistent system returns yA=0, yb>0."""
    if not rows or not 1 <= len(rows) <= 16 or len(rows) != len(rhs):
        raise ValueError("bad interpolation size")
    n = len(rows[0])
    if not 1 <= n <= 12 or any(len(r) != n for r in rows):
        raise ValueError("bad interpolation columns")
    m = len(rows)
    a = [r + (rhs[i],) + tuple(Q(i == j) for j in range(m)) for i, r in enumerate(rows)]
    pivots: list[int] = []
    for j in range(n):
        k = len(pivots)
        p = next((i for i in range(k, m) if a[i][j]), None)
        if p is None:
            continue
        a[k], a[p] = a[p], a[k]
        a[k] = tuple(v / a[k][j] for v in a[k])
        for i, r in enumerate(a):
            if i != k and r[j]:
                a[i] = tuple(x - r[j] * v for x, v in zip(r, a[k], strict=True))
        pivots.append(j)
    for r in a[len(pivots) :]:
        if r[n]:
            y = primitive(tuple(v if r[n] > 0 else -v for v in r[n + 1 :]))
            w = tuple(map(Q, y))
            if any(dot(w, c) for c in zip(*rows, strict=True)) or dot(w, rhs) <= 0:
                raise ValueError("invalid left kernel")
            return Fit(None, y)
    x = [Q(0)] * n
    for i, j in enumerate(pivots):
        x[j] = a[i][n]
    ans = tuple(x)
    if tuple(dot(r, ans) for r in rows) != rhs:
        raise ValueError("failed interpolation replay")
    return Fit(ans, None)


def _dual(fit: Fit, grid: tuple[Vector, ...], rhs: Vector) -> Row:
    if fit.dual is None:
        raise ValueError("missing obstruction")
    return dict(
        terms=[
            dict(point=show(x), weight=k, value=str(z))
            for k, x, z in zip(fit.dual, grid, rhs, strict=True)
            if k
        ],
        gap=str(dot(tuple(map(Q, fit.dual)), rhs)),
    )


def antipodes(a: Point, b: Point, common: bool) -> Row:
    """On the fixed nonzero shell the two opposite-ray outputs are forced."""
    if a != (-b[0], -b[1]) or not any(a):
        raise ValueError("expected opposite nonzero starts")
    inputs, answers = a + b, b + a
    # On this shell seek a scalar multiple of the start. This commutes
    # with every orthogonal motion fixing the centre.
    free = solve(tuple((x,) for x in inputs), answers)
    constant = solve(tuple((Q(i % 2 == 0), Q(i % 2 == 1)) for i in range(4)), answers)
    if free.coefficients is None or free.coefficients[0] != -1:
        raise ValueError("failed ray reconstruction")
    return dict(
        chart="nonzero_shell",
        scale=str(free.coefficients[0]),
        action="permute_slots_and_coordinates",
        table=show(answers),
        prefix="blocked" if common else "legal",
        common_required=common,
        constant_obstruction=_dual(
            constant, tuple((Q(i // 2), Q(i % 2)) for i in range(4)), answers
        ),
        observation="forced_endpoints",
        idempotent_on_tables=True,
    )


def _join(x: Vector, a: Q) -> Point:
    b, c, s, t = x
    return s * b + t * a, s * a + t * c


def _interpolate(a: Q, low: Q, r: Q) -> Row:
    # Free coordinates B,C,s of a multi-affine map, t=1-s. The eight
    # corner evaluations determine this polynomial on the entire chart.
    grid = tuple(
        (b, c, s, 1 - s) for b, c, s in product((low, r), (low, r), (Q(0), Q(1)))
    )
    half = Q(1, 2)
    offset = sum(_join((Q(0), Q(0), half, half), a), Q())
    slope = sum(_join((Q(1), Q(1), half, half), a), Q()) - offset
    if not slope:
        raise ValueError("singular fixed coordinate")
    rhs = tuple((sum(_join(x, a), Q()) - offset) / slope for x in grid)
    # Starting with indicators proves failure even for arbitrary functions
    # of the prefix, and then arbitrary additive corrections by the weights.
    prefix = tuple(
        tuple(Q((b, c) == (i, j)) for i, j in product((low, r), repeat=2))
        for b, c, _, _ in grid
    )
    additive = tuple(p + (s,) for p, (_, _, s, _) in zip(prefix, grid, strict=True))
    early = solve(prefix, rhs)
    separate = solve(additive, rhs)
    # Generate the paired products by taking the two possible matchings
    # between endpoint slots and weight slots. No certificate uses labels.
    permutations = ((1, 0), (0, 1))
    cols = tuple(
        tuple(x[0] * x[2 + i] + x[1] * x[2 + j] for i, j in permutations) for x in grid
    )
    result = solve(cols, rhs)
    if result.coefficients is None or sorted(result.coefficients) != [Q(0), Q(1)]:
        raise ValueError("no certified convex reconstruction")
    i, j = permutations[result.coefficients.index(Q(1))]
    for x, y in zip(grid, rhs, strict=True):
        b, c, s, t = x
        rebuilt = (y, y, half, half)
        obs = _join(x, a)
        if not (
            low <= y <= r
            and y == b * x[2 + i] + c * x[2 + j]
            and _join(rebuilt, a) == (sum(obs) / 2,) * 2
            and _join((c, b, t, s), a) == obs[::-1]
        ):
            raise ValueError("failed diagram")
    return dict(
        chart="paired_axis_join",
        nodes=show((low, r)),
        anchor=str(a),
        observation="mean_of_join_coordinates",
        sample_count=8,
        variables=["B", "C", "s", "t"],
        fixed_weights=["1/2", "1/2"],
        matching=[i, j],
        products=[["B", ("s", "t")[i]], ["C", ("s", "t")[j]]],
        full="equivariant_retraction",
        prefix="blocked",
        additive="blocked",
        prefix_obstruction=_dual(early, grid, rhs),
        mixed_obstruction=_dual(separate, grid, rhs),
        verification="multi_affine_identity_and_convex_range",
        scope="endpoint_reconstruction_before_join_weights",
    )


def axis_lift(square: int, unary: list[list[Call]], through: Point) -> Row | None:
    """Recognize two orthogonal segments on the same disk without naming them."""
    if len(unary) != 2 or any(len(u) != 1 for u in unary) or through[0] != through[1]:
        return None
    rays = []
    for idx, calls in enumerate(unary):
        x, m, y = calls[0]
        if isinstance(x, int):
            x, y = y, x
        if isinstance(x, int) or isinstance(m, int) or y != idx:
            return None
        rays.append((x, m))
    (p, u), (q, v) = rays
    a = p[0]
    if p != q or p != (a, a) or v != u[::-1] or u == v or a >= max(u):
        return None
    if u[0] == a:
        u, v = v, u
        order = [1, 0]
    else:
        order = [0, 1]
    low = u[0]
    if (
        u != (low, a)
        or not a < low
        or low < 0
        or max(dot(p, p), dot(u, u), dot(through, through)) >= square
    ):
        return None
    # The rational second node is strictly inside the *actual* disk.
    r = next(
        (low + Q(1, k) for k in range(1, 65) if (low + Q(1, k)) ** 2 + a * a < square),
        None,
    )
    if r is None:
        return None
    result = _interpolate(a, low, r)
    result["endpoint_slots"] = order
    return result
