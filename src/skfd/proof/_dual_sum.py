"""Compile support bounds for a two-axis affine join."""

from __future__ import annotations

from collections.abc import Mapping

from ._dual_rpn import RPN, Term, leaf
from .slice import Contract


def sum_proof(
    r: RPN,
    frame: Contract,
    *,
    tight: bool,
    side: str | None = None,
    via: str | None = None,
    exchange: bool = False,
    helpers: Mapping[str, str] | None = None,
    short: bool = False,
) -> Term:
    # The exclusion schema is instantiated in the order of mandatory hypotheses.
    hs = [leaf(h.label, *h.formula) for h in frame.hypotheses]
    ph, vt, b, c, vs, rb0, rc0, hb0, hc0 = hs
    s, t = r("cv", vs), r("cv", vt)
    zero, one, two, three, four, real, le, lt, plus, times = (
        r(k)
        for k in ("cc0", "c1", "c2", "c3", "c4", "cr", "cle", "clt", "caddc", "cmul")
    )
    minus = r("cneg", two)
    a1, a2 = r("wcel", s, real), r("wcel", t, real)
    p1, p2, p3 = r.le(zero, s), r.le(zero, t), r.eq(r.add(s, t), one)
    norm = r("w3a", p1, p2, p3)
    h = r("wa", ph, a1)
    h2 = r("wa", h, a2)
    ctx = r("wa", h2, norm)

    def d(k: str, *args: Term) -> Term:
        return r(k, ctx, *args)

    def lift(x: Term) -> Term:
        return r(
            "ad3antrrr", ph, r("wcel", x, real), a1, a2, norm, rb0 if x == b else rc0
        )

    def bound(x: Term) -> Term:
        return r(
            "ad3antrrr",
            ph,
            r("wbr", x, three, lt),
            a1,
            a2,
            norm,
            hb0 if x == b else hc0,
        )

    def cn(x: Term, p: Term) -> Term:
        return d("recnd", x, p)

    def at(x: Term, k: str) -> Term:
        if helpers:
            return d(helpers["lift"], x, r(k))
        return r.assume(ctx, r("wcel", x, real), r(k))

    rs = r("simpllr", ph, a1, a2, norm)
    rt = (
        r("simplr", h, a2, norm)
        if short
        else r("adantr", h2, a2, norm, r("simpr", h, a2))
    )
    ns, nt, total = (r(k, h2, p1, p2, p3) for k in ("simpr1", "simpr2", "simpr3"))
    rb, rc = lift(b), lift(c)
    r2 = at(two, "2re")
    rn = d("renegcld", two, r2)
    prod1, prod2, prod3, prod4 = (
        r.mul(s, b),
        r.mul(t, minus),
        r.mul(s, minus),
        r.mul(t, c),
    )
    x, y = r.add(prod1, prod2), r.add(prod3, prod4)
    both = r("wa", r.eq(x, two), r.eq(y, two))

    def finish(cut: Term) -> Term:
        body = r("wa", norm, both)
        opened = r(
            "mpbir",
            r("wi", h2, r("wn", body)),
            r("wi", ctx, r("wn", both)),
            cut,
            r("nan", h2, norm, both),
        )
        out = r(
            "nrexdv",
            ph,
            r("wrex", body, vt, real),
            vs,
            real,
            r("nrexdv", h, body, vt, real, opened),
        )
        if out.formula != frame.conclusion:
            raise ValueError("wrong exclusion conclusion")
        return out

    if via is not None:
        if tight:
            raise ValueError("unrated intermediate support")
        return finish(
            d(via, b, c, s, t, rb, rc, rs, rt, bound(b), bound(c), ns, nt, total)
        )
    lhs = r.add(x, y)
    if tight:
        # x+y = s(B-2)+t(C-2) <= s+t = 1. No division by a weight.
        limit = one
        r1 = d("1red")
        r3 = at(three, "3re")

        def component(
            u: Term, v: Term, ru: Term, rv: Term, nonnegative: Term
        ) -> tuple[Term, Term, Term, Term]:
            coeff = r.add(v, minus)
            diff = r("co", v, two, r("cmin"))
            top = r.add(one, two)
            bd = d("ltled", v, three, rv, r3, bound(v))
            hi = d(
                "breqtrrd",
                v,
                three,
                top,
                le,
                bd,
                r.assume(ctx, r.eq(top, three), r("1p2e3")),
            )
            low = d(
                "mpbird",
                r.le(diff, one),
                r.le(v, top),
                hi,
                d("lesubaddd", v, two, one, rv, r2, r1),
            )
            up = d(
                "eqbrtrd",
                coeff,
                diff,
                one,
                le,
                d("negsubd", v, two, cn(v, rv), d("2cnd")),
                low,
            )
            rcoef = d("readdcld", v, minus, rv, rn)
            weighted = r.mul(u, coeff)
            proof = d("lemul2ad", coeff, one, u, rcoef, r1, ru, nonnegative, up)
            clipped = d(
                "breqtrd",
                weighted,
                r.mul(u, one),
                u,
                le,
                proof,
                d("mulridd", u, cn(u, ru)),
            )
            distribute = d("adddid", u, v, minus, cn(u, ru), cn(v, rv), cn(minus, rn))
            return weighted, d("remulcld", u, coeff, ru, rcoef), clipped, distribute

        x1, u1, v1, w1 = component(s, b, rs, rb, ns)
        x2, u2, v2, w2 = component(t, c, rt, rc, nt)
        upper = d("le2addd", x1, x2, s, t, u1, u2, rs, rt, v1, v2)
        row1, row2 = r.add(prod1, prod3), r.add(prod4, prod2)
        expanded = d("oveq12d", x1, row1, x2, row2, plus, w1, w2)
        change = d(
            "add42d",
            prod1,
            prod2,
            prod3,
            prod4,
            d("mulcld", s, b, cn(s, rs), cn(b, rb)),
            d("mulcld", t, minus, cn(t, rt), cn(minus, rn)),
            d("mulcld", s, minus, cn(s, rs), cn(minus, rn)),
            d("mulcld", t, c, cn(t, rt), cn(c, rc)),
        )
        equal = d("eqtr4d", r.add(x1, x2), r.add(row1, row2), lhs, expanded, change)
        estimate = d(
            "3brtr3d", r.add(x1, x2), r.add(s, t), lhs, one, le, upper, equal, total
        )
    else:
        if not side:
            raise ValueError("a relaxed bound requires a verified side lemma")
        limit = three
        r3 = at(three, "3re")
        u, v = r.mul(s, three), r.mul(t, three)
        left = d(side, b, s, t, rb, rs, rt, bound(b), ns, nt)
        rev = d(side, c, t, s, rc, rt, rs, bound(c), nt, ns)
        rprod3 = d("remulcld", s, minus, rs, rn)
        rprod4 = d("remulcld", t, c, rt, rc)
        flip = d(
            helpers["swap"] if helpers else "addcomd",
            prod3,
            prod4,
            # The exchanged row needs commutation in CC. The negative factor
            # can be classified there directly while real bounds stay in RR.
            d("mulcld", s, minus, cn(s, rs), d("negcld", two, d("2cnd")))
            if exchange
            else cn(prod3, rprod3),
            cn(prod4, rprod4),
        )
        right = d("eqbrtrd", y, r.add(prod4, prod3), v, le, flip, rev)
        rx = d(
            "readdcld",
            prod1,
            prod2,
            d("remulcld", s, b, rs, rb),
            d("remulcld", t, minus, rt, rn),
        )
        ry = d("readdcld", prod3, prod4, rprod3, rprod4)
        if helpers:
            rx = d(helpers["row"], s, b, t, minus, rs, rb, rt, rn)
            ry = d(helpers["row"], s, minus, t, c, rs, rn, rt, rc)
        upper = d(
            "le2addd",
            x,
            y,
            u,
            v,
            rx,
            ry,
            d("remulcld", s, three, rs, r3),
            d("remulcld", t, three, rt, r3),
            left,
            right,
        )
        c3 = (
            cn(three, r3)
            if short
            else r.assume(ctx, r("wcel", three, r("cc")), r("3cn"))
        )
        equal = d(
            "3eqtr3d",
            r.mul(r.add(s, t), three),
            r.mul(one, three),
            r.add(u, v),
            three,
            d("oveq1d", r.add(s, t), one, three, times, total),
            d("adddird", s, t, three, cn(s, rs), cn(t, rt), c3),
            d("mullidd", three, c3),
        )
        if helpers:
            equal = d(
                "eqtr3d",
                r.mul(r.add(s, t), three),
                r.add(u, v),
                three,
                d("adddird", s, t, three, cn(s, rs), cn(t, rt), c3),
                d(
                    helpers["subst"],
                    r.add(s, t),
                    three,
                    times,
                    one,
                    three,
                    total,
                    d("mullidd", three, c3),
                ),
            )
        estimate = d("breqtrd", lhs, r.add(u, v), three, le, upper, equal)
    # If both rows hold, their sum is four, contradicting the compiled support.
    impossible = r(
        "mpbi",
        r("wbr", limit, four, lt),
        r("wn", r.le(four, limit)),
        r("1lt4" if tight else "3lt4"),
        r("ltnlei", limit, four, r("1re" if tight else "3re"), r("4re")),
    )
    sum4 = r(
        "eqtrdi",
        both,
        lhs,
        r.add(two, two),
        four,
        r("oveq12", x, two, y, two, plus),
        r("2p2e4"),
    )
    denied = r(
        "mtbiri",
        both,
        r.le(lhs, limit),
        r.le(four, limit),
        impossible,
        r("breq1d", both, lhs, four, limit, le, sum4),
    )
    cut = r("nsyl3", both, r.le(lhs, limit), ctx, denied, estimate)
    return finish(cut)


def side_proof(
    r: RPN,
    frame: Contract,
    helpers: Mapping[str, str] | None = None,
    short: bool = False,
) -> Term:
    ph, b, s, t, rb, rs, rt, hb, ns, nt = [
        leaf(h.label, *h.formula) for h in frame.hypotheses
    ]
    z, two, three, rr, le = (r(k) for k in ("cc0", "c2", "c3", "cr", "cle"))
    n = r("cneg", two)

    def d(k: str, *args: Term) -> Term:
        return r(k, ph, *args)

    def at(x: Term, k: str) -> Term:
        return (
            d(helpers["lift"], x, r(k))
            if helpers
            else r.assume(ph, r("wcel", x, rr), r(k))
        )

    r2, r3, r0 = at(two, "2re"), at(three, "3re"), d("0red")
    rn = d("renegcld", two, r2)
    a, b0, c = r.mul(s, b), r.mul(t, n), r.mul(s, three)
    ra = d("remulcld", s, b, rs, rb)
    rb0 = d("remulcld", t, n, rt, rn)
    rc = d("remulcld", s, three, rs, r3)
    p = d("lemul2ad", b, three, s, rb, r3, rs, ns, d("ltled", b, three, rb, r3, hb))
    sign = (
        r.assume(
            ph,
            r.le(n, z),
            r(
                "mpbi",
                r.le(z, two),
                r.le(n, z),
                r("0le2"),
                r(
                    "ax-mp",
                    r("wcel", two, rr),
                    r("wb", r.le(z, two), r.le(n, z)),
                    r("2re"),
                    r("le0neg2", two),
                ),
            ),
        )
        if not short
        else d("mpbii", r.le(z, two), r.le(n, z), r("0le2"), d("le0neg2d", two, r2))
    )
    q = d("lemul2ad", n, z, t, rn, r0, rt, nt, sign)
    q = d("breqtrd", b0, r.mul(t, z), z, le, q, d("mul01d", t, d("recnd", t, rt)))
    upper = d("le2addd", a, b0, c, z, ra, rb0, rc, r0, p, q)
    out = d(
        "breqtrd",
        r.add(a, b0),
        r.add(c, z),
        c,
        le,
        upper,
        d("addridd", c, d("recnd", c, rc)),
    )
    if out.formula != frame.conclusion:
        raise ValueError("wrong coordinate estimate")
    return out
