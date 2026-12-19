"""Chart identities for the equivariant section and its two forbidden restrictions."""

from __future__ import annotations

from .witness import Row
from ._dual_rpn import RPN, Term
from ._extraction import Layout
from ._orbit_study import _Case, _letter


def diagram(r: RPN, layout: Layout) -> bytes:
    """Both fixed rows equal (X+Y)/2. The identity also works over CC."""
    case = _Case(r, "eliftcomm")
    b, c, s, t, n = map(_letter, "BCSTN")
    ph = case.ph
    one, two, plus, times, div = (r(k) for k in ("c1", "c2", "caddc", "cmul", "cdiv"))

    def d(k: str, *args: Term) -> Term:
        return r(k, ph, *args)

    def complex_(x: Term) -> Term:
        return case.assume(r("wcel", x, r("cc")))

    sb, tc, sn, tn = r.mul(s, b), r.mul(t, c), r.mul(s, n), r.mul(t, n)
    rb, rc, rs, rt, rn = map(complex_, (b, c, s, t, n))
    total = case.assume(r.eq(r.add(s, t), one))
    u, v, w, z = (
        d("mulcld", x, y, h, k)
        for x, y, h, k in (
            (s, b, rs, rb),
            (t, c, rt, rc),
            (s, n, rs, rn),
            (t, n, rt, rn),
        )
    )
    x, y = r.add(sb, tn), r.add(sn, tc)
    lhs = r.add(x, y)
    point = r.add(sb, tc)
    folded = r.add(point, n)
    swap = d("oveq2d", y, r.add(tc, sn), x, plus, d("addcomd", sn, tc, w, v))
    change = d("add4d", sb, tn, tc, sn, u, z, v, w)
    affine = d(
        "3eqtr3d",
        r.mul(r.add(t, s), n),
        r.mul(one, n),
        r.add(tn, sn),
        n,
        d(
            "oveq1d",
            r.add(t, s),
            one,
            n,
            times,
            d(
                "eqtrd",
                r.add(t, s),
                r.add(s, t),
                one,
                d("addcomd", t, s, rt, rs),
                total,
            ),
        ),
        d("adddird", t, s, n, rt, rs, rn),
        d("mullidd", n, rn),
    )
    fixed = d("oveq2d", r.add(tn, sn), n, point, plus, affine)
    collapsed = d(
        "3eqtrd",
        lhs,
        r.add(x, r.add(tc, sn)),
        r.add(point, r.add(tn, sn)),
        folded,
        swap,
        change,
        fixed,
    )

    def half(a: Term) -> Term:
        return r("co", a, two, div)

    h = half(one)
    r1 = d("1cnd")
    rh = d("halfcld", one, r1)
    rp = d("addcld", sb, tc, u, v)
    rf = d("addcld", point, n, rp, rn)
    hn, hp = r.mul(h, n), r.mul(h, point)
    top, bot = r.add(hp, hn), r.add(hn, hp)
    dist = d("adddid", h, point, n, rh, rp, rn)
    nz = r.assume(ph, r("wne", two, r("cc0")), r("2ne0"))
    divide = d("div32d", one, two, folded, r1, d("2cnd"), rf, nz)
    identity = d("mullidd", half(folded), d("halfcld", folded, rf))
    ratio = d(
        "eqtrd",
        r.mul(h, folded),
        r.mul(one, half(folded)),
        half(folded),
        divide,
        identity,
    )
    first = d(
        "3eqtr3d",
        r.mul(h, folded),
        half(folded),
        top,
        half(lhs),
        ratio,
        dist,
        d("oveq1d", folded, lhs, two, div, d("eqcomd", lhs, folded, collapsed)),
    )
    second = d(
        "eqtrd",
        bot,
        top,
        half(lhs),
        d("addcomd", hn, hp, d("mulcld", h, n, rh, rn), d("mulcld", h, point, rh, rp)),
        first,
    )
    goal = d("jca", r.eq(top, half(lhs)), r.eq(bot, half(lhs)), first, second)
    return (
        b"\n$( Weighted reconstruction commutes with averaging both coordinates. $)"
        + case.render(layout, "BCSTN", goal)
    )


def prefix(r: RPN, layout: Layout) -> bytes:
    case = _Case(r, "eliftprefix")
    b, c, p = map(_letter, "BCP")
    ph = case.ph
    zero, one, plus = r("cc0"), r("c1"), r("caddc")
    rb, rc = (case.assume(r("wcel", a, r("cc"))) for a in (b, c))

    def d(k: str, *args: Term) -> Term:
        return r(k, ph, *args)

    left = r.add(r.mul(one, b), r.mul(zero, c))
    right = r.add(r.mul(zero, b), r.mul(one, c))
    pl = case.assume(r.eq(p, left))
    pr = case.assume(r.eq(p, right))
    ab = d(
        "3eqtrd",
        p,
        left,
        r.add(b, zero),
        b,
        pl,
        d(
            "oveq12d",
            r.mul(one, b),
            b,
            r.mul(zero, c),
            zero,
            plus,
            d("mullidd", b, rb),
            d("mul02d", c, rc),
        ),
        d("addridd", b, rb),
    )
    ac = d(
        "3eqtrd",
        p,
        right,
        r.add(zero, c),
        c,
        pr,
        d(
            "oveq12d",
            r.mul(zero, b),
            zero,
            r.mul(one, c),
            c,
            plus,
            d("mul02d", b, rb),
            d("mullidd", c, rc),
        ),
        d("addlidd", c, rc),
    )
    return (
        b"\n$( One endpoint chosen before both simplex extremes forces equal inputs. $)"
        + case.render(layout, "BCP", d("eqtr3d", p, b, c, ab, ac))
    )


def mixed(r: RPN, layout: Layout) -> bytes:
    case = _Case(r, "eliftmixed")
    ph = case.ph
    z, w, u, v, b, c = map(_letter, "ZWUVBC")
    rz, ru, rv = (case.assume(r("wcel", a, r("cc"))) for a in (z, u, v))
    zu, zv, wu, wv = r.add(z, u), r.add(z, v), r.add(w, u), r.add(w, v)
    a1, a2, a3, a4 = (
        case.assume(r.eq(x, y)) for x, y in ((zu, c), (zv, c), (wu, c), (wv, b))
    )
    same = r("addcanad", ph, z, u, v, rz, ru, rv, r("eqtr4d", ph, zu, c, zv, a1, a2))
    moved = r("oveq2d", ph, u, v, w, r("caddc"), same)
    collapse = r("eqtr3d", ph, wu, wv, c, moved, a3)
    out = r("eqtr3d", ph, wv, b, c, a4, collapse)
    return (
        b"\n$( The four corners of an additive reconstruction force B = C. $)"
        + case.render(layout, "ZWUVBC", out)
    )


def compile_chart(r: RPN, layout: Layout) -> bytes:
    return diagram(r, layout) + prefix(r, layout) + mixed(r, layout)


def lower(r: RPN, layout: Layout, chart: Row) -> bytes:
    """Check pivot order, matching and the four-corner proof interface."""
    if chart.get("chart") != "paired_axis_join":
        return b""
    if chart.get("products") != [["B", "s"], ["C", "t"]] or chart.get(
        "fixed_weights"
    ) != ["1/2", "1/2"]:
        raise ValueError("unsupported lift matching")
    low, h = chart["nodes"] if isinstance(chart["nodes"], list) else (None, None)
    if not isinstance(low, str) or not isinstance(h, str) or low == h:
        raise ValueError("missing distinct nodes")
    terms = [
        dict(point=[u, low, s, t], weight=w, value=value)
        for u, s, t, w, value in (
            (low, "0", "1", 1, low),
            (low, "1", "0", -1, low),
            (h, "0", "1", -1, low),
            (h, "1", "0", 1, h),
        )
    ]
    for key, rows in (("prefix_obstruction", terms[2:]), ("mixed_obstruction", terms)):
        cert = chart.get(key)
        if not isinstance(cert, dict) or cert.get("terms") != rows:
            raise ValueError("unexpected obstruction weights")
    return compile_chart(r, layout)
