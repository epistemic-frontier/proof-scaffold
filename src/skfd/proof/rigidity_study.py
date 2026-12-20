"""Compile two conditional uniqueness tests by joining checked rule frames."""

from __future__ import annotations
import hashlib
from itertools import product
from fractions import Fraction as Q
from .rigidity_tower import tower, separate, collision, phase_bound, maximum_modulus
from ._disk_readings import readout_search
from ._dual_rpn import RPN, Term, leaf
from ._orbit_study import _Case, _letter
from .rigidity import COVER, EXTREME, INVERSE, Landmarks, find
from .cost import CostIndex
from .sync_study import _emit
from .witness import Row


def _apply(
    c: _Case,
    analysis: Landmarks,
    role: str,
    *premises: Term,
    replace: dict[str, Term] | None = None,
) -> Term:
    labels = analysis.roles().get(role, [])
    if len(labels) != 1:
        raise ValueError(f"expected one checked {role} rule")
    label = labels[0]
    env = analysis.hits[label][1]
    args = {}
    for name, var in env.items():
        args[var] = (
            replace[name]
            if replace and name in replace
            else c.ph
            if name == "ph"
            else _letter(name)
            if name.isupper()
            else leaf("v" + name, "setvar", name)
        )
    given = iter(premises)
    ordered = tuple(
        args[h.formula[1]] if h.kind == "$f" else next(given)
        for h in c.r.entries[label].contract.hypotheses
    )
    return c.r(label, *ordered)


def _hyp(c: _Case, line: str, **rename: str) -> Term:
    return c.hyp(*(rename.get(t, t) for t in line.split()[1:]))


def returns(r: RPN, a: Landmarks) -> bytes:
    c = _Case(r, "rmrigreturns")
    onto = _apply(c, a, "maximal_onto", *(_hyp(c, h) for h in EXTREME.premises))

    def recover(name: str) -> Term:
        return _apply(
            c,
            a,
            "inverse_recovery",
            onto,
            *(_hyp(c, h, G=name) for h in INVERSE.premises[1:]),
            replace={"G": _letter(name)},
        )

    goal = r(
        "eqtr3d",
        c.ph,
        r("ccnv", _letter("F")),
        _letter("G"),
        _letter("H"),
        recover("G"),
        recover("H"),
    )
    return _emit(
        c,
        "For the same maximizer with strict improvement at omissions, any two left inverses agree.",
        goal,
        EXTREME.dv,
    )


def lifts(r: RPN, a: Landmarks) -> bytes:
    c = _Case(r, "rmriglifts")
    given = [_hyp(c, h) for h in COVER.premises[:8]]
    f, g, m, n, o, p = map(_letter, "FGMNOP")

    def equal(u: Term, v: Term, y: Term) -> Term:
        return r("eqtr4d", c.ph, u, y, v, c.assume(r.eq(u, y)), c.assume(r.eq(v, y)))

    projection = equal(r("ccom", f, m), r("ccom", f, n), g)
    point = equal(r("cfv", o, m), r("cfv", o, n), p)
    goal = _apply(c, a, "equal_lifts", *given, projection, point)
    return _emit(
        c,
        "Two continuous lifts of one map agreeing at the marked point coincide under the stated covering hypotheses.",
        goal,
    )


def compile_unit(r: RPN, a: Landmarks) -> bytes:
    return lifts(r, a) + returns(r, a)


def study(
    data: bytes, *, sha256: str | None = None, root: str = "rmfinal"
) -> tuple[Row, bytes]:
    ix = CostIndex.read(data, sha256=sha256)
    analysis = find((k, e.contract) for k, e in ix.entries.items() if e.proof_hash)
    corridor, _ = analysis.corridor(ix.entries, root)
    if not corridor["joins"]:
        raise ValueError("no checked rigidity path to endpoint")
    unit = compile_unit(RPN(ix.entries), analysis)
    new = CostIndex.read(data + unit)
    labels = sorted(new.entries.keys() - ix.entries.keys())
    if labels != ["rmriglifts", "rmrigreturns"] or any(
        new.entries[k].proof_hash is None for k in labels
    ):
        raise ValueError("unexpected rigidity study contents")
    return dict(
        schema="skfd.rigidity-study.v1",
        input_sha256=ix.sha256,
        joint_sha256=new.sha256,
        unit_sha256=hashlib.sha256(unit).hexdigest(),
        mmverify=True,
        costs={k: new.entries[k].cost.operations for k in labels},
        analysis=analysis.describe(),
        corridor=corridor,
    ), unit


def experiment(
    radius: Q,
    point: Q,
    slacks: tuple[Q, ...],
    jets: int,
    window: Q = Q(1, 2),
    resolution: Q = Q(1, 100),
    center: Q = Q(0),
) -> Row:
    result = tower(radius, point, slacks, jets=jets, center=center)
    maximum = maximum_modulus(radius, point, center)
    bounds = [phase_bound(maximum, t, window, resolution) for t in slacks]
    result["stability"] = bounds
    result["first_certified_resolution"] = next(
        (i for i, b in enumerate(bounds) if b["status"] != "unknown"), None
    )
    branches = {}
    for n in range(1, 6):
        choices = list(product((-1, 1), repeat=n))
        branches[str(n)] = dict(
            complete=separate(choices), miss_one=separate([r[:-1] for r in choices])
        )
    result["signs_per_component"] = branches
    result["marked_point_tests"] = [d for d in readout_search() if d["known_modulus"]]
    if radius < 1:
        result["two_sided_collision"] = collision(
            radius,
            point,
            (point + maximum) / 2,
            center=center,
            forward=((point, Q(0)), (Q(0), (radius - abs(center)) / 2)),
            back=((Q(1, 3), Q(1, 4)),),
            jets=jets,
        )
    return result
