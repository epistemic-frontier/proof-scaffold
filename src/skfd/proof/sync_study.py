"""Compile checked composition diagrams and the obstruction from two opposite rotations."""

from __future__ import annotations

import hashlib
from textwrap import fill
from ._dual_rpn import RPN, Term, leaf
from ._disk_readings import readout_search
from ._orbit_study import _Case, _letter
from .cost import CostIndex
from .synchrony import find
from .witness import Row


def _emit(case: _Case, description: str, term: Term, dv: tuple[str, ...] = ()) -> bytes:
    """Research suffix in ordinary RPN. A fresh Metamath pass checks every block."""
    lines = ["", "$( " + description + " $)", "$" + "{"]
    for cond in dv:
        lines.append("$d " + cond + " $.")
    for hyp in case.given:
        lines.append(hyp.label + " $e " + " ".join(hyp.formula) + " $.")
    lines.extend(
        [
            case.label + " $p " + " ".join(term.formula) + " $=",
            " ".join(term.proof) + " $.",
            "$}",
        ]
    )
    return (
        "\n".join(
            fill(s, width=78, break_long_words=False, break_on_hyphens=False)
            for s in lines
        )
        + "\n"
    ).encode("ascii")


def reindex(r: RPN, label: str, bindings: dict[str, str]) -> bytes:
    """Apply the recovered simultaneous reindexing rule to a composite selector."""
    c = _Case(r, "rmsynctwice")
    p = c.ph
    a, h, back, m, n = map(_letter, "AHLMN")
    k = leaf("vk", "setvar", "k")
    t = leaf("vt", "setvar", "t")
    num = r("cn")
    mn = r("ccom", m, n)
    mfn, nfn = (c.assume(r("wf", num, num, q)) for q in (m, n))
    fn = r("fcod", p, num, num, num, m, n, mfn, nfn)
    j = r("cv", k)
    hyp = r("wa", p, r("wcel", j, num))
    pair = r("ccom", r("cfv", j, back), r("cfv", j, h))
    rel = c.hyp(*r("wi", hyp, r.eq(pair, r("cres", r("cid"), a))).body)
    sub = {
        bindings[name]: value
        for name, value in dict(p=p, t=t, i=k, a=a, h=h, l=back, n=mn).items()
    }
    args = tuple(
        sub[x.formula[1]]
        for x in r.entries[label].contract.hypotheses
        if x.kind == "$f"
    )
    out = r(label, *args, fn, rel)
    return _emit(
        c,
        "Two successive selections can share one composite index.",
        out,
        tuple("k " + x for x in ("t", "A", "H", "L", "M", "N", "ph"))
        + tuple("t " + x for x in ("A", "H", "L", "M", "N", "ph")),
    )


def transport(r: RPN) -> bytes:
    c = _Case(r, "rmsyncpush")
    p = c.ph
    a, f, g, t, q = map(_letter, "AFGTQ")
    sta = r("cres", r("cid"), a)
    gf = r("ccom", g, f)
    tq = r("ccom", t, q)
    inv = c.assume(r.eq(gf, sta))
    factor = c.assume(r.eq(tq, f))
    x, y = r("ccom", r("ccom", g, t), q), r("ccom", g, tq)
    out = r(
        "3eqtrd",
        p,
        x,
        y,
        gf,
        sta,
        r.assume(p, r.eq(x, y), r("coass", g, t, q)),
        r("coeq2d", p, tq, f, g, factor),
        inv,
    )
    return _emit(c, "Transport the left inverse along a factorization.", out)


def cancel(r: RPN) -> bytes:
    c = _Case(r, "rmsyncmatch")
    p = c.ph
    a, b, z, f, g, h = map(_letter, "ABCFGH")
    sta = r("cres", r("cid"), a)
    gf, gh = r("ccom", g, f), r("ccom", g, h)
    ft, gt, ht = r("wf", a, b, f), r("wf1", b, z, g), r("wf", a, b, h)
    lhs, mid, rhs = r.eq(gf, sta), r.eq(gf, gh), r.eq(f, h)
    inj = r(
        "syl3anc",
        p,
        gt,
        ft,
        ht,
        r("wb", mid, rhs),
        c.assume(gt),
        c.assume(ft),
        c.assume(ht),
        r("cocan1", a, b, z, g, f, h),
    )
    change = r("eqeq2d", p, gh, sta, gf, c.assume(r.eq(gh, sta)))
    return _emit(
        c,
        "Crossed composition tests equality when the return map is injective.",
        r("bitr3d", p, mid, lhs, rhs, change, inj),
    )


def phase(r: RPN) -> bytes:
    c = _Case(r, "rmsyncphase")
    p = c.ph
    x, u, v = map(_letter, "XUV")
    cx, cu, cv = (c.assume(r("wcel", t, r("cc"))) for t in (x, u, v))
    nx, nv = (c.assume(r("wne", t, r("cc0"))) for t in (x, v))
    ux, vx = r.mul(u, x), r.mul(v, x)
    left = r.eq(r("co", ux, v, r("cdiv")), x)
    divide = r("divmul2d", p, ux, x, v, r("mulcld", p, u, x, cu, cx), cx, cv, nv)
    right = r("mulcan2d", p, u, v, x, cu, cv, cx, nx)
    out = r("bitrd", p, left, r.eq(ux, vx), r.eq(u, v), divide, right)
    return _emit(c, "One nonzero observation detects a relative scalar mismatch.", out)


def signs(r: RPN) -> bytes:
    c = _Case(r, "rmsyncsign")
    z, a = r("cc0"), r("c1")
    b = r("cneg", a)
    re = r("renegcli", a, r("1re"))

    def lt(x: Term, y: Term) -> Term:
        return r("wbr", x, y, r("clt"))

    neg = r(
        "mp2an",
        lt(b, z),
        lt(z, a),
        lt(b, a),
        r("neg1lt0"),
        r("0lt1"),
        r("lttri", b, z, a, re, r("0re"), r("1re")),
    )
    ne = r("ltneii", b, a, re, neg)
    cross = r("eqnetri", r.mul(b, a), b, a, r("mulridi", b, r("neg1cn")), ne)
    out = r(
        "3pm3.2i",
        r.eq(r.mul(a, a), a),
        r.eq(r.mul(b, b), a),
        r("wne", r.mul(b, a), a),
        r("mullidi", a, r("ax-1cn")),
        r("neg1mulneg1e1"),
        cross,
    )
    return _emit(
        c, "Equal sign choices preserve the unit. The crossed signs do not.", out
    )


def compile_sync(r: RPN, label: str, bindings: dict[str, str]) -> bytes:
    return reindex(r, label, bindings) + transport(r) + cancel(r) + phase(r) + signs(r)


def study(data: bytes, *, sha256: str | None = None) -> tuple[Row, bytes]:
    ix = CostIndex.read(data, sha256=sha256)
    analysis = find((k, e.contract) for k, e in ix.entries.items() if e.proof_hash)
    rules = [k for k, v in analysis.hits.items() if "transport_rule" in v]
    if len(rules) != 1 or not any(
        "joint_selector" in f for f in analysis.hits.values()
    ):
        raise ValueError("need a unique paired transport and a joint selector")
    name = rules[0]
    info = analysis.hits[name]["transport_rule"]
    if not isinstance(info, dict):
        raise ValueError("missing binding")
    unit = compile_sync(RPN(ix.entries), name, info["bindings"])
    new = CostIndex.read(data + unit)
    labels = sorted(new.entries.keys() - ix.entries.keys())
    if len(labels) != 5 or any(new.entries[k].proof_hash is None for k in labels):
        raise ValueError("unexpected synchrony study contents")
    return dict(
        schema="skfd.sync-study.v1",
        rule=name,
        input_sha256=ix.sha256,
        joint_sha256=new.sha256,
        unit_sha256=hashlib.sha256(unit).hexdigest(),
        mmverify=True,
        costs={k: new.entries[k].cost.operations for k in labels},
        analysis=analysis.describe(),
        readouts=readout_search(),
    ), unit
