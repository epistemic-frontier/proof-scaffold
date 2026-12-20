"""Emit a selected decomposition, checking each demanded statement and its expansion."""

from __future__ import annotations

from ._coherent_graph import Use, STD, subst
from ._design_cuts import Forest, Invoice, rename, translate
from ._design_menu import Job
from ._design_patterns import Call
from ._design_forms import mapping, law
from ._dual_rpn import Term
from ._orbit_study import _Case
from ._reversal_tautology import _read
from .slice import Formula
from .witness import Perm


class Emit:
    def __init__(self, f: Forest, aliases: dict[int, Call] | None = None):
        self.aliases = aliases or {}
        self.f = f
        self.c = f.c
        self.labels: dict[int, tuple[str, Formula]] = {}
        self.uses: dict[int, int] = {}
        self.input_order: dict[int, Perm] = {}

    def register(self, label: str, ref: Use) -> None:
        """A pre-existing donor can declare its inputs in a different order."""
        n = len(self.f.nodes[ref.key].key.hypotheses)
        if sorted(ref.support) != list(range(n)) or ref.key in self.labels:
            raise ValueError("invalid donor inputs")
        self.input_order[ref.key] = tuple(ref.support.index(i) for i in range(n))
        self.labels[ref.key] = label, ref.args

    def _draw(self, o: Use, hs: list[Term], *, body: bool = False) -> Term:
        d = self.f.nodes[o.key]
        names = tuple((x,) for x in o.args)
        remap = dict(zip(STD, names, strict=False))
        hypotheses = [hs[i] for i in o.support]
        if tuple(h.body for h in hypotheses) != tuple(
            subst(q, remap) for q in d.key.hypotheses
        ):
            raise ValueError("ordered support changed")
        result = ("|-", *subst(d.key.target, remap))
        if o.key in self.labels and not body:
            name, order = self.labels[o.key]
            term = self.c.r(
                name,
                *(self.c.atoms[o.args[order.index(x)]] for x in STD if x in order),
                *(hypotheses[i] for i in self.input_order[o.key]),
            )
            if term.formula != result or len(term.proof) != d.part().call:
                raise ValueError("wrong lemma instantiation")
            self.uses[o.key] = self.uses.get(o.key, 0) + 1
            return term
        if o.key in self.aliases:
            spec = self.aliases[o.key]
            name, order = self.labels[spec.key]
            args = [
                _read(
                    self.c.r,
                    ("|-", *subst(spec.args[order.index(x)], remap)),
                    self.c.atoms,
                ).term
                for x in STD
                if x in order
            ]
            term = self.c.r(name, *args)
            if term.formula != result or len(term.proof) != spec.size:
                raise ValueError("wrong specialization")
            self.uses[spec.key] = self.uses.get(spec.key, 0) + 1
            return term
        slots = tuple(a.proof[0] for a in hypotheses)
        out = list(translate(d.chunks[0], o.args, slots))
        for child, tail in zip(d.links, d.chunks[1:], strict=True):
            q = self._draw(rename(child, o.args, o.support), hs)
            out.extend(q.proof)
            out.extend(translate(tail, o.args, slots))
        return Term(result, tuple(out))

    def build(
        self, jobs: list[Job], picks: Perm, extras: tuple[Use, ...], invoice: Invoice
    ) -> None:
        c = self.c
        roots: dict[str, Use] = {}
        chosen = [z.plans[j] for z, j in zip(jobs, picks, strict=True)]
        for j, (z, p) in enumerate(zip(jobs, chosen, strict=True)):
            i = 0
            if not z.task.space.check(z.lifts[p.index].masks):
                raise ValueError("failed product law")
            for g in range(1, len(p.terms)):
                for h in range(1, len(p.terms)):
                    o = p.laws[i]
                    label = f"cwg{j}g{g}h{h}"
                    goal = subst(
                        self.f.nodes[o.key].key.target,
                        {x: (y,) for x, y in zip(STD, o.args, strict=False)},
                    )
                    if goal != law(z.task, p.terms, g, h):
                        raise ValueError("inconsistent term on a product")
                    roots[label] = o
                    i += 1
        for i, o in enumerate(extras):
            roots[f"cwgx{i}"] = o
        donors: dict[int, str] = {}
        for name, o in roots.items():
            donors.setdefault(o.key, name)
        # Process children before parents. A required law can be the definition.
        used = set()
        for k in sorted(invoice.cuts, key=lambda i: len(self.f.nodes[i].template)):
            frag = self.f.nodes[k]
            if not frag.extractable:
                raise ValueError("hidden parameter of lemma")
            if k in donors:
                label = donors[k]
                used.add(label)
                ref = roots[label]
                kind = "Shared required identity"
            else:
                label = f"jdlemma{k}"
                ref = Use(
                    k, STD[: frag.key.arity], tuple(range(len(frag.key.hypotheses)))
                )
                kind = "Shared derivation"
            case = _Case(c.r, label)
            ps = [case.hyp(*h) for h in frag.key.hypotheses]
            proof = self._draw(ref, ps, body=True)
            c.emit(case, proof, kind)
            self.register(label, ref)
        for name, o in roots.items():
            if name not in used:
                c.emit(_Case(c.r, name), self._draw(o, []), "Required identity")
        for j, (z, p) in enumerate(zip(jobs, chosen, strict=True)):
            t = z.task
            for g in range(1, len(p.terms)):
                sub = mapping(t, g, p.terms[g])
                name = f"cwg{j}m{g}"
                case = _Case(c.r, name)
                given = [case.hyp(*h) for h in t.hyp]
                refs = p.links[(g - 1) * len(t.hyp) : g * len(t.hyp)]
                lifted = [self._draw(ref, given) for ref in refs]
                f = [_read(c.r, ("|-", *sub[x]), c.atoms).term for x in t.names]
                step = c.r(t.label, *f, *lifted)
                if step.formula != ("|-", *subst(t.conclusion, sub)):
                    raise ValueError("changed visible statement")
                c.supports[name] = [sorted(i + 1 for i in ref.support) for ref in refs]
                c.emit(case, step, "Transported rule", (t.label,))
        if set(self.uses) != set(invoice.cuts):
            raise ValueError("unused lemma")
