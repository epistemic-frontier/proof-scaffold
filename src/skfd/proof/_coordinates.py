"""Find local witness alternatives in checked, ordinary Metamath proof trees."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from itertools import product

from ._extraction import Layout, Skip
from .cost import CostIndex
from .slice import Formula, Pair


def _subst(form: Formula, values: Mapping[str, Formula]) -> Formula:
    return tuple(y for x in form for y in values.get(x, (x,)))


@dataclass(eq=False, slots=True)
class Term:
    label: str
    children: tuple[Term, ...]
    formula: Formula
    variables: tuple[str, ...]
    essentials: tuple[str, ...]
    dv: frozenset[Pair]
    size: int
    available: int

    def steps(self) -> Iterator[str]:
        todo: list[Term | str] = [self]
        while todo:
            item = todo.pop()
            if isinstance(item, str):
                yield item
            else:
                todo.append(item.label)
                todo.extend(reversed(item.children))


@dataclass(frozen=True)
class Alternative:
    tree: Term
    evidence: dict[str, object]


class Terms:
    """One request's term table. Never move a local floating declaration."""

    def __init__(self, index: CostIndex, layout: Layout):
        self.entries = index.entries
        self.layout = layout
        self.floats = {h.formula[1]: h for _, h in layout.globals}
        self.leaves = {h.label: h for _, h in layout.globals}
        self.positions = {h.label: i for i, h in layout.globals}
        self.interned: dict[tuple[str, tuple[Term, ...]], Term] = {}
        self.stats: Counter[str] = Counter()

    def _make(self, name: str, children: tuple[Term, ...]) -> Term:
        key = name, children
        if key in self.interned:
            return self.interned[key]
        if name not in self.entries:
            if name not in self.leaves:
                raise Skip("local dummy")
            h = self.leaves[name]
            variables = tuple(dict.fromkeys(x for x in h.formula if x in self.floats))
            node = Term(
                name,
                (),
                h.formula,
                variables,
                (name,) if h.kind == "$e" else (),
                frozenset(),
                1,
                max(
                    (self.positions[self.floats[x].label] for x in variables), default=0
                ),
            )
        else:
            frame = self.entries[name].contract
            args = list(zip(frame.hypotheses, children, strict=True))
            values = {h.formula[1]: t.formula[1:] for h, t in args if h.kind == "$f"}
            for h, t in args:
                if (h.kind == "$f" and h.formula[0] != t.formula[0]) or (
                    h.kind == "$e" and _subst(h.formula, values) != t.formula
                ):
                    raise ValueError(f"mismatched ordered premise for {name}")
            dv = {pair for t in children for pair in t.dv}
            for x, y in frame.disjoint:
                for a, b in product(
                    self.floats.keys() & values[x], self.floats.keys() & values[y]
                ):
                    if a == b:
                        raise Skip("disjoint collision")
                    dv.add((min(a, b), max(a, b)))
            node = Term(
                name,
                children,
                _subst(frame.conclusion, values),
                tuple(dict.fromkeys(v for t in children for v in t.variables)),
                tuple(dict.fromkeys(e for t in children for e in t.essentials)),
                frozenset(dv),
                1 + sum(t.size for t in children),
                max([self.layout.defined[name], *(t.available for t in children)]),
            )
        self.interned[key] = node
        return node

    def decode(self, label: str, steps: list[str]) -> list[Term]:
        frame = self.entries[label].contract
        for h in frame.hypotheses:
            if h.kind == "$f" and h != self.floats.get(h.formula[1]):
                raise Skip("local floating hypothesis")
            self.leaves[h.label] = h
        stack: list[Term] = []
        ordered: dict[Term, None] = {}
        for step in steps:
            n = (
                len(self.entries[step].contract.hypotheses)
                if step in self.entries
                else 0
            )
            start = len(stack) - n
            t = self._make(step, tuple(stack[start:]))
            del stack[start:]
            ordered[t] = None
            stack.append(t)
        (root,) = stack
        if root.formula != frame.conclusion or root.size != len(steps):
            raise ValueError(f"bad replay of {label}")
        return list(ordered)

    def alternatives(self, nodes: list[Term]) -> Iterator[Alternative]:
        """One slot at a time. Repeated occurrences must match the same term."""
        best: dict[Formula, Term] = {}
        for t in sorted(nodes, key=lambda t: t.size):
            best.setdefault(t.formula, t)
        supports = [f for f in best if f[0] == "|-"]
        root = nodes[-1]
        for node in nodes:
            if not node.children or node.formula[0] != "|-":
                continue
            frame = self.entries[node.label].contract
            args = list(zip(frame.hypotheses, node.children, strict=True))
            essentials = [h for h, _ in args if h.kind == "$e"]
            for slot, old in args:
                if slot.kind != "$f":
                    continue
                ty, var = slot.formula
                anchor = next((h for h in essentials if var in h.formula), None)
                if anchor is None or var in frame.conclusion:
                    continue
                self.stats["hidden_slots"] += 1
                # The anchor determines the replacement length. Never treat
                # a variable occurring in another substitution as a hole.
                fixed = {
                    h.formula[1]: t.formula[1:]
                    for h, t in args
                    if h.kind == "$f" and h != slot
                }
                pattern = anchor.formula
                offset = len(_subst(pattern[: pattern.index(var)], fixed))
                width = len(_subst(pattern, {**fixed, var: ()}))
                for f in supports:
                    length, rem = divmod(len(f) - width, pattern.count(var))
                    if rem or length < 0:
                        continue
                    value = f[offset : offset + length]
                    term = best.get((ty, *value))
                    if term is None or value == old.formula[1:]:
                        continue
                    subst = {**fixed, var: value}
                    if _subst(pattern, subst) != f:
                        continue
                    self.stats["typed_matches"] += 1
                    required = [_subst(h.formula, subst) for h in essentials]
                    if any(q not in best for q in required):
                        continue
                    self.stats["supported"] += 1
                    proofs = iter(best[q] for q in required)
                    children = tuple(
                        next(proofs) if h.kind == "$e" else term if h == slot else t
                        for h, t in args
                    )
                    try:
                        trial = self._make(node.label, children)
                    except Skip:
                        self.stats["dv_rejections"] += 1
                        continue
                    if not trial.dv <= root.dv:
                        self.stats["dv_rejections"] += 1
                        continue
                    if trial.formula != node.formula:
                        raise ValueError("coordinate changed conclusion")
                    if trial.size >= node.size:
                        continue
                    # Replace all occurrences of this identical application.
                    changed = {node: trial}
                    for parent in nodes:
                        if parent is not node and any(
                            t in changed for t in parent.children
                        ):
                            changed[parent] = self._make(
                                parent.label,
                                tuple(changed.get(t, t) for t in parent.children),
                            )
                    yield Alternative(
                        changed[root],
                        dict(
                            rule=node.label,
                            variable=var,
                            before=" ".join(old.formula),
                            after=" ".join(term.formula),
                            conclusion=" ".join(node.formula),
                            premises=[
                                dict(
                                    label=h.label,
                                    formula=" ".join(q),
                                    proof=list(best[q].steps()),
                                )
                                for h, q in zip(essentials, required, strict=True)
                            ],
                        ),
                    )
