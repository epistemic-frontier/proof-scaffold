"""Bind semantic lift, per-element terms, minimal supports and named proof roots."""

from __future__ import annotations
from dataclasses import dataclass, replace
from itertools import product
from math import prod

from ._coherent_graph import Bank, Task, Use, subst, size
from ._design_forms import (
    forms,
    mapping,
    law,
    supports,
    guarded_variants,
    support_bridge,
)
from ._design_cuts import Forest
from .coherent import Lift
from .witness import Perm, Row
from .slice import Formula


class Recipes(Bank):
    """Additional templates match typed formulas without source-label tests."""

    def use(
        self, hyp: tuple[Formula, ...], support: Perm, target: Formula, law: bool
    ) -> Use:
        head = len(self.nodes)
        o = super().use(hyp, support, target, law)
        if self.r and o.key == head and not law:
            node = self.nodes[o.key]
            alt = guarded_variants(self.r, node.key) or support_bridge(self.r, node.key)
            if alt and len(alt) < node.price.body:
                self.nodes[o.key] = replace(
                    node,
                    rule="equivalence",
                    price=replace(node.price, body=len(alt)),
                    template=alt,
                )
        return o


@dataclass(frozen=True)
class Design:
    index: int
    terms: tuple[Formula, ...]
    links: tuple[Use, ...]
    laws: tuple[Use, ...]
    direct: int
    burden: int


@dataclass(frozen=True)
class Job:
    task: Task
    lifts: tuple[Lift, ...]
    plans: tuple[Design, ...]
    stats: Row


def job(
    t: Task,
    forest: Forest,
    *,
    pin: int | None,
    limit: int,
    all_forms: bool,
    all_supports: bool,
    action: bool = False,
) -> Job:
    bank = forest.c.bank
    lifts = t.space.enumerate()
    moves = range(1, len(t.space.group))
    pick = [
        (i, v)
        for i, v in enumerate(lifts)
        if (pin is None or pin == i) and (action or v.coordinates is not None)
    ]
    if not pick:
        raise ValueError("no admissible lift for this pin and domain")
    designs: list[Design] = []
    total = sets = selected = unique = ambiguous = 0
    by_move: dict[tuple[int, Formula], tuple[tuple[Use, ...], ...]] = {}
    by_product: dict[tuple[int, int, Formula, Formula, Formula], Use] = {}

    def options(g: int, f: Formula) -> tuple[tuple[Use, ...], ...]:
        nonlocal ambiguous, unique
        if (g, f) not in by_move:
            m = mapping(t, g, f)
            bag = []
            for h in t.hyp:
                a = subst(h, m)
                supp = supports(t, a)
                unique += 1
                ambiguous += int(len(supp) > 1)
                bag.append(
                    tuple(
                        bank.use(t.hyp, s, a, False)
                        for s in (supp if all_supports else supp[:1])
                    )
                )
            by_move[g, f] = tuple(bag)
        return by_move[g, f]

    def comparison(fs: tuple[Formula, ...], g: int, h: int) -> Use:
        index = g, h, fs[g], fs[h], fs[t.space.table[g][h]]
        if index not in by_product:
            by_product[index] = bank.use((), (), law(t, fs, g, h), True)
        return by_product[index]

    def available(u: Use) -> bool:
        node = bank.nodes[u.key]
        return node.rule != "cases" or node.price.body <= limit

    for index, v in pick:
        terms = [forms(t.public, t.hidden, v.masks[g]) for g in moves]
        if not all_forms:
            terms = [x[:1] for x in terms]
        sets += prod(map(len, terms))
        if sets > 50000:
            raise ValueError("term product budget exceeded")
        for fs in product(((t.hidden,),), *terms):
            choices = [opts for g in moves for opts in options(g, fs[g])]
            total += prod(map(len, choices))
            usable = [tuple(u for u in row if available(u)) for row in choices]
            if not all(usable):
                continue
            identities = tuple(comparison(fs, g, h) for g in moves for h in moves)
            if not all(available(o) for o in identities):
                continue
            refs = tuple(forest.reference(o) for o in identities)
            direct = sum(1 + len(t.public) + size(fs[g]) for g in moves)
            selected += 1
            for inputs in product(*usable):
                if len(designs) >= 50000:
                    raise ValueError("support product budget exceeded")
                designs.append(
                    Design(
                        index,
                        fs,
                        tuple(forest.reference(o) for o in inputs),
                        refs,
                        direct,
                        sum(len(o.support) for o in inputs),
                    )
                )
    if not designs:
        raise ValueError("no design within the atomic case bound")
    stats: Row = dict(
        label=t.label,
        eligible=len(pick),
        terms=sets,
        with_supports=total,
        distinct_slots=unique,
        ambiguous=ambiguous,
        term_survivors=selected,
        survivors=len(designs),
        skipped=total - len(designs),
    )
    return Job(t, lifts, tuple(designs), stats)
