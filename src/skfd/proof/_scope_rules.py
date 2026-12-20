"""Recover earlier affine exclusion lemmas by shape. No assumed rule names."""

from __future__ import annotations

from fractions import Fraction
from itertools import permutations

from ._scope_geometry import Box
from ._scope_syntax import Problem
from .slice import Contract
from .witness import Row


def candidate(c: Contract) -> bool:
    f = c.conclusion
    return (
        len(f) > 14
        and f[:2] == ("|-", "(")
        and f[3:6] == ("->", "-.", "E.")
        and f[7:10] == ("e.", "RR", "E.")
        and f[11:13] == ("e.", "RR")
    )


def _literal(x: Fraction) -> str:
    return str(x) if x >= 0 else f"-u {-x}"


def exclusion(c: Contract, problem: Problem, site: int, boxes: list[Box]) -> Row | None:
    """Match both rows and every premise. The client must still discharge
    each proof obligation and check DV and proof order at the actual site.
    """
    if not candidate(c):
        return None
    f = c.conclusion
    ph, s, t = f[2], f[6], f[10]
    kinds = {h.formula[1]: h.formula[0] for h in c.hypotheses if h.kind == "$f"}
    if kinds.get(ph) != "wff" or s == t or {kinds.get(s), kinds.get(t)} != {"setvar"}:
        return None
    p, m, q = problem.calls[site]
    assert isinstance(p, int) and isinstance(q, int) and not isinstance(m, int)
    slots = [
        (v, i) for v in (p, q) for i in range(2) if boxes[v][i][0] != boxes[v][i][1]
    ]
    names = sorted(k for k in kinds if kinds[k] == "class")
    if not slots or len(slots) != len(names):
        return None
    premises = []
    for h in c.hypotheses:
        if h.kind != "$e":
            continue
        a = h.formula
        if (
            len(a) != 8
            or a[:4] != ("|-", "(", ph, "->")
            or a[-1] != ")"
            or a[4] not in names
        ):
            return None
        if a[5:7] != ("e.", "RR") and not (
            a[5] == "<"
            and a[6] in tuple("123456789")
            and int(a[6]) ** 2 >= problem.square
        ):
            return None
        premises.append(h.label)

    def entry(v: int, i: int, params: dict[tuple[int, int], str]) -> str:
        return params.get((v, i), _literal(boxes[v][i][0]))

    for perm in permutations(names):
        params = dict(zip(slots, perm, strict=True))
        rows = [
            f"( ( {s} x. {entry(p,i,params)} ) + ( {t} x. {entry(q,i,params)} ) ) = {_literal(x)}"
            for i, x in enumerate(m)
        ]
        expected = rf"|- ( {ph} -> -. E. {s} e. RR E. {t} e. RR ( ( 0 <_ {s} /\ 0 <_ {t} /\ ( {s} + {t} ) = 1 ) /\ ( {rows[0]} /\ {rows[1]} ) ) )"
        if f == tuple(expected.split()):
            return dict(
                bindings={v: list(k) for k, v in params.items()},
                premises=premises,
                dv=sorted(c.disjoint),
                requires_application=True,
            )
    return None
