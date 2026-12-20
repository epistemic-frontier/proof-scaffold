"""Compile conditional comparisons in the two closed charts, then verify anew."""

from __future__ import annotations
from dataclasses import replace
from hashlib import sha256 as digest
from ._dual_rpn import RPN, Term
from ._orbit_study import _Case, _letter
from .cost import CostIndex
from .rigidity import COVER, Landmarks, find
from .rigidity_study import _apply, _hyp
from .sync_study import _emit
from .slice import Contract, Hypothesis
from .observer_models import phases
from .witness import Row


def _half(r: RPN, c: _Case, a: Term, b: Term) -> Term:
    p = c.ph
    plus, mul, imag, zero, cc = map(r, ("caddc", "cmul", "ci", "cc0", "cc"))
    two, power = r("c2"), r("cexp")

    def sq(t: Term) -> Term:
        return r("co", t, two, power)

    def parts(t: Term) -> tuple[Term, Term, Term]:
        return r("cfv", t, r("cre")), r("cfv", t, r("cim")), r("cfv", t, r("cabs"))

    x, y, m = parts(a)
    u, v, n = parts(b)
    ac, bc = c.assume(r("wcel", a, cc)), c.assume(r("wcel", b, cc))
    xpos, upos = r.le(zero, x), r.le(zero, u)
    hx, hu = c.assume(xpos), c.assume(upos)
    hm, hy = c.assume(r.eq(m, n)), c.assume(r.eq(y, v))
    left, right = r.add(sq(x), sq(y)), r.add(sq(u), sq(v))
    both = r(
        "3eqtr3d",
        p,
        sq(m),
        sq(n),
        left,
        right,
        r("oveq1d", p, m, n, two, power, hm),
        r("absvalsq2d", p, a, ac),
        r("absvalsq2d", p, b, bc),
    )
    common = r.add(sq(u), sq(y))
    same = r(
        "eqtr4d",
        p,
        left,
        right,
        common,
        both,
        r("oveq2d", p, sq(y), sq(v), sq(u), plus, r("oveq1d", p, y, v, two, power, hy)),
    )
    xr, ur, yr = r("recld", p, a, ac), r("recld", p, b, bc), r("imcld", p, a, ac)

    def complex_sq(t: Term, real: Term) -> Term:
        return r("sqcld", p, t, r("recnd", p, t, real))

    eqsq = r(
        "addcan2ad",
        p,
        sq(x),
        sq(u),
        sq(y),
        complex_sq(x, xr),
        complex_sq(u, ur),
        complex_sq(y, yr),
        same,
    )
    sx, su = r("wcel", x, r("cr")), r("wcel", u, r("cr"))
    condition = r(
        "syl2anc",
        p,
        r("wa", sx, xpos),
        r("wa", su, upos),
        r("wb", r.eq(sq(x), sq(u)), r.eq(x, u)),
        r("jca", p, sx, xpos, xr, hx),
        r("jca", p, su, upos, ur, hu),
        r("sq11", x, u),
    )
    real_eq = r("mpbid", p, r.eq(sq(x), sq(u)), r.eq(x, u), eqsq, condition)
    iy, iv = r.mul(imag, y), r.mul(imag, v)
    combine = r(
        "oveq12d", p, x, u, iy, iv, plus, real_eq, r("oveq2d", p, y, v, imag, mul, hy)
    )
    return r(
        "3eqtr4d",
        p,
        r.add(x, iy),
        r.add(u, iv),
        a,
        b,
        combine,
        r("replimd", p, a, ac),
        r("replimd", p, b, bc),
    )


def compile_unit(r: RPN, analysis: Landmarks) -> bytes:
    names = analysis.roles().get("equal_lifts", [])
    if len(names) != 1 or phases(2, boundary="closed").get("generators") != [
        "turn:1/2"
    ]:
        raise ValueError("missing unambiguous lift interface or closed cover")
    lemma = _Case(r, "obsphase")
    h = _half(r, lemma, _letter("A"), _letter("B"))
    data = _emit(
        lemma,
        "A common closed right half-plane, modulus and imaginary part separate complex values.",
        h,
    )
    floats = tuple(
        Hypothesis("$f", v.proof[0], v.formula)
        for v in (lemma.ph, _letter("A"), _letter("B"))
    )
    env = dict(r.entries)
    if lemma.label in env:
        raise ValueError("study label collision")
    env[lemma.label] = replace(
        env[names[0]],
        contract=Contract(floats + tuple(lemma.given), h.formula, frozenset()),
    )
    r = RPN(env)
    for flip in (False, True):
        c = _Case(r, "obsliftneg" if flip else "obsliftpos")
        given = [_hyp(c, line) for line in COVER.premises[:-1]]
        a, b = (r("cfv", _letter("O"), _letter(t)) for t in "MN")
        ac, bc = (c.assume(r("wcel", t, r("cc"))) for t in (a, b))
        x, y = (r("cneg", a), r("cneg", b)) if flip else (a, b)
        xc, yc = (
            (r("negcld", c.ph, a, ac), r("negcld", c.ph, b, bc)) if flip else (ac, bc)
        )

        def read(t: Term, op: str) -> Term:
            return r("cfv", t, r(op))

        hx, hy = (c.assume(r.le(r("cc0"), read(t, "cre"))) for t in (x, y))
        m, i = (c.assume(r.eq(read(x, op), read(y, op))) for op in ("cabs", "cim"))
        pt = r(lemma.label, c.ph, x, y, xc, yc, hx, hy, m, i)
        if flip:
            pt = r("neg11d", c.ph, a, b, ac, bc, pt)
        goal = _apply(c, analysis, "equal_lifts", *given, pt)
        data += _emit(
            c,
            "Compare two continuous lifts with the same projection using one common signed chart.",
            goal,
        )
    return data


def study(data: bytes, sha256: str | None = None) -> tuple[Row, bytes]:
    ix = CostIndex.read(data, sha256=sha256)
    a = find((k, e.contract) for k, e in ix.entries.items() if e.proof_hash)
    unit = compile_unit(RPN(ix.entries), a)
    new = CostIndex.read(data + unit)
    keys = sorted(new.entries.keys() - ix.entries.keys())
    if keys != ["obsliftneg", "obsliftpos", "obsphase"] or any(
        not new.entries[k].proof_hash for k in keys
    ):
        raise ValueError("unexpected observer study contents")
    return dict(
        schema="skfd.observer-study.v1",
        input_sha256=ix.sha256,
        joint_sha256=new.sha256,
        unit_sha256=digest(unit).hexdigest(),
        mmverify=True,
        appended={k: new.entries[k].cost.operations for k in keys},
        source=a.roles()["equal_lifts"],
    ), unit
