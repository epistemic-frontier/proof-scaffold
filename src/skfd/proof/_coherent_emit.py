"""Emit exactly priced RPN and check each virtual call before final verification."""

from __future__ import annotations

from dataclasses import replace
from ._dual_rpn import Term, RPN, leaf
from ._orbit_study import _Case
from ._reversal_tautology import _read, entail
from ._coherent_graph import Bank, Menu, Use, STD, subst
from .coherent import Plan, totals
from .slice import Contract, Formula, Hypothesis
from .sync_study import _emit
from .cost import CostIndex
from .witness import Row


class Compiler:
    def __init__(self, ix: CostIndex, bank: Bank):
        self.entries = dict(ix.entries)
        self.r = RPN(self.entries)
        self.base = next(iter(self.entries.values()))
        self.bank = bank
        self.units: list[bytes] = []
        self.nodes: dict[int, tuple[str, Formula]] = {}
        self.sharing: set[int] = set()
        self.goals: dict[str, Row] = {}
        self.atoms = {s: leaf("w" + s, "wff", s) for s in STD}
        self.supports: dict[str, list[list[int]]] = {}

    def emit(self, case: _Case, proof: Term, kind: str, origin: Formula = ()) -> None:
        name = case.label
        if name in self.entries:
            raise ValueError("coherent study label collision")
        terms = [proof.formula] + [h.formula for h in case.given]
        args = tuple(s for s in STD if any(s in f for f in terms))
        floats = tuple(Hypothesis("$f", "w" + s, ("wff", s)) for s in args)
        contract = Contract(floats + tuple(case.given), proof.formula, frozenset())
        self.entries[name] = replace(self.base, contract=contract)
        self.goals[name] = dict(kind=kind, operations=len(proof.proof), origin=origin)
        self.units.append(_emit(case, "Witness transport study. " + kind + ".", proof))

    def body(self, o: Use, ps: list[Term]) -> Term:
        node = self.bank.nodes[o.key]
        atoms = {x: self.atoms[x] for x in o.args}
        mapping = {x: (y,) for x, y in zip(STD[: len(o.args)], o.args, strict=True)}
        goal = ("|-", *subst(node.key.target, mapping))
        links = [ps[i] for i in o.support]
        if tuple(h.formula for h in links) != tuple(
            ("|-", *subst(h, mapping)) for h in node.key.hypotheses
        ):
            raise ValueError("premise scope mismatch")
        old = self.nodes.get(o.key)
        if old:
            name, order = old
            answer = self.r(
                name,
                *(self.atoms[o.args[order.index(x)]] for x in STD if x in order),
                *links,
            )
            cost = node.price.call
        else:
            cost = node.price.body
            if node.rule == "given":
                answer = links[0]
            elif node.rule == "biid":
                answer = self.r(
                    "biid",
                    _read(
                        self.r, ("|-", *goal[2 : 1 + len(node.key.target) // 2]), atoms
                    ).term,
                )
            elif node.rule in ("bicomi", "bicomd"):
                answer = self.r(node.rule, *atoms.values(), *links)
            elif node.rule in ("equivalence", "existing"):
                replacement = {"w" + x: "w" + y[0] for x, y in mapping.items()}
                replacement.update(
                    {"@" + str(j): q.proof[0] for j, q in enumerate(links)}
                )
                answer = Term(goal, tuple(replacement.get(x, x) for x in node.template))
            else:
                answer = entail(self.r, atoms, links, goal, max_tokens=1024)
        if answer.formula != goal or len(answer.proof) != cost:
            raise ValueError(
                f"RPN replay price/statement mismatch {node.rule}: predicted {cost}, got {len(answer.proof)}"
            )
        return answer

    def prepare(self, plans: list[Plan], share: bool, prefix: str) -> None:
        self.nodes.clear()
        self.sharing.clear()
        if not share:
            return
        _, uses = totals(plans)
        for i, n in sorted(uses.items()):
            node = self.bank.nodes[i]
            key = node.key
            if node.price.cost(n) >= n * node.price.body:
                continue
            self.sharing.add(i)
            if not key.law:
                name = f"{prefix}a{i}"
                case = _Case(self.r, name)
                hs = [case.hyp(*h) for h in key.hypotheses]
                args = STD[: key.arity]
                proof = self.body(Use(i, args, tuple(range(len(hs)))), hs)
                self.emit(case, proof, "Shared premise lemma")
                self.nodes[i] = (name, args)

    def root(self, o: Use, name: str, kind: str) -> None:
        if not self.bank.nodes[o.key].key.law or o.support:
            raise ValueError("expected an unconditional root")
        self.emit(_Case(self.r, name), self.body(o, []), kind)
        if o.key in self.sharing:
            self.nodes.setdefault(o.key, (name, o.args))

    def compile(self, z: Menu, p: Plan, prefix: str) -> None:
        t = z.task
        lift = z.lifts[p.choice]
        if not t.space.check(lift.masks):
            raise ValueError("incoherent transport")
        for g in z.moves:
            case = _Case(self.r, prefix + "m" + str(g))
            ps = [case.hyp(*h) for h in t.hyp]
            sub = t.mapping(g, lift.masks[g])
            vals = [_read(self.r, ("|-", *sub[x]), self.atoms).term for x in t.names]
            _, uses = z.move(g, lift.masks[g])
            proofs = [self.body(o, ps) for o in uses]
            term = self.r(t.label, *vals, *proofs)
            if term.formula != ("|-", *subst(t.conclusion, sub)):
                raise ValueError("unexpected mirror")
            self.supports[case.label] = [[i + 1 for i in o.support] for o in uses]
            self.emit(case, term, "Transported rule", (t.label,))
            for h in z.moves:
                o = z.law(g, h, lift.masks)
                self.root(o, f"{prefix}g{g}h{h}", "Composition on every assignment")
