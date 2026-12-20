"""Finite joint optimization of witness lifts, syntax, support and proof sharing."""

from __future__ import annotations

from dataclasses import asdict
from hashlib import sha256 as digest
from itertools import product
from math import prod
from typing import cast

from ._coherent_graph import Task, Use
from ._coherent_emit import Compiler
from ._design_cuts import Forest, Invoice
from ._design_emit import Emit
from ._design_menu import Design, Job, Recipes, job
from ._design_patterns import Policy, policies
from ._dual_rpn import RPN
from .coherent_study import _extra, frame
from .cost import CostIndex
from .witness import Row, Perm


def _describe(p: Design) -> Row:
    return dict(
        lift=p.index,
        terms=p.terms,
        direct=p.direct,
        incidences=p.burden,
        links=[x.key for x in p.links],
        laws=[x.key for x in p.laws],
        support=[sorted(i + 1 for i in x.support) for x in p.links],
    )


def _blocks(jobs: list[Job], fixed: Perm, options: list[Policy]) -> list[Perm]:
    """After fixing a policy its definitions are paid only by the final block.

    Alias uses then cost a fixed number of tokens. Two blocks can intersect
    at a leaf only when its body is no dearer than every possible call.
    """
    solver = options[0].cuts
    generators = set().union(*(o.forced for o in options))
    simple = {
        i for i, p in enumerate(solver.parts) if not p.children and p.private <= p.call
    } - generators
    sites = [{o.key for p in z.plans for o in p.links + p.laws} for z in jobs]
    sites.append(set(fixed) | generators)
    groups: list[tuple[set[int], set[int]]] = []
    for i, site in enumerate(sites):
        reach = set().union(*(solver.reach[k] for k in site)) - simple
        block = {i}
        for a, b in groups.copy():
            if reach & b:
                groups.remove((a, b))
                reach.update(b)
                block.update(a)
        groups.append((block, reach))
    return [tuple(sorted(a)) for a, _ in groups]


def _select(
    jobs: list[Job], extras: tuple[Use, ...], options: list[Policy], weight: int
) -> tuple[int, Perm, int, Invoice, Row]:
    total = prod(len(j.plans) for j in jobs)
    fixed = tuple(x.key for x in extras)
    blocks = _blocks(jobs, fixed, options)
    sizes = [len(j.plans) for j in jobs] + [1]
    solves = sum(prod(sizes[k] for k in block) for block in blocks) * len(options)
    if solves > 2000000:
        raise ValueError("joint design budget exceeded")
    branches = 0
    minima = []
    ties = []
    runners = []
    vectors = []
    for choice in options:
        best = 0
        gap: int | None = None
        count = 1
        vector = [0] * len(jobs)
        for block in blocks:
            indices = [j for j in block if j < len(jobs)]
            force = choice.forced if len(jobs) in block else frozenset()
            local: dict[int, int] = {}
            winners: dict[int, Perm] = {}
            for values in product(*(range(sizes[j]) for j in indices)):
                chosen = [
                    jobs[j].plans[i] for j, i in zip(indices, values, strict=True)
                ]
                direct = sum(p.direct + weight * p.burden for p in chosen)
                required = (fixed if len(jobs) in block else ()) + tuple(
                    o.key for p in chosen for o in p.laws
                )
                roots = frozenset(required)
                items = required + tuple(o.key for p in chosen for o in p.links)
                inv = choice.cuts.solve(
                    items + tuple(force - roots), roots | force, force=force
                )
                branches += inv.branches
                value = direct + inv.cost
                local[value] = local.get(value, 0) + 1
                winners.setdefault(value, values)
            low = min(local)
            if len(local) > 1:
                g = min(k - low for k in local if k > low)
                gap = g if gap is None else min(gap, g)
            best += low
            count *= local[low]
            for j, v in zip(indices, winners[low], strict=True):
                vector[j] = v
        minima.append(best)
        if gap is not None:
            runners.append(best + gap)
        ties.append(count)
        vectors.append(tuple(vector))
    best = min(minima)
    index = minima.index(best)
    picks = vectors[index]
    policy = options[index]
    chosen = [z.plans[i] for z, i in zip(jobs, picks, strict=True)]
    required = fixed + tuple(o.key for p in chosen for o in p.laws)
    roots = frozenset(required)
    items = required + tuple(o.key for p in chosen for o in p.links)
    force = policy.forced
    inv = policy.cuts.solve(items + tuple(force - roots), roots | force, force=force)
    if inv.cost + sum(p.direct + weight * p.burden for p in chosen) != best:
        raise ValueError("independent blocks did not recombine")
    return (
        best,
        picks,
        index,
        inv,
        dict(
            menus=total,
            policies=len(options),
            evaluated=total * len(options),
            components=blocks,
            solves=solves,
            branches=branches,
            minima=minima,
            tied_rows=sum(ties[i] for i, v in enumerate(minima) if v == best),
            next_evaluated_cost=min(
                (x for x in minima + runners if x > best), default=None
            ),
        ),
    )


def study(
    data: bytes,
    sources: tuple[str, ...],
    *,
    sha256: str | None = None,
    forms: str = "all",
    supports: str = "all",
    cuts: str = "nested",
    also_prove: tuple[str, ...] = (),
    pin: tuple[str, ...] = (),
    case_limit: int = 3000,
    premise_cost: int = 0,
    certificate: bool = False,
    action: bool = False,
) -> tuple[Row, bytes]:
    if not 1 <= len(sources) <= 12 or len(set(sources)) != len(sources):
        raise ValueError("expected 1..12 distinct proved source rules")
    if (
        forms not in ("fixed", "all")
        or supports not in ("first", "all")
        or cuts not in ("roots", "nested", "patterns")
    ):
        raise ValueError("invalid design study mode")
    if case_limit <= 0 or premise_cost < 0:
        raise ValueError("invalid case limit or premise cost")
    pins: dict[str, int] = {}
    for item in pin:
        name, _, ordinal = item.partition("=")
        if name not in sources or name in pins or not ordinal.isdecimal():
            raise ValueError("expected one source=lift per pinned rule")
        pins[name] = int(ordinal)
    ix = CostIndex.read(data, sha256=sha256)
    b = Recipes(RPN(ix.entries))
    c = Compiler(ix, b)
    f = Forest(c, cuts != "roots")
    jobs = []
    for label in sources:
        if label not in ix.entries or not ix.entries[label].proof_hash:
            raise ValueError("expected a proved source rule")
        t = Task.read(label, ix.entries[label].contract)
        jobs.append(
            job(
                t,
                f,
                pin=pins.get(label),
                limit=case_limit,
                all_forms=forms == "all",
                all_supports=supports == "all",
                action=action,
            )
        )
    extras = tuple(f.reference(o) for o in _extra(b, also_prove))
    options = policies(f, cuts == "patterns")
    cost, picks, index, invoice, search = _select(jobs, extras, options, premise_cost)
    if any(z.stats["skipped"] for z in jobs) and cost > case_limit:
        raise ValueError("incumbent does not certify case pruning; raise --case-limit")
    policy = options[index]
    emitter = Emit(f, policy.aliases)
    emitter.build(jobs, picks, extras, invoice)
    unit = b"\n" + b"".join(c.units)
    check = CostIndex.read(data + unit)
    delta = check.operations - ix.operations
    incidences = sum(len(h) for hs in c.supports.values() for h in hs)
    if delta + premise_cost * incidences != cost or set(check.entries) - set(
        ix.entries
    ) != set(c.goals):
        raise ValueError("verified graph and forecast disagree")
    for label, row in c.goals.items():
        entry = check.entries[label]
        if not entry.proof_hash or entry.cost.operations != row["operations"]:
            raise ValueError("unverified study body")
    selected = []
    for z, i in zip(jobs, picks, strict=True):
        plan = z.plans[i]
        v = z.lifts[plan.index]
        selected.append(
            dict(
                **_describe(plan),
                label=z.task.label,
                chosen=i,
                frame=frame(z.task, v),
                masks=v.masks,
                public=z.task.public,
                hidden=z.task.hidden,
                group=z.task.space.group,
            )
        )
    search["before_pruning"] = prod(cast(int, z.stats["with_supports"]) for z in jobs)
    report: Row = dict(
        version=1,
        input_sha256=ix.sha256,
        unit_sha256=digest(unit).hexdigest(),
        joint_sha256=check.sha256,
        mmverify=True,
        extra=also_prove,
        settings=dict(
            forms=forms,
            supports=supports,
            cuts=cuts,
            pins=pins,
            case_limit=case_limit,
            premise_cost=premise_cost,
            action=action,
        ),
        jobs=[z.stats for z in jobs],
        selected=selected,
        search=search,
        policy=index,
        patterns=sorted(policy.forced),
        delta=delta,
        cost=cost,
        incidences=incidences,
        supports=c.supports,
        required=len(c.goals) - sum(s.startswith("jdlemma") for s in c.goals),
        proofs=c.goals,
        lemmas={
            k: dict(
                label=v[0],
                calls=emitter.uses[k],
                statement=f.nodes[k].key.target,
                hypotheses=f.nodes[k].key.hypotheses,
            )
            for k, v in emitter.labels.items()
        },
    )
    if certificate:
        report["certificate"] = dict(
            parts=[
                dict(
                    **asdict(o.part()),
                    target=o.key.target,
                    inputs=o.key.hypotheses,
                    template=o.template,
                )
                for o in f.nodes
            ],
            policies=[
                dict(
                    force=sorted(o.forced),
                    aliases={k: asdict(a) for k, a in o.aliases.items()},
                )
                for o in options
            ],
            menus=[[_describe(p) for p in z.plans] for z in jobs],
            extras=[o.key for o in extras],
            picks=picks,
            cuts=invoice.cuts,
        )
    return report, unit
