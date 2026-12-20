"""Exact selection of shared, nested proof fragments for one set of roots."""

from __future__ import annotations
from dataclasses import dataclass
from collections import Counter
from collections.abc import Sequence
from ._coherent_graph import STD, Use, Key, subst
from ._coherent_emit import Compiler
from ._dual_rpn import Term, leaf
from .slice import Formula
from .witness import Perm


@dataclass(frozen=True)
class Part:
    private: int
    call: int
    children: Perm
    allowed: bool = True


@dataclass(frozen=True)
class Invoice:
    cost: int
    cuts: Perm
    branches: int


class Cuts:
    """Each part has one expansion and earlier children. References cost real RPN."""

    def __init__(self, parts: Sequence[Part]):
        self.parts = parts
        self.lo: list[int] = []
        self.hi: list[int] = []
        self.reach: list[frozenset[int]] = []
        for i, p in enumerate(parts):
            if p.private <= 0 or p.call <= 0 or any(not 0 <= k < i for k in p.children):
                raise ValueError("invalid cut graph")
            self.hi.append(p.private + sum(self.hi[k] for k in p.children))
            self.lo.append(
                p.private
                + sum(
                    min(self.lo[k], parts[k].call) if parts[k].allowed else self.lo[k]
                    for k in p.children
                )
            )
            self.reach.append(
                frozenset([i]).union(*(self.reach[k] for k in p.children))
            )

    def solve(
        self,
        items: Perm,
        roots: frozenset[int],
        *,
        force: frozenset[int] = frozenset(),
        budget: int = 100000,
    ) -> Invoice:
        if (
            not force <= roots
            or not roots.issubset(items)
            or any(
                not self.parts[k].allowed or self.parts[k].call > self.hi[k]
                for k in force
                if 0 <= k < len(self.parts)
            )
            or any(not 0 <= k < len(self.parts) for k in items)
        ):
            raise ValueError("invalid required roots")
        order = sorted(
            frozenset().union(*(self.reach[k] for k in set(items))), reverse=True
        )
        counts = dict(Counter(items))
        branches = 0

        def search(pos: int, need: dict[int, int], depth: int) -> tuple[int, Perm]:
            nonlocal branches
            cost = 0
            chosen = []
            while pos < len(order):
                i = order[pos]
                pos += 1
                p = self.parts[i]
                n = need.pop(i)
                fee = (n - int(i in roots)) * p.call
                times = n
                if i in force:
                    cost += fee
                    times = 1
                    chosen.append(i)
                elif p.allowed and n > 1 and (n - 1) * self.hi[i] > fee:
                    if (n - 1) * self.lo[i] >= fee:
                        cost += fee
                        times = 1
                        chosen.append(i)
                    else:
                        branches += 1
                        if branches > budget or depth > 220:
                            raise ValueError("nested cut budget exceeded")

                        def option(cut: bool) -> tuple[int, Perm]:
                            fresh = need.copy()
                            count = 1 if cut else n
                            for j in p.children:
                                fresh[j] = fresh.get(j, 0) + count
                            val, tail = search(pos, fresh, depth + 1)
                            return (
                                val + p.private * count + (fee if cut else 0),
                                ((i,) if cut else ()) + tail,
                            )

                        best, rest = min(option(False), option(True))
                        return cost + best, tuple(chosen) + rest
                cost += times * p.private
                for j in p.children:
                    need[j] = need.get(j, 0) + times
            return cost, tuple(chosen)

        val, picks = search(0, counts, 0)
        return Invoice(val, tuple(sorted(picks)), branches)


@dataclass(frozen=True)
class Fragment:
    key: Key
    template: Formula
    chunks: tuple[Formula, ...]
    links: tuple[Use, ...]
    extractable: bool

    def part(self) -> Part:
        return Part(
            sum(map(len, self.chunks)),
            self.key.arity + len(self.key.hypotheses) + 1,
            tuple(c.key for c in self.links),
            self.extractable,
        )


@dataclass(frozen=True)
class _Tree:
    value: Term
    children: tuple[_Tree, ...] = ()


def rename(ref: Use, names: Formula, slots: Perm) -> Use:
    return Use(
        ref.key,
        tuple(names[STD.index(x)] for x in ref.args),
        tuple(slots[i] for i in ref.support),
    )


def translate(code: Formula, names: Formula, hyps: Formula) -> Formula:
    mapping = {"w" + x: "w" + v for x, v in zip(STD, names, strict=False)}
    mapping.update({"@" + str(i): h for i, h in enumerate(hyps)})
    return tuple(mapping.get(x, x) for x in code)


class Forest:
    """Intern exact proof subtrees modulo renaming, including their ordered inputs."""

    def __init__(self, compiler: Compiler, nested: bool):
        self.c = compiler
        self.nested = nested
        self.nodes: list[Fragment] = []
        self.ids: dict[tuple[Key, Formula], int] = {}
        self.top: dict[int, Use] = {}
        self.opaque: set[int] = set()

    def _tree(self, p: Term, hs: list[Term]) -> _Tree:
        st: list[_Tree] = []
        atoms = {"w" + x: a for x, a in self.c.atoms.items()}
        for token in p.proof:
            if token in atoms:
                st.append(_Tree(atoms[token]))
            elif token.startswith("@"):
                st.append(_Tree(hs[int(token[1:])]))
            else:
                n = len(self.c.entries[token].contract.hypotheses)
                if n > len(st):
                    raise ValueError("invalid RPN arity")
                j = len(st) - n
                args = st[j:]
                value = self.c.r(token, *(a.value for a in args))
                st[j:] = [_Tree(value, tuple(args))]
        if len(st) != 1 or st[0].value != p:
            raise ValueError("invalid proof body")
        return st[0]

    def _intern(self, tree: _Tree, hs: list[Term]) -> Use:
        proof = tree.value.proof
        slots = tuple(dict.fromkeys(int(x[1:]) for x in proof if x.startswith("@")))
        actual = tuple(hs[i].body for i in slots)
        public = tuple(
            dict.fromkeys(x for f in (*actual, tree.value.body) for x in f if x in STD)
        )
        names = tuple(
            dict.fromkeys(
                (*public, *(x[1:] for x in proof if x[0] == "w" and x[1:] in STD))
            )
        )
        aliases = {x: (STD[j],) for j, x in enumerate(names)}
        key = Key(
            tuple(subst(h, aliases) for h in actual),
            subst(tree.value.body, aliases),
            False,
        )
        sub = {"w" + x: "w" + t[0] for x, t in aliases.items()}
        sub.update({"@" + str(a): "@" + str(b) for b, a in enumerate(slots)})
        template = tuple(sub.get(x, x) for x in proof)
        tag = key, template
        if tag not in self.ids:
            chunks = []
            links = []
            pos = 0
            start = 0
            for a in tree.children:
                size = len(a.value.proof)
                if a.value.formula[0] == "|-" and size > 1:
                    child = self._intern(a, hs)
                    links.append(
                        Use(
                            child.key,
                            tuple(aliases[x][0] for x in child.args),
                            tuple(slots.index(i) for i in child.support),
                        )
                    )
                    chunks.append(template[start:pos])
                    start = pos + size
                pos += size
            chunks.append(template[start:])
            self.ids[tag] = len(self.nodes)
            self.nodes.append(
                Fragment(key, template, tuple(chunks), tuple(links), names == public)
            )
        return Use(self.ids[tag], names, slots)

    def reference(self, o: Use) -> Use:
        if o.key not in self.top:
            node = self.c.bank.nodes[o.key]
            args = STD[: node.key.arity]
            hs = [
                leaf("@" + str(i), "|-", *f) for i, f in enumerate(node.key.hypotheses)
            ]
            p = self.c.body(Use(o.key, args, tuple(range(len(hs)))), hs)
            tree = (
                self._tree(p, hs) if self.nested and node.rule != "cases" else _Tree(p)
            )
            ref = self._intern(tree, hs)
            if sorted(ref.support) != list(range(len(hs))):
                raise ValueError("proof failed to use its minimum support")
            self.top[o.key] = ref
            if node.rule == "cases":
                self.opaque.add(ref.key)
        return rename(self.top[o.key], o.args, o.support)

    def solver(self) -> Cuts:
        solver = Cuts([p.part() for p in self.nodes])
        if solver.hi != [len(p.template) for p in self.nodes]:
            raise ValueError("incorrect internal proof price")
        return solver
