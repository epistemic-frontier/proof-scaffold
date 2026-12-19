"""A strategy for a reversed extension prefix, over the abstract Tarski interface."""

from __future__ import annotations

from ._dual_rpn import RPN, Term, leaf


def diagonal(r: RPN) -> tuple[tuple[Term, ...], Term, Term, Term]:
    vx, vz = leaf("vx", "setvar", "x"), leaf("vz", "setvar", "z")
    x, z = r("cv", vx), r("cv", vz)
    a, y, p, g, i, d = (leaf("c" + k, "class", k) for k in "XYPGID")
    base, dist, itv = (
        leaf("dt." + k, "|-", v, "=", "(", fn, "`", "G", ")")
        for k, v, fn in (
            ("base", "P", "Base"),
            ("dist", "D", "dist"),
            ("itv", "I", "Itv"),
        )
    )
    structure = r("wcel", g, r("cstrkg"))

    def mem(t: Term) -> Term:
        return r("wcel", t, p)

    def ne(t: Term) -> Term:
        return r("wne", t, y)

    def interval(t: Term) -> Term:
        return r("co", t, z, i)

    def incidence(t: Term) -> Term:
        return r("wcel", y, interval(t))

    yz, ay = r("co", y, z, d), r("co", a, y, d)
    congr = r.eq(yz, ay)

    def goal(t: Term) -> Term:
        return r("wa", incidence(t), congr)

    def guard(t: Term) -> Term:
        return r("wi", ne(t), goal(t))

    models, ap, yp, distinct = (
        leaf("dt." + k, "|-", *f.body)
        for k, f in (
            ("model", structure),
            ("point", mem(a)),
            ("center", mem(y)),
            ("distinct", ne(a)),
        )
    )

    def lift(context: Term, h: Term) -> Term:
        return r.assume(
            context, {models: structure, ap: mem(a), yp: mem(y), distinct: ne(a)}[h], h
        )

    def common(context: Term) -> tuple[Term, ...]:
        return p, g, i, d, base, dist, itv, lift(context, models)

    def apart(ctx: Term, zp: Term, at_a: Term) -> Term:
        xp, yp0 = lift(ctx, ap), lift(ctx, yp)
        eq = r("eqcomd", ctx, yz, ay, r("simprd", ctx, incidence(a), congr, at_a))
        return r(
            "tgcgrneq",
            ctx,
            a,
            y,
            y,
            z,
            *common(ctx),
            xp,
            yp0,
            yp0,
            zp,
            eq,
            lift(ctx, distinct),
        )

    def identify(ctx: Term, zp: Term, inside: Term) -> Term:
        yp0 = lift(ctx, yp)
        reflexive = r("tgbtwntriv2", ctx, y, z, *common(ctx), yp0, zp)
        return r(
            "tgbtwnswapid", ctx, y, z, z, *common(ctx), yp0, zp, zp, inside, reflexive
        )

    # Explicit two-move certificate: X refutes the proposed z, or z is legal
    # and refutes itself. No choice or witness extraction from negation.
    test = r("wa", mem(z), goal(a))
    first = apart(test, r("simpl", mem(z), goal(a)), r("simpr", mem(z), goal(a)))
    under = r("wa", test, goal(z))
    forced = identify(
        under,
        r("simpll", mem(z), goal(a), goal(z)),
        r("simprl", test, incidence(z), congr),
    )
    failure = r(
        "mtand", test, goal(z), r.eq(y, z), r("neneqd", test, y, z, first), forced
    )
    response = r("wa", ne(z), r("wn", goal(z)))
    both = r(
        "jca", test, ne(z), r("wn", goal(z)), r("necomd", test, y, z, first), failure
    )
    either = r("wo", r("wn", goal(a)), response)
    choose = r(
        "sylib",
        mem(z),
        r("wi", goal(a), response),
        either,
        r("ex", mem(z), goal(a), response, both),
        r("imor", goal(a), response),
    )
    reply = r("rgen", either, vz, p, choose)
    # The ordinary extension admits an endpoint chosen after seeing x.
    ok = r("wa", mem(x), ne(x))
    unique = r(
        "tgsegconeu",
        ok,
        vz,
        a,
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
        lift(ok, models),
        r("simpl", mem(x), ne(x)),
        lift(ok, yp),
        lift(ok, ap),
        lift(ok, yp),
        r("simpr", mem(x), ne(x)),
    )
    exists = r("wrex", goal(x), vz, p)
    one = r(
        "syl",
        ok,
        r("wreu", goal(x), vz, p),
        exists,
        unique,
        r("reurex", goal(x), vz, p),
    )
    positive = r(
        "rgen", r("wi", ne(x), exists), vx, p, r("ex", mem(x), ne(x), exists, one)
    )
    # A constant endpoint must work first at X and then at the endpoint itself.
    allx = r("wral", guard(x), vx, p)
    ctx = r("wa", mem(z), allx)
    zp = r("simpl", mem(z), allx)
    full = r("simpr", mem(z), allx)

    def play(w: Term, wp: Term, legal: Term) -> Term:
        equiv = r(
            "syl",
            r.eq(x, w),
            r.eq(interval(x), interval(w)),
            r("wb", incidence(x), incidence(w)),
            r("oveq1", x, w, z, i),
            r("eleq2", interval(x), interval(w), y),
        )
        subst = r(
            "imbi12d",
            r.eq(x, w),
            ne(x),
            ne(w),
            goal(x),
            goal(w),
            r("neeq1", x, w, y),
            r("anbi1d", r.eq(x, w), incidence(x), incidence(w), congr, equiv),
        )
        fact = r("rspcdva", ctx, guard(x), guard(w), vx, p, w, subst, full, wp)
        return r("mpd", ctx, ne(w), goal(w), legal, fact)

    xp = lift(ctx, ap)
    at_a = play(a, xp, lift(ctx, distinct))
    separate = apart(ctx, zp, at_a)
    at_z = play(z, zp, r("necomd", ctx, y, z, separate))
    inside = r("simpld", ctx, incidence(z), congr, at_z)
    equal = identify(ctx, zp, inside)
    denied = r(
        "pm2.65da", mem(z), allx, r.eq(y, z), equal, r("neneqd", ctx, y, z, separate)
    )
    negative = r("nrex", allx, vz, p, denied)
    return (base, dist, itv, models, ap, yp, distinct), positive, negative, reply
