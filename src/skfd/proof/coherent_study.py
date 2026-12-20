"""Verified finite group actions with exact joint pricing for a fixed proof grammar."""

from __future__ import annotations

from dataclasses import asdict, replace
from hashlib import sha256 as digest
from math import prod
from ._coherent_emit import Compiler
from ._coherent_graph import Bank, Menu, Task, STD, Use, encode, size
from ._dual_rpn import RPN
from .coherent import Lift, Plan, Price, Space, at, optimize, price, totals
from .cost import CostIndex
from .premise_reversal import _parse
from .slice import Contract
from .witness import Row, Perm


def _counts(lifts: tuple[Lift, ...]) -> dict[str, int]:
    return dict(
        action=len(lifts),
        admissible=sum(v.legal_coordinates for v in lifts),
        coordinates=sum(v.coordinates is not None for v in lifts),
    )


def hint(label: str, c: Contract) -> Row | None:
    """Bounded discovery, without proof prices or proof claims."""
    try:
        t = Task.read(label, c)
        if len(t.space.group) < 3:
            return None
        lifts = t.space.enumerate(4096)
    except ValueError:
        return None
    from ._design_forms import forms, mapping, supports
    from ._coherent_graph import subst

    # Syntax and support alternatives are independent of the proof compiler.
    variants = ambiguous = 0
    try:
        for g in range(1, len(t.space.group)):
            for mask in {v.masks[g] for v in lifts if v.coordinates is not None}:
                terms = forms(t.public, t.hidden, mask)
                variants += len(terms) - 1
                sub = mapping(t, g, terms[0])
                ambiguous += sum(len(supports(t, subst(h, sub))) > 1 for h in t.hyp)
        design: Row = dict(
            extra_expressions=variants,
            nonunique_supports=ambiguous,
            study="proof-cost design-study",
        )
    except ValueError:
        design = dict(status="unsupported")
    return dict(
        joint_design=design,
        public=t.public,
        hidden=t.hidden,
        group=t.space.group,
        counts=_counts(lifts),
        replay_required=True,
    )


def _obstruction(s: Space, masks: Perm) -> Row | None:
    for i, f in sorted(enumerate(s.fibers), key=lambda kv: not kv[1]):
        for g, p in enumerate(s.points):
            if i == p[i] and at(masks[g], i):
                return dict(point=i, element=g, fiber=f)
    return None


def _greedy(z: Menu, plans: list[Plan], prices: list[Price]) -> Row:
    """Optimize each movement and its inverse check alone, then test all products."""
    s = z.task.space
    masks = [0]
    local = []
    for g in z.moves:

        def single(p: Plan) -> tuple[int, int]:
            row = z.lifts[p.choice].masks
            d, links = z.move(g, row[g])
            obs = (*links, z.law(g, g, row))
            return price([Plan(0, d, tuple((o.key, 1) for o in obs))], prices), row[g]

        amount, m = min(single(p) for p in plans)
        masks.append(m)
        local.append(amount)
    bad = []
    for g in z.moves:
        for h in z.moves:
            points = [
                i
                for i, j in enumerate(s.points[h])
                if at(masks[s.table[g][h]], i) ^ at(masks[g], j) ^ at(masks[h], i)
            ]
            if points:
                bad.append(
                    dict(
                        g=g,
                        h=h,
                        points=points,
                        admissible=[i for i in points if s.fibers[i]],
                    )
                )
    return dict(
        masks=masks,
        individual_prices=local,
        defects=bad,
        coherent=s.check(tuple(masks)),
    )


def frame(t: Task, v: Lift) -> Row | None:
    """Choose a readable invariant bit after optimization. Gauge changes cost no RPN here."""
    if not v.legal_coordinates:
        return None
    s = t.space
    ambient = v.coordinates is not None
    label = 0
    shifts = [0]
    for orbit in s.orbits:
        i = orbit[0]
        if not ambient and s.fibers[i] == 0:
            continue
        for m, p in zip(v.masks, s.points, strict=True):
            label |= at(m, i) << p[i]
        if i != 0:  # choose the common sign at the all-zero point
            flip = sum(1 << x for x in orbit)
            shifts += [x | flip for x in shifts]

    def rank(m: int) -> tuple[int, tuple[str, ...]]:
        term = encode(t.public, t.hidden, m)
        return size(term), term

    mask = min((label ^ x for x in shifts), key=rank)
    for m, perm in zip(v.masks, s.points, strict=True):
        for i, j in enumerate(perm):
            if (ambient or s.fibers[i]) and at(mask, i) ^ at(mask, j) != at(m, i):
                raise ValueError("invalid invariant witness bit")
    return dict(
        domain="ambient" if ambient else "admissible",
        mask=mask,
        invariant_bit=encode(t.public, t.hidden, mask),
    )


def _chosen(z: Menu, p: Plan, plans: list[Plan], prices: list[Price]) -> Row:
    v = z.lifts[p.choice]
    t = z.task
    s = t.space
    if v.coordinates is not None and any(
        at(m, i) != at(v.coordinates, i) ^ at(v.coordinates, j)
        for m, pm in zip(v.masks, s.points, strict=True)
        for i, j in enumerate(pm)
    ):
        raise ValueError("coordinate certificate mismatch")
    return dict(
        label=t.label,
        public=t.public,
        hidden=t.hidden,
        premises=t.hyp,
        conclusion=t.conclusion,
        group=s.group,
        table=s.table,
        fibers=s.fibers,
        orbits=s.orbits,
        counts=_counts(z.lifts),
        choice=p.choice,
        masks=v.masks,
        coordinates=v.coordinates,
        frame=frame(t, v),
        admissible=v.legal_coordinates,
        obstruction=_obstruction(s, v.masks),
        terms=[encode(t.public, t.hidden, m, t.factor) for m in v.masks],
        single_price=price([p], prices),
        greedy=_greedy(z, plans, prices),
    )


def _extra(bank: Bank, formulas: tuple[str, ...]) -> list[Use]:
    if len(formulas) > 16:
        raise ValueError("at most 16 extra roots")
    result = []
    bits = (1 << 32) - 1
    atoms = {x: sum(1 << i for i in range(32) if at(i, k)) for k, x in enumerate(STD)}
    for formula in formulas:
        f = tuple(formula.split())
        if _parse(("|-", *f), atoms, bits)[0] != bits:
            raise ValueError("extra root must be an unconditional tautology")
        result.append(bank.use((), (), f, True))
    return result


def _eligible(mode: str, v: Lift) -> bool:
    return mode == "action" or (
        v.legal_coordinates if mode == "admissible" else v.coordinates is not None
    )


def study(
    data: bytes,
    sources: tuple[str, ...],
    *,
    sha256: str | None = None,
    mode: str = "coordinates",
    encoding: str = "rules",
    sharing: str = "dag",
    also_prove: tuple[str, ...] = (),
    certificate: bool = False,
    premise_cost: int = 0,
) -> tuple[Row, bytes]:
    if (
        mode not in ("action", "coordinates", "admissible")
        or encoding not in ("polynomial", "factored", "rules")
        or sharing not in ("dag", "separate", "inline", "local-then-share")
    ):
        raise ValueError("invalid study policy")
    if not 1 <= len(sources) <= 12 or len(set(sources)) != len(sources):
        raise ValueError("expected 1..12 distinct source rules")
    ix = CostIndex.read(data, sha256=sha256)
    bank = Bank(RPN(ix.entries) if encoding == "rules" else None)
    menus = []
    for k in sources:
        if k not in ix.entries or not ix.entries[k].proof_hash:
            raise ValueError(f"expected proved rule {k}")
        t = Task.read(k, ix.entries[k].contract)
        menus.append(
            Menu(
                replace(t, factor=encoding != "polynomial"),
                bank,
                premise_cost=premise_cost,
            )
        )
    extra = _extra(bank, also_prove)
    groups = [[p for p in z.plans if _eligible(mode, z.lifts[p.choice])] for z in menus]
    groups.extend([Plan(0, 0, ((o.key, 1),))] for o in extra)
    prices = bank.prices()
    optimum = optimize(groups, prices)
    joint = [
        next(p for p in g if p.choice == i)
        for g, i in zip(groups, optimum.picks, strict=True)
    ]

    def local(share: bool) -> list[Plan]:
        return [
            min(g, key=lambda p: (price([p], prices, share=share), p.choice))
            for g in groups
        ]

    inline, separate = local(False), local(True)
    expected = dict(
        inline=price(inline, prices, share=False),
        separate=sum(price([p], prices) for p in separate),
        dag=optimum.cost,
    )
    selected = (
        joint if sharing == "dag" else inline if sharing == "inline" else separate
    )
    shared = sharing in ("dag", "local-then-share")
    forecast = (
        price(selected, prices) if sharing == "local-then-share" else expected[sharing]
    )
    d, uses = totals(selected)
    compiler = Compiler(ix, bank)
    if shared:
        compiler.prepare(selected, True, "cwg")
    for j, p in enumerate(selected):
        if not shared:
            compiler.prepare([p], sharing == "separate", f"cwl{j}")
        if j < len(menus):
            compiler.compile(menus[j], p, f"cwg{j}")
        else:
            compiler.root(
                extra[j - len(menus)],
                f"cwgx{j-len(menus)}",
                "Independent requested identity",
            )
    unit = b"\n" + b"".join(compiler.units)
    check = CostIndex.read(data + unit)
    delta = check.operations - ix.operations
    incidences = sum(
        len(support) for row in compiler.supports.values() for support in row
    )
    charge = incidences * premise_cost
    if delta + charge != forecast or set(check.entries) - set(ix.entries) != set(
        compiler.goals
    ):
        raise ValueError("cost or label mismatch after verification")
    for name, rec in compiler.goals.items():
        if (
            rec["operations"] != check.entries[name].cost.operations
            or not check.entries[name].proof_hash
        ):
            raise ValueError("unverified study body")

    def ids(options: list[Plan]) -> list[int]:
        return [p.choice for p in options]

    report: Row = dict(
        schema="skfd.coherent.v1",
        mode=mode,
        encoding=encoding,
        sharing=sharing,
        input_sha256=ix.sha256,
        unit_sha256=digest(unit).hexdigest(),
        joint_sha256=check.sha256,
        mmverify=True,
        baseline=ix.operations,
        total=check.operations,
        delta=delta,
        extra=also_prove,
        required=sum(len(z.moves) * (len(z.moves) + 1) for z in menus) + len(extra),
        jobs=[_chosen(z, selected[j], groups[j], prices) for j, z in enumerate(menus)],
        families=list(map(len, groups)),
        combinations=prod(map(len, groups)),
        dag=asdict(optimum),
        optimal_prices=expected,
        inline_choices=ids(inline),
        separate_choices=ids(separate),
        separate_then_share=price(separate, prices),
        selected=ids(selected),
        selected_direct=d,
        inline_same_choices=price(selected, prices, share=False),
        separate_same_choices=sum(price([p], prices) for p in selected),
        nodes=len(bank.nodes),
        selected_nodes={
            str(i): dict(
                uses=n,
                rule=bank.nodes[i].rule,
                via=bank.nodes[i].template[-1]
                if bank.nodes[i].rule == "existing"
                else None,
                **asdict(prices[i]),
            )
            for i, n in uses.items()
        },
        proofs=compiler.goals,
        supports=compiler.supports,
    )
    if premise_cost:
        report["weighted"] = dict(
            per_incidence=premise_cost,
            incidences=incidences,
            charge=charge,
            objective=forecast,
        )
    if certificate:
        report["menu"] = dict(
            prices=[(a.body, a.call, int(a.root)) for a in prices],
            groups=[[(p.choice, p.direct, p.uses) for p in g] for g in groups],
            masks=[[v.masks for v in z.lifts] for z in menus],
            rules=[n.rule for n in bank.nodes],
        )
    return report, unit
