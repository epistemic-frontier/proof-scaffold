"""Search the four Cayley readouts for sufficient coordinates of a disk point.

The probe is exact over the rationals. Every positive result includes a
left inverse for the linear system, every negative result a genuine collision.
A sample of a point does not identify an arbitrary holomorphic map.
"""

from __future__ import annotations

from fractions import Fraction as Q
from itertools import combinations, product
from .witness import Row

Point = tuple[Q, Q]
Matrix = tuple[tuple[Q, ...], ...]
_AXES = ((1, 0), (0, 1), (-1, 0), (0, -1))


def readings(w: Point) -> tuple[Q, ...]:
    x, y = w
    den = 1 - x * x - y * y
    if den <= 0:
        raise ValueError("point outside the open disk")
    return tuple(((x - a) ** 2 + (y - b) ** 2) / den for a, b in _AXES)


def _left_inverse(rows: Matrix) -> Matrix | None:
    m = len(rows)
    aug = [[*row, *(Q(i == j) for j in range(m))] for i, row in enumerate(rows)]
    for j in range(3):
        k = next((k for k in range(j, m) if aug[k][j]), None)
        if k is None:
            return None
        aug[j], aug[k] = aug[k], aug[j]
        pivot = aug[j][j]
        aug[j] = [x / pivot for x in aug[j]]
        for i in range(m):
            if i != j:
                scale = aug[i][j]
                aug[i] = [x - scale * y for x, y in zip(aug[i], aug[j], strict=True)]
    inv = tuple(tuple(r[3:]) for r in aug[:3])
    if any(
        sum(a * b for a, b in zip(r, c, strict=True)) != int(i == j)
        for i, r in enumerate(inv)
        for j, c in enumerate(zip(*rows, strict=True))
    ):
        raise ValueError("bad readout certificate")
    return inv


def _system(ids: tuple[int, ...], known: bool) -> Matrix:
    # Unknowns are (1+r²)/(1-r²), 2x/(1-r²) and 2y/(1-r²).
    rows = [(Q(1), Q(-_AXES[i][0]), Q(-_AXES[i][1])) for i in ids]
    if known:
        rows.append((Q(1), Q(0), Q(0)))
    return tuple(rows)


def _values(w: Point, ids: tuple[int, ...], known: bool) -> tuple[Q, ...]:
    qs = readings(w)
    r = w[0] ** 2 + w[1] ** 2
    return tuple(qs[i] for i in ids) + (((1 + r) / (1 - r),) if known else ())


def _collision(ids: tuple[int, ...], known: bool) -> list[list[str]]:
    # Rank loss in the ambient linear space alone would not certify a
    # collision on the sheet s²-u²-v²=1, s>0. Exhibit two nonzero points.
    grid = sorted({Q(a, b) for b in range(1, 5) for a in range(1 - b, b)})
    seen: dict[tuple[Q, ...], Point] = {}
    for x, y in product(grid, repeat=2):
        if not 0 < x * x + y * y < 1:
            continue
        key = _values((x, y), ids, known)
        if key in seen:
            return [[str(t) for t in w] for w in (seen[key], (x, y))]
        seen[key] = (x, y)
    raise ValueError("undecided readout pattern")


def readout_search() -> list[Row]:
    """Exhaust all subsets, with and without the extremal modulus."""
    result: list[Row] = []
    for known in (False, True):
        for n in range(5):
            for ids in combinations(range(4), n):
                inverse = _left_inverse(_system(ids, known))
                rec: Row = dict(known_modulus=known, indices=ids)
                if inverse is None:
                    rec["collision"] = _collision(ids, known)
                else:
                    rec["left_inverse"] = [[str(q) for q in r] for r in inverse]
                result.append(rec)
    return result
