"""Proof-producing rules for the two-start obstruction and a swap-invariant dual."""

from __future__ import annotations

from ._dual_rpn import RPN, Term, leaf
from ._dual_study import _block
from ._extraction import Layout
from .slice import Contract, Hypothesis


class _Case:
    def __init__(self, r: RPN, label: str):
        self.r = r
        self.ph = leaf("wph", "wff", "ph")
        self.label = label
        self.given: list[Hypothesis] = []

    def hyp(self, *body: str) -> Term:
        name = f"{self.label}.{len(self.given)+1}"
        self.given.append(Hypothesis("$e", name, ("|-", *body)))
        return leaf(name, "|-", *body)

    def assume(self, f: Term) -> Term:
        return self.hyp(*self.r("wi", self.ph, f).body)

    def render(self, layout: Layout, letters: str, goal: Term) -> bytes:
        names = set(letters)
        if any("ph" in h.formula for h in self.given):
            names.add("ph")
        fl = tuple(h for _, h in layout.globals if h.formula[1] in names)
        if len(fl) != len(names):
            raise ValueError("missing orbit study variables")
        dv = frozenset(
            (min(s, b), max(s, b)) for b in names & {"z", "v"} for s in names - {b}
        )
        frame = Contract(fl + tuple(self.given), goal.formula, dv)
        return _block(self.r, frame, [(self.label, goal)])


def _letter(k: str) -> Term:
    return leaf("c" + k, "class", k)


def pair_obstruction(r: RPN, layout: Layout) -> bytes:
    """A common solution would give two successors for the same reversed ray."""
    case = _Case(r, "gapair")
    ph = case.ph
    p, g, d, i, x, y, u, v = map(_letter, "PGDIXYUV")
    vz = leaf("vz", "setvar", "z")
    z = r("cv", vz)
    base, dist, itv = (
        case.hyp(k, "=", "(", s, "`", "G", ")")
        for k, s in (("P", "Base"), ("D", "dist"), ("I", "Itv"))
    )

    def mem(a: Term) -> Term:
        return r("wcel", a, p)

    def bt(a: Term, b: Term) -> Term:
        return r("wcel", y, r("co", a, b, i))

    def measure(a: Term, b: Term) -> Term:
        return r("co", a, b, d)

    def radius(a: Term) -> Term:
        return r.eq(measure(y, a), measure(x, y))

    target = r("w3a", bt(u, z), bt(v, z), radius(z))
    h = r("wa", ph, mem(z))
    ctx = r("wa", h, target)

    def under(f: Term) -> Term:
        return r("ad2antrr", ph, f, mem(z), target, case.assume(f))

    model = under(r("wcel", g, r("cstrkg")))
    xp, yp, up, vp = (under(mem(a)) for a in (x, y, u, v))
    xy = under(r("wne", x, y))
    eu, ev = under(radius(u)), under(radius(v))
    distinct = case.assume(r("wne", u, v))
    zp = r("simplr", ph, mem(z), target)
    given1, given2, ez = (
        r(k, h, bt(u, z), bt(v, z), radius(z)) for k in ("simpr1", "simpr2", "simpr3")
    )
    common = p, g, i, d, base, dist, itv, model
    rev = r("eqcomd", ctx, measure(y, z), measure(x, y), ez)
    neq = r("tgcgrneq", ctx, x, y, y, z, *common, xp, yp, yp, zp, rev, xy)

    def reverse(a: Term, ap: Term, inc: Term) -> Term:
        return r("tgbtwncom", ctx, a, y, z, *common, ap, yp, zp, inc)

    forced = r(
        "tgsegconeq",
        ctx,
        y,
        x,
        y,
        z,
        p,
        u,
        v,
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
        up,
        vp,
        r("necomd", ctx, y, z, neq),
        reverse(u, up, given1),
        reverse(v, vp, given2),
        eu,
        ev,
    )
    contradiction = r(
        "neneqd", h, u, v, r("adantr", ph, r("wne", u, v), mem(z), distinct)
    )
    denied = r("mtand", h, target, r.eq(u, v), contradiction, forced)
    out = r("nrexdv", ph, target, vz, p, denied)
    return (
        b"\n$( Two distinct starts on the same nonzero sphere have no common extension. $)"
        + case.render(layout, "PGDIXYUVz", out)
    )


def averaged_support(r: RPN, layout: Layout) -> bytes:
    """Sum the two orbit inequalities. Scaling by two avoids a division proof."""
    a, b, x, y, m, t = map(_letter, "ABXYMT")

    def compile_case(strict: bool) -> bytes:
        case = _Case(r, "gaavgstrict" if strict else "gaavg")
        ph = case.ph

        def q(k: str, *args: Term) -> Term:
            return r(k, ph, *args)

        def real(v: Term) -> Term:
            return case.assume(r("wcel", v, r("cr")))

        ra, rb, rm = real(a), real(b), real(m)

        def cn(v: Term, rv: Term) -> Term:
            return q("recnd", v, rv)

        def dist(v: Term, rv: Term) -> Term:
            return q("adddird", a, b, v, cn(a, ra), cn(b, rb), cn(v, rv))

        def mul(u: Term, v: Term, ru: Term, rv: Term) -> Term:
            return q("remulcld", u, v, ru, rv)

        def add(u: Term, v: Term, ru: Term, rv: Term) -> Term:
            return q("readdcld", u, v, ru, rv)

        ab = r.add(a, b)
        if strict:
            rt = real(t)
            value = r.add(r.mul(a, t), r.mul(b, t))
            rab = add(a, b, ra, rb)
            top = r.mul(ab, t)
            bound = q(
                "breqtrrd",
                m,
                value,
                top,
                r("clt"),
                case.assume(r("wbr", m, value, r("clt"))),
                dist(t, rt),
            )
            re = mul(ab, t, rab, rt)
            result = q("lt2addd", m, m, top, top, rm, rm, re, re, bound, bound)
            return case.render(layout, "ABMT", result)
        rx, ry = real(x), real(y)
        ax, by, bx, ay = r.mul(a, x), r.mul(b, y), r.mul(b, x), r.mul(a, y)
        rax, rby, rbx, ray = (
            mul(a, x, ra, rx),
            mul(b, y, rb, ry),
            mul(b, x, rb, rx),
            mul(a, y, ra, ry),
        )
        left, right = r.add(ax, by), r.add(bx, ay)
        limit = q(
            "le2addd",
            left,
            right,
            m,
            m,
            add(ax, by, rax, rby),
            add(bx, ay, rbx, ray),
            rm,
            rm,
            case.assume(r.le(left, m)),
            case.assume(r.le(right, m)),
        )
        grouping = q(
            "add42d", ax, by, bx, ay, cn(ax, rax), cn(by, rby), cn(bx, rbx), cn(ay, ray)
        )
        expanded = q(
            "oveq12d",
            r.mul(ab, x),
            r.add(ax, bx),
            r.mul(ab, y),
            r.add(ay, by),
            r("caddc"),
            dist(x, rx),
            dist(y, ry),
        )
        support = r.add(r.mul(ab, x), r.mul(ab, y))
        same = q(
            "eqtr4d",
            support,
            r.add(r.add(ax, bx), r.add(ay, by)),
            r.add(left, right),
            expanded,
            grouping,
        )
        result = q(
            "eqbrtrd", support, r.add(left, right), r.add(m, m), r("cle"), same, limit
        )
        return case.render(layout, "ABXYM", result)

    return (
        b"\n$( Swap orbit sum. The same positive factor occurs in the upper bound and strict gap. $)"
        + compile_case(False)
        + compile_case(True)
    )


def fixed_challenges(r: RPN, layout: Layout) -> bytes:
    """Choose the second start before any proposed common endpoint is inspected."""
    case = _Case(r, "gapick")
    p, g, i, d, x, y = map(_letter, "PGIDXY")
    vv, vz = (leaf("v" + k, "setvar", k) for k in "vz")
    v, z = r("cv", vv), r("cv", vz)
    base, dist, itv = (
        case.hyp(k, "=", "(", s, "`", "G", ")")
        for k, s in (("P", "Base"), ("D", "dist"), ("I", "Itv"))
    )

    def mem(a: Term) -> Term:
        return r("wcel", a, p)

    def bt(a: Term, b: Term) -> Term:
        return r("wcel", y, r("co", a, b, i))

    def radius(a: Term) -> Term:
        return r.eq(r("co", y, a, d), r("co", x, y, d))

    def q(a: Term) -> Term:
        return r("wa", bt(x, a), radius(a))

    model = r("wcel", g, r("cstrkg"))
    xy = r("wne", x, y)
    facts = [(f, case.hyp(*f.body)) for f in (model, mem(x), mem(y), xy)]
    truth = r("wtru")

    def lift(c: Term) -> tuple[Term, ...]:
        return tuple(r.assume(c, f, pr) for f, pr in facts)

    isg, xp, yp, ne = lift(truth)
    unique = r(
        "tgsegconeu",
        truth,
        vv,
        x,
        y,
        p,
        g,
        i,
        d,
        x,
        y,
        base,
        dist,
        itv,
        isg,
        xp,
        yp,
        xp,
        yp,
        ne,
    )
    existence = r(
        "mptru",
        r("wrex", q(v), vv, p),
        r(
            "syl",
            truth,
            r("wreu", q(v), vv, p),
            r("wrex", q(v), vv, p),
            unique,
            r("reurex", q(v), vv, p),
        ),
    )
    h = r("wa", mem(v), q(v))
    b = r("wa", h, mem(z))
    joint = r("wa", q(z), bt(v, z))
    ctx = r("wa", b, joint)
    im, xmem, ymem, distinct = lift(ctx)
    common = (p, g, i, d, base, dist, itv, im)
    vp = r("simplll", mem(v), q(v), mem(z), joint)
    zp = r("simplr", h, mem(z), joint)
    qt = r("simpllr", mem(v), q(v), mem(z), joint)
    iv = r("simpld", ctx, bt(x, v), radius(v), qt)
    ev = r("simprd", ctx, bt(x, v), radius(v), qt)
    iz = r("simprll", b, bt(x, z), radius(z), bt(v, z))
    ez = r("simprlr", b, bt(x, z), radius(z), bt(v, z))
    same = r(
        "tgsegconeq",
        ctx,
        y,
        x,
        y,
        x,
        p,
        v,
        z,
        g,
        i,
        d,
        base,
        dist,
        itv,
        im,
        ymem,
        xmem,
        ymem,
        xmem,
        vp,
        zp,
        distinct,
        iv,
        iz,
        ev,
        ez,
    )
    nonzero = r(
        "tgcgrneq",
        ctx,
        x,
        y,
        y,
        v,
        *common,
        xmem,
        ymem,
        ymem,
        vp,
        r("eqcomd", ctx, r("co", y, v, d), r("co", x, y, d), ev),
        distinct,
    )
    trivial = r("tgbtwntriv2", ctx, y, z, *common, ymem, zp)
    in_yz = r("eqeltrd", ctx, v, z, r("co", y, z, i), same, trivial)
    collapse = r(
        "tgbtwnswapid",
        ctx,
        y,
        v,
        z,
        *common,
        ymem,
        vp,
        zp,
        r("simprr", b, q(z), bt(v, z)),
        in_yz,
    )
    cut = r("pm2.65da", b, joint, r.eq(y, v), collapse, r("neneqd", ctx, y, v, nonzero))
    excluded = r("wn", r("wrex", joint, vz, p))
    result = r("wa", q(v), excluded)
    both = r(
        "jca",
        h,
        q(v),
        excluded,
        r("simpr", mem(v), q(v)),
        r("nrexdv", h, joint, vz, p, cut),
    )
    move = r("reximia", q(v), result, vv, p, r("ex", mem(v), q(v), result, both))
    out = r("ax-mp", r("wrex", q(v), vv, p), r("wrex", result, vv, p), existence, move)
    return (
        b"\n$( A second challenge can be chosen once, before every proposed endpoint. $)"
        + case.render(layout, "PGIDXYvz", out)
    )
