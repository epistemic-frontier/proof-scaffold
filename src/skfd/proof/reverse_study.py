"""Replay inferred actions using small, explicitly supported proof plans."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256 as digest
from itertools import permutations

from ._dual_rpn import RPN, Term, leaf
from ._orbit_study import _Case, _letter
from .cost import CostIndex
from .reverse_rules import Rule, find, tag_permutation
from .slice import Contract, Hypothesis
from .sync_study import _emit
from .witness import Row


def _instantiate(r: RPN, key: str, env: dict[str, Term], *args: Term) -> Term:
    floats = [
        env[h.formula[1]] for h in r.entries[key].contract.hypotheses if h.kind == "$f"
    ]
    return r(key, *floats, *args)


def _logic(r: RPN, key: str, rule: Rule) -> bytes:
    # Fill each required branch by a projection or injection discovered
    # from its complete contract. No commutativity lemma is used.
    order = tag_permutation(rule)
    pair = rule.kind == "pair_intro"
    case = _Case(r, "rvpair" if pair else "rvsum")
    ph, ps = case.ph, leaf("wps", "wff", "ps")
    op = "wa" if pair else "wo"
    original, opposite = r(op, ph, ps), r(op, ps, ph)
    fixed = original if pair else opposite
    env = dict(
        zip(rule.roles, (ps, ph, fixed) if pair else (ph, ps, fixed), strict=True)
    )
    hyps = [h for h in r.entries[key].contract.hypotheses if h.kind == "$e"]
    position = 2 if not pair else 4
    arms = [h.formula[position] for h in hyps]

    # The old slot at i must discharge the new obligation at order[i].
    def fill(i: int) -> Term:
        slot = order[i]
        component = (ph, ps)[rule.roles[:2].index(arms[slot])]
        if pair:
            want = r("wi", fixed, component)
        else:
            want = r("wi", env[arms[i]], fixed)
            if component != (ps, ph)[(ph, ps).index(env[arms[i]])]:
                raise ValueError("misaligned disjunction tag")
        if pair and component != env[arms[i]]:
            raise ValueError("misaligned pair tag")
        for k, e in r.entries.items():
            c = e.contract
            if (
                not e.proof_hash
                or len(c.hypotheses) != 2
                or c.disjoint
                or len(c.conclusion) != 10
                or any(h.kind != "$f" or h.formula[0] != "wff" for h in c.hypotheses)
            ):
                continue
            for x, y in permutations((ph, ps)):
                proof = r(k, x, y)
                if proof.formula == ("|-", *want.body):
                    return proof
        raise ValueError("missing introduction or projection rule")

    goal = _instantiate(r, key, env, fill(0), fill(1))
    if goal.formula != ("|-", *r("wi", original, opposite).body):
        raise ValueError("unexpected logical transport")
    return _emit(case, "Exchange the two branches by their inferred positions.", goal)


def _factor(r: RPN, rule: Rule) -> bytes:
    if rule.change((1, 0)) != (0, 1, 1, 0):
        raise ValueError("unsupported multiplier action")
    case = _Case(r, "rvfactor")
    p = case.ph
    a, b, t = map(_letter, "ABT")
    zero, one = r("cc0"), r("c1")

    def cn(x: Term) -> Term:
        return r("wcel", x, r("cc"))

    def nz(x: Term) -> Term:
        return r("wne", x, zero)

    tc, tn, bc, eq = map(case.assume, (cn(t), nz(t), cn(b), r.eq(r.mul(t, b), a)))
    u = r("co", one, t, r("cdiv"))
    uc, un = r("reccld", p, t, tc, tn), r("recne0d", p, t, tc, tn)
    lhs = r.mul(u, r.mul(t, b))
    assoc = r("mulassd", p, u, t, b, uc, tc, bc)
    unit = r("divcan1d", p, one, t, r("1cnd", p), tc, tn)
    first = r("oveq1d", p, r.mul(u, t), one, b, r("cmul"), unit)
    cancel = r("eqtr3d", p, r.mul(r.mul(u, t), b), lhs, r.mul(one, b), assoc, first)
    result = r("eqtrd", p, lhs, r.mul(one, b), b, cancel, r("mullidd", p, b, bc))
    change = r("oveq2d", p, r.mul(t, b), a, u, r("cmul"), eq)
    conclusion = r("eqtr3d", p, lhs, r.mul(u, a), b, change, result)
    goal = r("3jca", p, cn(u), nz(u), r.eq(r.mul(u, a), b), uc, un, conclusion)
    return _emit(
        case, "Reverse a nonzero multiplier, including the new multiplier guards.", goal
    )


def _coordinate(r: RPN, key: str, rule: Rule) -> bytes:
    if rule.change((0, 2, 1)) != (1, -1, 0, -1):
        raise ValueError("unsupported coordinate action")
    case = _Case(r, "rvbtwn1")
    a, b, c, n = map(_letter, "ABCN")
    vi, vt, vu = (leaf("v" + x, "setvar", x) for x in "itu")
    i, t, u = (r("cv", v) for v in (vi, vt, vu))
    one, zero, sub, mul = r("c1"), r("cc0"), r("cmin"), r("cmul")
    ii = r("co", zero, one, r("cicc"))
    ix = r("co", one, n, r("cfz"))
    space = r("cfv", n, r("cee"))

    def el(x: Term, y: Term) -> Term:
        return r("wcel", x, y)

    def comp(x: Term) -> Term:
        return r("co", one, x, sub)

    def value(x: Term) -> Term:
        return r("cfv", i, x)

    def btw(x: Term, y: Term) -> Term:
        return r("wbr", a, r("cop", x, y), r("cbtwn"))

    ae, be, ce = (el(z, space) for z in (a, b, c))
    p = r("w3a", ae, be, ce)
    te, ie = el(t, ii), el(i, ix)
    h = r("wa", p, te)
    q = r.eq(u, comp(t))
    k = r("wa", h, q)
    ctx = r("wa", k, ie)
    tc0 = r("adantr", h, te, q, r("simpr", p, te))
    ti = r("adantr", k, te, ie, tc0)

    def discharge(target: Term) -> Term:
        want = ("|-", *r("wi", te, target).body)
        matches: list[tuple[int, str]] = []
        for name, e in r.entries.items():
            hs = e.contract.hypotheses
            if (
                e.proof_hash
                and len(hs) == 1
                and hs[0].kind == "$f"
                and hs[0].formula[0] == "class"
                and not e.contract.disjoint
                and len(e.contract.conclusion) == len(want)
                and r(name, t).formula == want
            ):
                matches.append((e.cost.operations, name))
        if not matches:
            raise ValueError("no guard rule for the inferred action")
        return r(min(matches)[1], t)

    tc = r("syl", ctx, te, el(t, r("cc")), ti, discharge(el(t, r("cc"))))

    def component(x: Term, j: str) -> Term:
        xe = el(x, space)
        base = r("adantr", p, xe, te, r(j, ae, be, ce))
        allctx = r("adantr", k, xe, ie, r("adantr", h, xe, q, base))
        return r(
            "syl2anc",
            ctx,
            xe,
            ie,
            el(value(x), r("cc")),
            allctx,
            r("simpr", k, ie),
            r("fveecn", x, i, n),
        )

    ai, bi, ci = map(value, (a, b, c))
    bc, cc = component(b, "simp2"), component(c, "simp3")
    uc = r("adantr", k, q, ie, r("simpr", h, q))
    once = r("oveq2d", ctx, u, comp(t), one, sub, uc)
    twice = r(
        "eqtrd",
        ctx,
        comp(u),
        comp(comp(t)),
        t,
        once,
        r("nncand", ctx, one, t, r("1cnd", ctx), tc),
    )
    x, y = r.mul(comp(t), bi), r.mul(t, ci)
    xp, yp = r.mul(comp(u), ci), r.mul(u, bi)
    first = r("oveq1d", ctx, comp(u), t, ci, mul, twice)
    second = r("oveq1d", ctx, u, comp(t), bi, mul, uc)
    changed = r("oveq12d", ctx, xp, y, yp, x, r("caddc"), first, second)
    xc = r("mulcld", ctx, comp(t), bi, r("subcld", ctx, one, t, r("1cnd", ctx), tc), bc)
    yc = r("mulcld", ctx, t, ci, tc, cc)
    old, new = r.add(x, y), r.add(xp, yp)
    eq = r(
        "eqtrd", ctx, new, r.add(y, x), old, changed, r("addcomd", ctx, y, x, yc, xc)
    )
    po, pn = r.eq(ai, old), r.eq(ai, new)
    all_old, all_new = r("wral", po, vi, ix), r("wral", pn, vi, ix)
    eqv = r("ralbidva", k, pn, po, vi, ix, r("eqeq2d", ctx, new, old, ai, eq))
    good = r(
        "syl", h, te, el(comp(t), ii), r("simpr", p, te), discharge(el(comp(t), ii))
    )
    inst = r("rspcedv", h, all_new, all_old, vu, comp(t), ii, good, eqv)
    ex_old, ex_new = r("wrex", all_old, vt, ii), r("wrex", all_new, vu, ii)
    lift = r("rexlimdva", p, all_old, ex_new, vt, ii, inst)
    left, right = btw(b, c), btw(c, b)

    def expand(x: Term, y: Term, v: Term) -> Term:
        return _instantiate(
            r, key, dict(zip(rule.roles, (a, x, y, v, vi, n), strict=True))
        )

    rev = r("w3a", ae, ce, be)
    back = r(
        "sylbi",
        p,
        rev,
        r("wb", right, ex_new),
        r("3ancomb", ae, be, ce),
        expand(c, b, vu),
    )
    forward = r("sylbid", p, left, ex_old, ex_new, expand(b, c, vt), lift)
    goal = r("sylibrd", p, left, ex_new, right, forward, back)
    dv = tuple(f"{x} {z}" for x in "itu" for z in "ABCN") + ("i t u",)
    data = _emit(
        case,
        "One shared parameter is complemented before quantifying over coordinates.",
        goal,
        dv,
    )
    # Reapply this very implication with permuted arguments.
    floats = tuple(Hypothesis("$f", z.proof[0], z.formula) for z in (a, b, c, n))
    entry = replace(
        r.entries[key], contract=Contract(floats, goal.formula, frozenset())
    )
    r = RPN({**r.entries, case.label: entry})
    flip = r(
        "sylbi",
        p,
        rev,
        r("wi", right, left),
        r("3ancomb", ae, be, ce),
        r(case.label, a, c, b, n),
    )
    result = r("impbid", p, left, right, r(case.label, a, b, c, n), flip)
    return data + _emit(
        _Case(r, "rvbtwn"),
        "Endpoint exchange without a positive dimension premise.",
        result,
    )


def compile_unit(r: RPN, rules: dict[str, Rule]) -> tuple[dict[str, str], bytes]:
    picks: dict[str, str] = {}
    data = b""
    if {"rvpair", "rvsum", "rvfactor", "rvbtwn1", "rvbtwn"} & r.entries.keys():
        raise ValueError("study label collision")
    for kind in ("pair_intro", "sum_elim", "nonzero_factor", "shared_coordinate"):
        keys = [k for k, v in rules.items() if v.kind == kind]
        if len(keys) != 1:
            raise ValueError(f"need exactly one {kind} interface")
        key = picks[kind] = keys[0]
        rule = rules[key]
        if kind == "shared_coordinate":
            data += _coordinate(r, key, rule)
        elif kind == "nonzero_factor":
            data += _factor(r, rule)
        else:
            data += _logic(r, key, rule)
    return picks, data


def study(data: bytes, sha256: str | None = None) -> tuple[Row, bytes]:
    ix = CostIndex.read(data, sha256=sha256)
    rules = find((k, e.contract) for k, e in ix.entries.items() if e.proof_hash)
    labels, unit = compile_unit(RPN(ix.entries), rules)
    new = CostIndex.read(data + unit)
    keys = sorted(new.entries.keys() - ix.entries.keys())
    if keys != ["rvbtwn", "rvbtwn1", "rvfactor", "rvpair", "rvsum"] or any(
        not new.entries[k].proof_hash for k in keys
    ):
        raise ValueError("unexpected reversal study contents")
    return dict(
        schema="skfd.reverse-study.v1",
        input_sha256=ix.sha256,
        joint_sha256=new.sha256,
        unit_sha256=digest(unit).hexdigest(),
        mmverify=True,
        sources=labels,
        actions={k: rules[k].describe() for k in labels.values()},
        appended={k: new.entries[k].cost.operations for k in keys},
    ), unit
