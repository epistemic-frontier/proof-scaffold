"""Mine logical rule fragments and abstract their typed syntax arguments jointly."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TypeAlias

from ._extraction import Graph, Layout, Skip, Steps
from .cost import Entry
from .slice import Contract, Formula, Hypothesis, Pair

# A missing child is an open premise at the cut. Syntax is handled independently.
Shape: TypeAlias = tuple[str, tuple["Shape | None", ...]]
Site = tuple[str, int]
Column = tuple[int, ...]


def mine(
    graphs: Mapping[str, Graph],
    entries: Mapping[str, Entry],
    depth: int,
    minimum: int,
) -> list[tuple[Shape, list[Site]]]:
    """Consider horizontal cuts and two-rule fragments along one logical edge."""
    slots = {
        k: tuple(i for i, h in enumerate(e.contract.hypotheses) if h.kind == "$e")
        for k, e in entries.items()
        if e.contract.conclusion[0] == "|-"
    }
    groups: dict[Shape, list[Site]] = defaultdict(list)
    sizes: dict[Shape, int] = {}
    for key, g in graphs.items():
        layers: dict[int, list[Shape]] = {}
        for i, (name, cs) in enumerate(g):
            if name not in slots:
                continue
            children = [layers.get(cs[j], []) for j in slots[name]]
            leaf: Shape = (name, (None,) * len(children))
            sizes[leaf] = 1
            stack = layers[i] = [leaf]
            seen: set[Shape] = {leaf}

            def record(pattern: Shape) -> None:
                if pattern not in seen:
                    seen.add(pattern)
                    groups[pattern].append((key, i))

            for d in range(depth - 1):
                subs = tuple(c[min(d, len(c) - 1)] if c else None for c in children)
                tree = (name, subs)
                size = 1 + sum(sizes[s] for s in subs if s is not None)
                if tree == stack[-1] or size > 32:
                    break
                sizes[tree] = size
                stack.append(tree)
                record(tree)
            if 1 < len(children) <= 8:
                for j, c in enumerate(children):
                    if c:
                        pair: Shape = (
                            name,
                            tuple(
                                c[0] if k == j else None for k in range(len(children))
                            ),
                        )
                        sizes[pair] = 2
                        record(pair)

    repeated = [
        (s, h)
        for s, h in groups.items()
        if len(h) >= minimum and len({k for k, _ in h}) >= minimum
    ]
    repeated.sort(key=lambda pair: -len(pair[1]) * (sizes[pair[0]] - 1))
    return repeated


@dataclass(frozen=True)
class Fragment:
    name: str
    frame: Contract
    proof: Steps
    columns: tuple[Column, ...]
    fresh: tuple[Hypothesis, ...]
    insert: int
    rules: Steps

    def render(self, encoded: bytes) -> bytes:
        lines = ["${"]
        for h in self.fresh:
            lines.append(f"$v {h.formula[1]} $.")
            lines.append(f"{h.label} $f {' '.join(h.formula)} $.")
        for a, b in sorted(self.frame.disjoint):
            lines.append(f"$d {a} {b} $.")
        for h in self.frame.hypotheses:
            if h.kind == "$e":
                lines.append(f"{h.label} $e {' '.join(h.formula)} $.")
        lines.append(f"{self.name} $p {' '.join(self.frame.conclusion)} $=")
        return ("\n" + "\n".join(lines)).encode("ascii") + encoded + b"$.\n$}\n"


class Abstractor:
    """One parameter represents the same column of syntax proofs at every site."""

    def __init__(
        self,
        name: str,
        layout: Layout,
        entries: Mapping[str, Entry],
        graphs: Mapping[str, Graph],
        sites: list[Site],
        *,
        syntax_cuts: frozenset[Column] = frozenset(),
    ) -> None:
        self.syntax_cuts = syntax_cuts
        self.name = name
        self.entries = entries
        self.layout = layout
        self.sources = [graphs[k] for k, _ in sites]
        self.roots = tuple(i for _, i in sites)
        self.insert = min(layout.proofs[k].insert for k, _ in sites)
        # Reuse active syntax names only when no global DV can leak into the lemma.
        self.active = [
            h
            for end, h in layout.globals
            if end <= self.insert
            and (layout.first_dv is None or layout.first_dv > self.insert)
        ]
        self.candidates = self.active
        if syntax_cuts:
            # Prefer short names while retaining the original order in the frame.
            self.candidates = sorted(
                self.active, key=lambda h: not h.formula[1].isalpha()
            )
        self.bindings: dict[Column, Hypothesis] = {}
        self.used: set[str] = set()
        self.fresh: list[Hypothesis] = []
        self.premises: list[Hypothesis] = []
        self.variables: set[str] = set()
        self.dv: set[Pair] = set()
        self.proof: list[str] = []
        self.rules: list[str] = []
        self.visits = 0

    def _input(self, col: Column, typ: str, goal: Formula | None = None) -> Formula:
        if col not in self.bindings:
            if goal is None:
                h = next(
                    (
                        x
                        for x in self.candidates
                        if x.label not in self.used and x.formula[0] == typ
                    ),
                    None,
                )
                if h is None:
                    i = len(self.fresh) + 1
                    h = Hypothesis("$f", f"{self.name}f{i}", (typ, f"{self.name}v{i}"))
                    self.fresh.append(h)
                self.used.add(h.label)
                self.variables.add(h.formula[1])
            else:
                h = Hypothesis("$e", f"{self.name}.{len(self.premises)+1}", goal)
                self.premises.append(h)
            self.bindings[col] = h
        arg = self.bindings[col]
        if arg.formula[0] != typ or (goal is not None and arg.formula != goal):
            raise Skip("incompatible boundary")
        self.proof.append(arg.label)
        return arg.formula

    def _derive(
        self, col: Column, typ: str, shape: Shape | None, level: int = 0
    ) -> Formula:
        self.visits += 1
        if level > 64 or self.visits > 2048:
            raise Skip("large template")
        rows = [g[i] for g, i in zip(self.sources, col, strict=True)]
        rule = rows[0][0]
        if shape is None:
            if (
                col in self.syntax_cuts
                or rule not in self.entries
                or any(k != rule for k, _ in rows)
            ):
                return self._input(col, typ)
        else:
            self.rules.append(rule)
        if self.layout.defined[rule] > self.insert:
            raise Skip("prerequisite not visible at insertion")
        frame = self.entries[rule].contract
        cols = [tuple(cs[j] for _, cs in rows) for j in range(len(frame.hypotheses))]
        substitution: dict[str, Formula] = {}
        chunks: list[Steps] = []
        # A floating declaration can follow an essential one in Metamath.
        # Infer all substitutions first, then emit in the required stack order.
        for h, x in zip(frame.hypotheses, cols, strict=True):
            start = len(self.proof)
            if h.kind == "$f":
                value = self._derive(x, h.formula[0], None, level + 1)
                substitution[h.formula[1]] = value[1:]
            chunks.append(tuple(self.proof[start:]))
            del self.proof[start:]

        def subst(tokens: Formula) -> Formula:
            return tuple(t for word in tokens for t in substitution.get(word, (word,)))

        for a, b in frame.disjoint:
            for v in self.variables.intersection(substitution[a]):
                for w in self.variables.intersection(substitution[b]):
                    if v == w:
                        raise Skip("unsatisfiable distinct variables")
                    self.dv.add((min(v, w), max(v, w)))
        logical = iter(shape[1] if shape is not None else ())
        for h, x, chunk in zip(frame.hypotheses, cols, chunks, strict=True):
            if h.kind == "$f":
                self.proof.extend(chunk)
            else:
                needed = subst(h.formula)
                child = next(logical)
                if child is None:
                    self._input(x, "|-", needed)
                elif self._derive(x, "|-", child, level + 1) != needed:
                    raise Skip("nonuniform substitution")
        self.proof.append(rule)
        return subst(frame.conclusion)

    def build(self, shape: Shape) -> Fragment:
        conclusion = self._derive(self.roots, "|-", shape)
        if any(h.formula == conclusion for h in self.premises):
            raise Skip("identity")
        floats = [h for h in self.active if h.label in self.used] + self.fresh
        args = tuple(floats + self.premises)
        frame = Contract.from_active(
            args, conclusion, frozenset(self.variables), frozenset(self.dv)
        )
        if len(frame.hypotheses) != len(args):
            raise Skip("proof-only variable")
        cols = {h.label: col for col, h in self.bindings.items()}
        return Fragment(
            self.name,
            frame,
            tuple(self.proof),
            tuple(cols[h.label] for h in args),
            tuple(self.fresh),
            self.insert,
            tuple(self.rules),
        )


def align_roots(
    graphs: Mapping[str, Graph], entries: Mapping[str, Entry], depth: int, minimum: int
) -> list[tuple[Shape, list[Site]]]:
    """Keep the common ordered proof down to the first disagreement on EACH branch.

    Only compare roots with the same final inference. Never treat a permutation
    of essential slots as an identification. The ordinary Abstractor later
    checks every typed substitution, shared input, scope and disjoint pair.
    """
    buckets: dict[str, list[Site]] = defaultdict(list)
    for k, g in graphs.items():
        buckets[g[-1][0]].append((k, len(g) - 1))

    def match(sites: list[Site], remaining: int, room: list[int]) -> Shape | None:
        if not remaining or not room:
            return None
        rows = [graphs[k][i] for k, i in sites]
        rule = rows[0][0]
        if rule not in entries or any(k != rule for k, _ in rows):
            return None
        room.pop()
        hs = entries[rule].contract.hypotheses
        return rule, tuple(
            match([(k, graphs[k][i][1][j]) for k, i in sites], remaining - 1, room)
            if remaining > 1 and room
            else None
            for j, h in enumerate(hs)
            if h.kind == "$e"
        )

    result = []
    for sites in buckets.values():
        if len(sites) >= minimum:
            shape = match(sites, depth, list(range(32)))
            if shape is not None and any(shape[1]):
                result.append((shape, sites))
    return result
