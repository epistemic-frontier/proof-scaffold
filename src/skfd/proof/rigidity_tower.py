"""Exact finite point/jet tests in a stated model. No new Metamath inferences.

Rows of finite tables denote distinct witnesses. For real-centered disks the
analytic class is specified separately. No finite sampling experiment on a
table licenses an assertion about the full space of holomorphic maps.
"""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction as Q
from itertools import combinations
from math import prod
from .witness import Row

Point = tuple[Q, Q]


def separate(rows: Sequence[Sequence[object]]) -> Row:
    """Minimum static separating family by hitting every unequal pair."""
    if not rows:
        return dict(status="empty")
    d = len(rows[0])
    if any(len(row) != d for row in rows):
        raise ValueError("ragged observation matrix")
    if d > 16 or len(rows) > 256:
        return dict(status="unknown", reason="finite table budget")
    gaps = set()
    for i, j in combinations(range(len(rows)), 2):
        diff = sum(1 << k for k in range(d) if rows[i][k] != rows[j][k])
        if not diff:
            return dict(status="collision", pair=(i, j))
        gaps.add(diff)
    # A mask fails exactly when it is contained in the agreement mask of a pair.
    full = (1 << d) - 1
    fail = [False] * (1 << d)
    for gap in gaps:
        fail[full ^ gap] = True
    for k in range(d):
        for m in range(1 << d):
            if m & (1 << k) and fail[m]:
                fail[m ^ (1 << k)] = True
    best = min((m for m in range(1 << d) if not fail[m]), key=int.bit_count)
    return dict(
        status="finite",
        minimum=best.bit_count(),
        columns=tuple(k for k in range(d) if best & (1 << k)),
    )


def _exact(*values: Q) -> None:
    if any(type(q) not in (int, Q) for q in values):
        raise ValueError("exact rational parameters required")


def _image(radius: Q, center: Q, z: Q) -> Q:
    return radius * z / (radius**2 - center**2 + center * z)


def maximum_modulus(radius: Q, point: Q, center: Q = Q(0)) -> Q:
    _exact(radius, point, center)
    if not (
        abs(center) < radius
        and 0 < point < center + radius
        and (radius + abs(center) < 1 or (radius == 1 and center == 0))
    ):
        raise ValueError(
            "need the unit disk or a relatively compact disk containing zero and the positive marked point"
        )
    return _image(Q(radius), Q(center), Q(point))


def _chart(radius: Q, center: Q, x: Q, m: Q) -> tuple[Q, Q, Q, Q]:
    """Normalize larger disks interpolating from the source to the unit disk.

    Search from the low-modulus side for q < c < 1, where q bounds
    the image of the closed source. A real Möbius map takes its boundary
    to a circle symmetric about the real axis. Test the two real ends.
    """
    lo, hi = Q(0), Q(1)
    t = hi
    for _ in range(1024):
        d = (1 - t) * center
        b = (1 - t) * radius + t
        c = _image(b, d, x) / m
        q = max(abs(_image(b, d, z)) for z in (center - radius, center + radius))
        if q < c < 1:
            return b, d, c, q
        if c >= 1:
            lo = t
        else:
            hi = t
        t = (lo + hi) / 2
    raise ValueError("intermediate disk search budget")


def collision(
    radius: Q,
    point: Q,
    m: Q,
    *,
    center: Q = Q(0),
    forward: Sequence[Point] = (),
    back: Sequence[Point] = (),
    jets: int = 0,
) -> Row:
    """Return c and a factored polynomial with certified strict norm margins.

    In a larger disk chart the returns are cw and cw + eps P(w). The forwards are their unique
    inverse branches over the source. P vanishes through order jets at
    every listed return input and every rescaled forward input.
    """
    _exact(m)
    if not point < m < maximum_modulus(radius, point, center):
        raise ValueError("need a strictly interior modulus")
    if type(jets) is not int or not 0 <= jets <= 64 or len(forward) + len(back) > 128:
        raise ValueError("probe or jet budget")
    outer, d, c, q = _chart(radius, center, point, m)
    beta = outer**2 - d**2
    zeros: set[Point] = {(Q(0), Q(0)), (Q(m), Q(0))}
    for u, v in forward:
        _exact(u, v)
        if (u - center) ** 2 + v * v >= radius**2:
            raise ValueError("probe outside source")
        h = beta + d * u
        scale = outer / ((h * h + (d * v) ** 2) * c)
        zeros.add((scale * (u * h + d * v * v), scale * v * beta))
    for u, v in back:
        _exact(u, v)
        if u * u + v * v >= 1:
            raise ValueError("probe outside unit disk")
        zeros.add((u, v))
    mult = jets + 1
    n = mult * len(zeros)
    b = prod((1 + abs(u) + abs(v)) ** mult for u, v in zeros)
    delta = min(1 - c, c - q, c / n) / 2
    eps = delta / b
    # This return input equals F0(z) for a point z in the source. Its
    # difference is nonzero by the factored form, no approximation needed.
    y = next(m / j for j in range(2, len(zeros) + 3) if (m / j, Q(0)) not in zeros)
    return dict(
        chart_radius=str(outer),
        chart_center=str(d),
        source_image_bound=str(q),
        c=str(c),
        modulus=str(m),
        multiplicity=mult,
        degree=n,
        roots=[[str(u), str(v)] for u, v in sorted(zeros)],
        bound=str(b),
        epsilon=str(eps),
        range_margin=str(1 - c - eps * b),
        inverse_margin=str(c - q - eps * b),
        derivative_margin=str(c - eps * n * b),
        different_at_return=str(y),
        different_at_forward=str(beta * c * y / (outer - d * c * y)),
    )


def layer(
    radius: Q,
    point: Q,
    low: Q,
    high: Q,
    *,
    jets: int = 0,
    phase_pinned: bool = False,
    center: Q = Q(0),
) -> Row:
    """Separate the whole normalized pair in a closed modulus interval."""
    _exact(low, high)
    if type(phase_pinned) is not bool or type(jets) is not int or not 0 <= jets <= 64:
        raise ValueError("invalid normalization or jet order")
    upper = maximum_modulus(radius, point, center)
    a, b = max(Q(point), low), min(upper, high)
    if a > b:
        return dict(status="empty")
    if a == b and a in (point, upper):
        return dict(
            status="finite",
            minimum=0 if phase_pinned else 1,
            equality="both"
            if point == upper
            else "return"
            if a == point
            else "forward",
            modulus=str(a),
            rule="unique" if phase_pinned else "compare_marked_phase",
            cayley_minimum=0 if phase_pinned else 2,
        )
    return dict(
        status="no_finite_separator",
        rule="retain_pair",
        example=collision(radius, point, (a + b) / 2, jets=jets, center=center),
    )


def tower(
    radius: Q, point: Q, slacks: Sequence[Q], *, jets: int = 0, center: Q = Q(0)
) -> Row:
    """Find the first finite layer in a nested list. No extrapolation."""
    _exact(*slacks)
    if not slacks or min(slacks) < 0 or any(a < b for a, b in zip(slacks, slacks[1:])):
        raise ValueError("need nonincreasing nonnegative tolerances")
    maximum = maximum_modulus(radius, point, center)
    rows = [
        dict(
            slack=str(t),
            **layer(radius, point, maximum - t, maximum, jets=jets, center=center),
        )
        for t in slacks
    ]
    return dict(
        model="normalized_real_center_disk",
        center=str(center),
        radius=str(radius),
        point=str(point),
        probes="exact finite jets of either map",
        jets=jets,
        minimum_modulus=str(point),
        maximum_modulus=str(maximum),
        levels=rows,
        first_finite=next(
            (i for i, r in enumerate(rows) if r["status"] == "finite"), None
        ),
        fibers=[
            layer(radius, point, t, t, jets=jets, center=center)
            for t in sorted({Q(point), (point + maximum) / 2, maximum})
        ],
        analytic_model_only=True,
    )


def phase_bound(maximum: Q, slack: Q, window: Q, resolution: Q) -> Row:
    """Sufficient two-map diameter bound for one equal, exact marked phase.

    Assume an onto normalized reference H with H(x)=maximum. Compare
    F on H^{-1}(closed disk of radius window), G on that closed disk.
    This estimate is advisory only, even when it certifies a small diameter.
    """
    _exact(maximum, slack, window, resolution)
    if not (0 < maximum < 1 and 0 < window < 1 and slack >= 0 and resolution >= 0):
        raise ValueError("invalid stability parameters")
    t = (window + maximum) / (1 + window * maximum)
    s = max(Q(0), 1 - slack / maximum)
    d = window * (1 - s) * (1 + t) / (1 - s * t)
    forward = min(2 * window, 2 * d)
    back = min(2 * window, 2 * d / (1 - window**2))
    # Without a phase, opposite rotations have forward distance 2*window.
    if resolution >= 2 * window:
        status = "zero_probes"
    elif back <= resolution:
        status = "one_phase"
    else:
        status = "unknown"
    return dict(
        slack=str(slack),
        window=str(window),
        resolution=str(resolution),
        forward=str(forward),
        back=str(back),
        status=status,
    )
