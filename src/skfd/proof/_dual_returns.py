"""Local returns in extension proofs. Compare identical DAG nodes, never printed names."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

from ._dual_rpn import Term
from ._extraction import Graph, Node, normal
from .cost import Entry
from .slice import Contract


def binder(c: Contract) -> bool:
    f = c.conclusion
    return (
        f[:2] == ("|-", "(")
        and f[3:4] == ("e.",)
        and "|->" in f
        and "1st" in f
        and "=" in f
    )


def _change(c: Contract) -> bool:
    # Both domains must already be fixed. The $d checks justify all four nfcv steps.
    return (
        c.conclusion
        == tuple("|- ( x e. A , y e. C |-> E ) = ( z e. B , w e. D |-> F )".split())
        and [h.formula[1] for h in c.hypotheses if h.kind == "$f"] == list("xyzwABCDEF")
        and [h.formula for h in c.hypotheses if h.kind == "$e"]
        == [
            tuple((r"|- ( ( x = z /\ y = w ) -> " + s + " )").split())
            for s in ("E = F", "C = D", "A = B")
        ]
        and {("E", "z"), ("E", "w"), ("F", "x"), ("F", "y")} <= c.disjoint
    )


def returns(
    entries: Mapping[str, Entry], c: Contract, graph: Graph, *, fixed_base: bool = False
) -> Iterator[tuple[str, Term]]:
    nodes = list(graph)
    reduced: dict[int, Node] = {}
    projections: dict[int, Node] = {}
    fixed: dict[int, Node] = {}
    for i, (k, a) in enumerate(graph):
        if (
            fixed_base
            and k == "rabeqbidv"
            and len(a) == 8
            and a[4] == a[5]
            and "rabbidv" in entries
        ):
            # Both argument slots range over one point set, even when their
            # values cannot be identified. The same DAG node certifies this.
            fixed[i] = ("rabbidv", (*a[:5], a[7]))
        if k == "eqtri" and len(a) == 5:
            x, m, y, left, right = a
            if m == y:
                reduced[i] = graph[left]
            elif m == x:
                reduced[i] = graph[right]
        elif (
            len(a) == 13
            and a[4] == a[5]
            and a[6] == a[7]
            and _change(entries[k].contract)
        ):
            x, y, z, w, p, _, q, _, left, right, eq, _, _ = a
            begin = len(nodes)
            nodes.extend(
                ("nfcv", pair)
                for pair in [(z, left), (w, left), (x, right), (y, right)]
            )
            reduced[i] = (
                "cbvmpo",
                (x, y, z, w, p, q, left, right, *range(begin, begin + 4), eq),
            )
        elif k == "adantr" and len(a) == 4:
            # Keep the same projection while weakening the surrounding context.
            name, previous = graph[a[3]]
            if name == "simpl":
                projections[i] = ("simpll", (*previous, a[2]))
            elif name == "adantr":
                op, args = graph[previous[3]]
                if op in ("simpl", "simpr"):
                    projections[i] = (
                        "simplll" if op == "simpl" else "simpllr",
                        (*args, previous[2], a[2]),
                    )
    if fixed:
        yield "orbit_fixed_base", Term(c.conclusion, normal(graph, fixed))
    if reduced or projections:
        # Keep the root last for normal(), including when it too is replaced.
        nodes.append(graph[-1])
        substitutions = {**reduced, **projections}
        substitutions[len(nodes) - 1] = substitutions.get(len(graph) - 1, graph[-1])
        yield (
            "fixed_domains" if reduced else "project_context",
            Term(c.conclusion, normal(tuple(nodes), substitutions)),
        )

        if fixed:
            substitutions.update(fixed)
            yield (
                "orbit_and_returns",
                Term(c.conclusion, normal(tuple(nodes), substitutions)),
            )
