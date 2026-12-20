"""Small typed equivalence proofs available before falling back to cases.

Use ordinary Metamath rules to rotate, exchange and cancel a pair of factors.
All returned proofs are templates in the variables of the normalized goal.
"""

from __future__ import annotations

from ._dual_rpn import RPN, Term, leaf
from ._reversal_tautology import _Expr, _read
from .slice import Formula


def guarded(
    r: RPN, env: dict[str, Term], hs: tuple[Formula, ...], goal: Formula
) -> Formula:
    """Transport through two guarded equalities using disjunction elimination."""
    if len(hs) != 2 or "\\/" not in goal:
        return ()
    first, second = (_read(r, ("|-", *f), env) for f in hs)
    if any(t.op != "->" or t.children[1].op != "<->" for t in (first, second)):
        return ()
    g, h = first.children[0].term, second.children[0].term
    p, u = (x.term for x in first.children[1].children)
    v, q = (x.term for x in second.children[1].children)
    if v != u:
        return ()
    a, b = leaf("@0", "|-", *hs[0]), leaf("@1", "|-", *hs[1])
    gh, pq = r("wb", g, h), r("wb", p, q)
    d = r("wo", gh, pq)
    du = r("wb", d, u)
    for side, (f, k, x) in enumerate(((g, h, q), (h, g, p))):
        if ("|-", *goal) not in (
            ("|-", *r("wi", f, r("wb", x, du)).body),
            ("|-", *r("wi", f, r("wb", du, x)).body),
        ):
            continue
        xu = r("wb", x, u)
        # Under f, equality of guards implies k, hence x <-> u.
        step = r("com12", gh, f, k, r("biimpr" if side else "biimp", g, h))
        by_guard = r("syl6", f, gh, k, xu, step, a if side else r("bicomd", h, u, q, b))
        # Under f, equality of endpoints is equivalent to x <-> u.
        if side:
            rewrite = r("bibi2d", h, q, u, p, r("bicomd", h, u, q, b))
        else:
            rewrite = r(
                "bitrdi",
                g,
                pq,
                r("wb", u, q),
                xu,
                r("bibi1d", g, p, u, q, a),
                r("bicom", u, q),
            )
        fw = r("jaod", f, gh, xu, pq, by_guard, r("biimpd", f, pq, xu, rewrite))
        bw = r("syl6", f, xu, pq, d, r("biimprd", f, pq, xu, rewrite), r("olc", pq, gh))
        rel = r("impbid", f, d, xu, fw, bw)
        ud = r("wb", u, d)
        rot = r("sylib", f, r("wb", d, xu), r("wb", x, ud), rel, r("birot", d, x, u))
        ans = r("bitrdi", f, x, ud, du, rot, r("bicom", u, d))
        if ans.body != goal:
            ans = r("bicomd", f, x, du, ans)
        if ans.body != goal:
            raise ValueError("unexpected guarded transport")
        return ans.proof
    return ()


def shorten(
    r: RPN, hs: tuple[Formula, ...], goal: Formula, names: Formula
) -> tuple[str, ...]:
    if len(goal) > 48 or any(x in goal for x in ("-.", "/\\")):
        return ()
    env = {x: leaf("w" + x, "wff", x) for x in names}
    if proof := guarded(r, env, hs, goal):
        return proof
    target = _read(r, ("|-", *goal), env)
    guard = None
    if target.op == "->":
        flag, target = target.children
        guard = flag.term
    if target.op != "<->":
        return ()
    given: dict[tuple[Term, Term], Term] = {}
    for i, h in enumerate(hs):
        expr = _read(r, ("|-", *h), env)
        if guard:
            if expr.op != "->" or expr.children[0].term != guard:
                return ()
            expr = expr.children[1]
        if expr.op != "<->":
            return ()
        given[expr.children[0].term, expr.children[1].term] = leaf(
            "@" + str(i), "|-", *h
        )

    def eq(a: Term, b: Term) -> Term:
        return r("wb", a, b)

    def inv(a: Term, b: Term, p: Term) -> Term:
        return r("bicomd", guard, a, b, p) if guard else r("bicomi", a, b, p)

    def join(a: Term, b: Term, c: Term, x: Term, y: Term) -> Term:
        return r("bitrd", guard, a, b, c, x, y) if guard else r("bitri", a, b, c, x, y)

    def cond(a: Term, b: Term, p: Term) -> Term:
        return r("a1i", eq(a, b), guard, p) if guard else p

    def link(a: Term, b: Term) -> Term | None:
        if a == b:
            return r("biidd", guard, a) if guard else r("biid", a)
        if (a, b) in given:
            return given[a, b]
        if (b, a) in given:
            return inv(b, a, given[b, a])
        for (x, y), s in given.items():
            if x == a and (y, b) in given:
                return join(a, y, b, s, given[y, b])
            if y == a and (b, x) in given:
                return inv(b, a, join(b, x, a, given[b, x], s))
        return None

    def compare(x: _Expr, y: _Expr) -> Term | None:
        a, b = x.term, y.term
        if (pr := link(a, b)) is not None:
            return pr
        if guard or x.op != y.op or x.op not in ("<->", "\\/"):
            return None
        s, t = x.children
        v, w = y.children
        if s == w and v == t:
            return r("bicom" if x.op == "<->" else "orcom", s.term, t.term)
        prefix = "bi" if x.op == "<->" else "or"
        q1, q2 = compare(s, v), compare(t, w)
        if not q1 or not q2:
            return None
        if s == v:
            return r(prefix + "bi2i", t.term, w.term, s.term, q2)
        if t == w:
            return r(prefix + "bi1i", s.term, v.term, t.term, q1)
        return r(prefix + "bi12i", s.term, v.term, t.term, w.term, q1, q2)

    def eliminate(a: Term, b: Term, c: Term, proof: Term) -> Term:
        # a <-> b gives c <-> ((a <-> b) <-> c). Reassociate.
        ab = eq(a, b)
        first = r(
            "syl" if guard else "ax-mp",
            *((guard,) if guard else ()),
            ab,
            eq(c, eq(ab, c)),
            proof,
            r("pm5.501", ab, c),
        )
        return join(
            c,
            eq(ab, c),
            eq(a, eq(b, c)),
            first,
            cond(eq(ab, c), eq(a, eq(b, c)), r("biass", a, b, c)),
        )

    def rotate(a: Term, b: Term, c: Term) -> Term:
        return cond(eq(a, eq(b, c)), eq(b, eq(c, a)), r("birot", a, b, c))

    def tri(left: _Expr, right: _Expr) -> Term | None:
        if right.op != "<->" or right.children[1].op != "<->":
            return None
        x = left.term
        s = right.children[0].term
        t, u = (c.term for c in right.children[1].children)
        forms = [(s, t, u), (t, u, s), (u, s, t)]
        options = []
        for j, (a, b, c) in enumerate(forms):
            first = link(x, a)
            second = link(b, c)
            if first is None or second is None:
                continue
            bc = eq(b, c)
            z = eq(a, bc)
            via = r(
                "syl" if guard else "ax-mp",
                *((guard,) if guard else ()),
                bc,
                eq(a, eq(bc, a)),
                second,
                r("pm5.501", bc, a),
            )
            p = join(a, eq(bc, a), z, via, cond(eq(bc, a), z, r("bicom", bc, a)))
            if x != a:
                p = join(x, a, z, first, p)
            if j == 1:
                p = join(x, z, right.term, p, inv(right.term, z, rotate(s, t, u)))
            elif j == 2:
                p = join(x, z, right.term, p, rotate(u, s, t))
            options.append(p)
        return min(options, key=lambda t: len(t.proof)) if options else None

    def chain(x: _Expr) -> list[_Expr]:
        result = []
        while x.op == "<->":
            a, x = x.children
            result.append(a)
        return [*result, x]

    def fold(xs: list[_Expr]) -> Term:
        out = xs[-1].term
        for v in reversed(xs[:-1]):
            out = eq(v.term, out)
        return out

    def reduce_chain(left: _Expr, right: _Expr) -> Term | None:
        if guard:
            return None
        start, stop = chain(left), chain(right)
        if len(start) > 5 or len(start) < len(stop) or start[-1] != stop[-1]:
            return None
        # Weighted search. Preserve the final operand and allow adjacent
        # cancellation, congruence and adjacent exchange of outer factors.
        states: dict[tuple[_Expr, ...], tuple[int, Term | None]] = {
            tuple(start): (0, None)
        }
        todo = [tuple(start)]
        while todo:
            key = min(todo, key=lambda k: states[k][0])
            todo.remove(key)
            xs = list(key)
            cost, history = states[key]
            if xs == stop:
                return history
            current = fold(xs)
            for j in range(len(xs) - 1):
                a = xs[j].term

                def extend(new: list[_Expr], step: Term) -> None:
                    val = tuple(new)
                    if val == tuple(start):
                        return
                    for lindex in reversed(range(j)):
                        step = r(
                            "bibi2i",
                            fold(xs[lindex + 1 :]),
                            fold(new[lindex + 1 :]),
                            xs[lindex].term,
                            step,
                        )
                    if history:
                        step = join(left.term, current, fold(new), history, step)
                    if val not in states or len(step.proof) < states[val][0]:
                        states[val] = (len(step.proof), step)
                        if val not in todo:
                            todo.append(val)

                if (
                    len(xs) == len(stop)
                    and xs[j] != stop[j]
                    and (z := compare(xs[j], stop[j]))
                ):
                    w = fold(xs[j + 1 :])
                    extend(
                        [*xs[:j], stop[j], *xs[j + 1 :]],
                        r("bibi1i", a, stop[j].term, w, z),
                    )
                if j + 2 >= len(xs):
                    continue
                b, c = xs[j + 1].term, fold(xs[j + 2 :])
                if len(xs) > len(stop) and (z := compare(xs[j], xs[j + 1])):
                    extend(
                        xs[:j] + xs[j + 2 :],
                        inv(c, eq(a, eq(b, c)), eliminate(a, b, c, z)),
                    )
                if a != b:
                    exchange = join(
                        eq(a, eq(b, c)),
                        eq(b, eq(c, a)),
                        eq(b, eq(a, c)),
                        rotate(a, b, c),
                        r("bibi2i", eq(c, a), eq(a, c), b, r("bicom", c, a)),
                    )
                    extend([*xs[:j], xs[j + 1], xs[j], *xs[j + 2 :]], exchange)
        return None

    left, right = target.children
    options = []
    for i, (x, y) in enumerate(((left, right), (right, left))):
        for candidate in (compare(x, y), tri(x, y), reduce_chain(x, y)):
            if candidate:
                p = inv(x.term, y.term, candidate) if i else candidate
                if p.formula != ("|-", *goal):
                    raise ValueError("unexpected equivalence")
                options.append(p)
    return min((p.proof for p in options), key=len, default=())
