"""Additional study of the return map in a Tarski geometry."""

from __future__ import annotations
from fractions import Fraction as Q
import hashlib

from skfd.proof._dual_rpn import RPN, Term
from skfd.proof._extraction import Layout
from skfd.proof._orbit_study import _Case, _letter
from skfd.proof.cost import CostIndex, Entry, _measure
from skfd.proof.slice import Contract
from .scopes import from_index
from .tower_lift import join_test
from skfd.proof.witness import Row
from skfd.proof._lift_study import lower


def turn(r: RPN, layout: Layout) -> bytes:
    case = _Case(r, "eliftturn")
    p, g, d, i, x, y, z, w = map(_letter, "PGDIXYZW")
    ph = case.ph
    base, dist, itv = (
        case.hyp(k, "=", "(", s, "`", "G", ")")
        for k, s in (("P", "Base"), ("D", "dist"), ("I", "Itv"))
    )

    def interval(a: Term, b: Term) -> Term:
        return r("wcel", y, r("co", a, b, i))

    def length(a: Term, b: Term) -> Term:
        return r("co", a, b, d)

    model = case.assume(r("wcel", g, r("cstrkg")))
    xp, yp, zp, wp = (case.assume(r("wcel", u, p)) for u in (x, y, z, w))
    neq = case.assume(r("wne", x, y))
    common = (p, g, i, d, base, dist, itv, model)
    tr = case.assume(interval(x, z))
    eq = case.assume(r.eq(length(y, z), length(x, y)))
    bot = case.assume(interval(z, w))
    eqw = case.assume(r.eq(length(y, w), length(x, y)))
    rev = r("tgbtwncom", ph, x, y, z, *common, xp, yp, zp, tr)
    same = r.eq(length(y, x), length(x, y))
    rf = r.eq(length(y, x), length(y, x))
    flip = r(
        "mpd",
        ph,
        rf,
        same,
        r("eqidd", ph, length(y, x)),
        r("tgcgrcomimp", ph, y, x, y, x, *common, yp, xp, yp, xp),
    )
    yz = r(
        "tgcgrneq",
        ph,
        x,
        y,
        y,
        z,
        *common,
        xp,
        yp,
        yp,
        zp,
        r("eqcomd", ph, length(y, z), length(x, y), eq),
        neq,
    )
    unique = r(
        "tgsegconeq",
        ph,
        y,
        x,
        y,
        z,
        p,
        w,
        x,
        g,
        i,
        d,
        base,
        dist,
        itv,
        model,
        yp,
        xp,
        yp,
        zp,
        wp,
        xp,
        r("necomd", ph, y, z, yz),
        bot,
        rev,
        eqw,
        flip,
    )
    goal = r("3jca", ph, interval(z, x), same, r.eq(w, x), rev, flip, unique)
    return (
        b"\n$( Equal-length extension along a ray and back returns its input. $)"
        + case.render(layout, "PGDIXYZW", goal)
    )


def invariant(fit: Row) -> Row:
    """Average the two-point dual, remove denominators and check both marginals."""
    obj = fit["prefix_obstruction"]
    if not isinstance(obj, dict):
        raise ValueError("missing prefix obstruction")
    nodes = fit["nodes"]
    if not isinstance(nodes, list) or len(nodes) != 2:
        raise ValueError("expected two levels")
    lo, hi = map(Q, nodes)
    if not lo < hi:
        raise ValueError("unordered grid")
    values: dict[tuple[Q, ...], int] = {}
    for term in obj["terms"]:
        b, c, s, t = map(Q, term["point"])
        for pos in ((b, c, s, t), (c, b, t, s)):
            values[pos] = values.get(pos, 0) + term["weight"]
    if values != {
        (hi, lo, Q(1), Q()): 1,
        (hi, lo, Q(), Q(1)): -1,
        (lo, hi, Q(), Q(1)): 1,
        (lo, hi, Q(1), Q()): -1,
    }:
        raise ValueError("wrong orbit weights")
    gap = Q()
    for (b, c, s, t), k in values.items():
        if (
            k != values[c, b, t, s]
            or k != -values[c, b, s, t]
            or k != -values[b, c, t, s]
        ):
            raise ValueError("non-invariant dual or nonzero marginal")
        gap += k * (s * b + t * c)
    if gap != 2 * (hi - lo) or gap <= 0:
        raise ValueError("wrong mixed gap")
    return dict(
        weights=[
            dict(point=list(map(str, x)), weight=k) for x, k in sorted(values.items())
        ],
        orbit_sum=str(gap),
        mean_gap=str(gap / 2),
    )


def paired(r: RPN, layout: Layout, *, close_grid: bool = False) -> bytes:
    """An invariant four-term functional annihilates all additive corrections."""
    case = _Case(r, "eliftpair")
    ph = case.ph
    z, w, u, v, b, c = map(_letter, "ZWUVBC")
    rz, rw, ru, rv, rb, rc = (
        case.assume(r("wcel", a, r("cc"))) for a in (z, w, u, v, b, c)
    )
    zu, zv, wu, wv = r.add(z, u), r.add(z, v), r.add(w, u), r.add(w, v)
    a1, a2, a3, a4 = (
        case.assume(r.eq(x, y)) for x, y in ((zu, b), (zv, c), (wu, c), (wv, b))
    )

    def d(k: str, *args: Term) -> Term:
        return r(k, ph, *args)

    vw, uw = r.add(v, w), r.add(u, w)
    vwb = d("eqtrd", vw, wv, b, d("addcomd", v, w, rv, rw), a4)
    uwc = d("eqtrd", uw, wu, c, d("addcomd", u, w, ru, rw), a3)
    bb, cc = r.add(b, b), r.add(c, c)
    double = d(
        "3eqtr3d",
        r.add(zu, vw),
        r.add(zv, uw),
        bb,
        cc,
        d("add4d", z, u, v, w, rz, ru, rv, rw),
        d("oveq12d", zu, b, vw, b, r("caddc"), a1, vwb),
        d("oveq12d", zv, c, uw, c, r("caddc"), a2, uwc),
    )
    two = r("c2")
    twice = d(
        "3eqtr4d",
        bb,
        cc,
        r.mul(two, b),
        r.mul(two, c),
        double,
        d("2timesd", b, rb),
        d("2timesd", c, rc),
    )
    nz = r.assume(ph, r("wne", two, r("cc0")), r("2ne0"))
    out = d("mulcanad", b, c, two, rb, rc, d("2cnd"), nz, twice)
    block = (
        b"\n$( Equal diagonal entries and equal off-diagonal entries in an additive table coincide. $)"
        + case.render(layout, "ZWUVBC", out)
    )

    if not close_grid:
        return block
    # Provide only the just-emitted schema to the next RPN builder. The
    # independent pass checks the whole stream, including this invocation.
    names = {"ph", *"ZWUVBC"}
    floats = tuple(h for _, h in layout.globals if h.formula[1] in names)
    frame = Contract(floats + tuple(case.given), out.formula, frozenset())
    entry = Entry(
        frame, _measure(r.entries, frame, out.proof), hashlib.sha256(block).hexdigest()
    )
    return block + grid(RPN({**r.entries, case.label: entry}), layout)


def grid(r: RPN, layout: Layout) -> bytes:
    """Discharge all hypotheses for the inferred 2 and 2+1/5 test."""
    z, w, u, v = map(_letter, "ZWUV")
    zero, one, lo, five = (r(k) for k in ("cc0", "c1", "c2", "c5"))
    nz = r("nnne0i", five, r("5nn"))
    step = r("co", one, five, r("cdiv"))
    hi = r.add(lo, step)
    rstep = r("divcli", one, five, r("ax-1cn"), r("5cn"), nz)
    nonzero = r("divne0i", one, five, r("ax-1cn"), r("5cn"), r("ax-1ne0"), nz)

    def cn(x: Term) -> Term:
        return r("wcel", x, r("cc"))

    def quad(a: Term, b: Term, c: Term, d: Term) -> Term:
        return r("wa", r("wa", a, b), r("wa", c, d))

    def split(a: Term, b: Term, c: Term, d: Term) -> tuple[Term, ...]:
        return (
            r("simpll", a, b, r("wa", c, d)),
            r("simplr", a, b, r("wa", c, d)),
            r("simprl", r("wa", a, b), c, d),
            r("simprr", r("wa", a, b), c, d),
        )

    types = tuple(map(cn, (z, w, u, v)))
    cells = (
        r.eq(r.add(z, u), hi),
        r.eq(r.add(z, v), lo),
        r.eq(r.add(w, u), lo),
        r.eq(r.add(w, v), hi),
    )
    left, right = quad(*types), quad(*cells)
    ph = r("wa", left, right)

    def under(h: Term, p: Term) -> Term:
        return r.assume(ph, cn(h), p)

    tr = tuple(
        r("adantr", left, x, right, p)
        for x, p in zip(types, split(*types), strict=True)
    )
    ar = tuple(
        r("adantl", right, x, left, p)
        for x, p in zip(cells, split(*cells), strict=True)
    )
    low = under(lo, r("2cn"))
    high = under(hi, r("addcli", lo, step, r("2cn"), rstep))
    sub = dict(ph=ph, Z=z, W=w, U=u, V=v, B=hi, C=lo)
    actual = tuple(
        sub[h.formula[1]]
        for h in r.entries["eliftpair"].contract.hypotheses
        if h.kind == "$f"
    )
    same = r("eliftpair", *actual, *tr, high, low, *ar)
    equal = r("eqtr4d", ph, hi, lo, r.add(lo, zero), same, r("addridd", ph, lo, low))
    contradiction = r(
        "addcanad",
        ph,
        lo,
        step,
        zero,
        low,
        under(step, rstep),
        under(zero, r("0cn")),
        equal,
    )
    no = r(
        "ax-mp",
        r("wne", step, zero),
        r("wn", r.eq(step, zero)),
        nonzero,
        r("neneq", step, zero),
    )
    out = r("mto", ph, r.eq(step, zero), no, contradiction)
    return (
        b"\n$( No complex additive table realizes the two orbit values 2 and 2 + 1/5. $)"
        + _Case(r, "eliftgrid").render(layout, "ZWUV", out)
    )


def unique(r: RPN, layout: Layout) -> bytes:
    """Two fixed endpoints admit at most one diagonal output, without division."""
    case = _Case(r, "eliftunique")
    ph = case.ph
    a, b, s, t, u, v, m, n = map(_letter, "ABSTUVMN")
    ra, rb, rs, rt, ru, rv, rm, rn = (
        case.assume(r("wcel", x, r("cc"))) for x in (a, b, s, t, u, v, m, n)
    )
    one, plus, times = r("c1"), r("caddc"), r("cmul")
    st, uv = (case.assume(r.eq(r.add(x, y), one)) for x, y in ((s, t), (u, v)))
    sa, tb, ua, vb = (
        case.assume(r.eq(r.mul(x, y), z))
        for x, y, z in ((s, a, m), (t, b, m), (u, a, n), (v, b, n))
    )

    def cross(
        x: Term, y: Term, c: Term, rx: Term, ry: Term, rc: Term, xc: Term, yc: Term
    ) -> Term:
        # y (x c) = x (y c) identifies y M with x N.
        x_c, y_c = r.mul(x, c), r.mul(y, c)
        return r(
            "3eqtr3d",
            ph,
            r.mul(y, x_c),
            r.mul(x, y_c),
            r.mul(y, m),
            r.mul(x, n),
            r("mul12d", ph, y, x, c, ry, rx, rc),
            r("oveq2d", ph, x_c, m, y, times, xc),
            r("oveq2d", ph, y_c, n, x, times, yc),
        )

    def combine(
        x: Term, y: Term, z: Term, rx: Term, ry: Term, rz: Term, total: Term
    ) -> Term:
        return r(
            "3eqtr3d",
            ph,
            r.mul(r.add(x, y), z),
            r.mul(one, z),
            r.add(r.mul(x, z), r.mul(y, z)),
            z,
            r("oveq1d", ph, r.add(x, y), one, z, times, total),
            r("adddird", ph, x, y, z, rx, ry, rz),
            r("mullidd", ph, z, rz),
        )

    um, vm, sn, tn = r.mul(u, m), r.mul(v, m), r.mul(s, n), r.mul(t, n)
    same = r(
        "oveq12d",
        ph,
        um,
        sn,
        vm,
        tn,
        plus,
        cross(s, u, a, rs, ru, ra, sa, ua),
        cross(t, v, b, rt, rv, rb, tb, vb),
    )
    out = r(
        "3eqtr3d",
        ph,
        r.add(um, vm),
        r.add(sn, tn),
        m,
        n,
        same,
        combine(u, v, m, ru, rv, rm, uv),
        combine(s, t, n, rs, rt, rn, st),
    )
    return (
        b"\n$( A fixed pair of axes gives at most one diagonal value, even with different weights. $)"
        + case.render(layout, "ABSTUVMN", out)
    )


def compile_example(report: Row, r: RPN, lay: Layout) -> tuple[Row, bytes]:
    fits = report["reconstructions"]
    if not isinstance(fits, dict):
        raise ValueError("expected dual --lift-rules report")
    shell = next(
        (
            f
            for f in fits.values()
            if f["chart"] == "nonzero_shell" and f["prefix"] == "legal"
        ),
        None,
    )
    if shell is None:
        raise ValueError("no guarded antipodal chart")
    if shell["scale"] != "-1" or shell["prefix"] != "legal":
        raise ValueError("no antipodal return")
    join = next((f for f in fits.values() if f["chart"] == "paired_axis_join"), None)
    if join is None:
        raise ValueError("no paired affine join")
    return dict(invariant(join), tower=join_test(join)), turn(r, lay) + lower(
        r, lay, join
    ) + paired(r, lay, close_grid=join.get("nodes") == ["2", "11/5"]) + unique(r, lay)


def study(data: bytes, *, sha256: str | None = None) -> tuple[Row, bytes]:
    """Recompute both charts from the checked input. No external hint is trusted."""
    index = CostIndex.read(data, sha256=sha256)
    fits = {
        k: a["reconstruction"]
        for k, v in from_index(index).results.items()
        if isinstance(a := v["analysis"], dict) and a.get("reconstruction")
    }
    dual, unit = compile_example(
        dict(reconstructions=fits), RPN(index.entries), Layout.scan(data)
    )
    checked = CostIndex.read(data + unit)
    names = sorted(checked.entries.keys() - index.entries.keys())
    expected = {
        "eliftcomm",
        "eliftprefix",
        "eliftmixed",
        "eliftturn",
        "eliftpair",
        "eliftunique",
    }
    if next(
        f
        for f in fits.values()
        if isinstance(f, dict) and f["chart"] == "paired_axis_join"
    ).get("nodes") == ["2", "11/5"]:
        expected.add("eliftgrid")
    if set(names) != expected or any(
        checked.entries[k].proof_hash is None for k in names
    ):
        raise ValueError("unexpected study contents")
    return dict(
        schema="skfd.lift-study.v1",
        mmverify=True,
        input_sha256=index.sha256,
        joint_sha256=checked.sha256,
        study_sha256=hashlib.sha256(unit).hexdigest(),
        dual=dual,
        costs={k: checked.entries[k].cost.operations for k in names},
    ), unit
