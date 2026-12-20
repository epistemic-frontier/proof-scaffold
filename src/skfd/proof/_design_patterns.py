"""Optional parameterized cuts. Require literal replay of every substitution."""

from __future__ import annotations
from dataclasses import dataclass, replace
from itertools import combinations
from ._coherent_graph import STD
from ._reversal_tautology import _Expr, _read
from ._design_cuts import Cuts, Forest
from .slice import Formula


@dataclass(frozen=True)
class Call:
    key: int
    args: tuple[Formula, ...]
    size: int


def match(g: _Expr, d: _Expr, m: dict[str, _Expr]) -> bool:
    if not g.children:
        return m.setdefault(g.op, d) == d
    return (
        g.op == d.op
        and len(g.children) == len(d.children)
        and all(match(x, y, m) for x, y in zip(g.children, d.children, strict=True))
    )


def patterns(f: Forest) -> dict[int, dict[int, Call]]:
    """Only most general nontrivial unconditional bodies present in the forest."""
    eligible = {
        i: _read(f.c.r, ("|-", *a.key.target), f.c.atoms)
        for i, a in enumerate(f.nodes)
        if a.extractable
        and not a.key.hypotheses
        and i not in f.opaque
        and len(a.template) >= 9
    }
    out: dict[int, dict[int, Call]] = {}
    instances = set()
    for i, g in eligible.items():
        a = f.nodes[i]
        for j, d in eligible.items():
            b = f.nodes[j]
            if len(a.template) >= len(b.template):
                continue
            m: dict[str, _Expr] = {}
            if not match(g, d, m):
                continue
            sub = {"w" + x: v.term.proof for x, v in m.items()}
            if tuple(y for x in a.template for y in sub.get(x, (x,))) != b.template:
                continue
            size = 1 + sum(map(len, sub.values()))
            if size < len(b.template):
                args = tuple(m[x].term.formula[1:] for x in STD[: a.key.arity])
                out.setdefault(i, {})[j] = Call(i, args, size)
                instances.add(j)
    return {i: row for i, row in out.items() if i not in instances}


@dataclass(frozen=True)
class Policy:
    cuts: Cuts
    forced: frozenset[int]
    aliases: dict[int, Call]


def policies(f: Forest, enabled: bool) -> list[Policy]:
    base = f.solver()
    families = patterns(f) if enabled else {}
    if len(families) > 8:
        raise ValueError("pattern family budget exceeded")
    rows = []
    for n in range(len(families) + 1):
        for keys in combinations(families, n):
            aliases: dict[int, Call] = {}
            # At any matched site use the cheapest available exact specialization.
            for k in keys:
                for j, call in families[k].items():
                    if j not in aliases or call.size < aliases[j].size:
                        aliases[j] = call
            parts = list(base.parts)
            for j, call in aliases.items():
                parts[j] = replace(parts[j], private=call.size, children=())
            rows.append(Policy(Cuts(parts) if keys else base, frozenset(keys), aliases))
    return rows
