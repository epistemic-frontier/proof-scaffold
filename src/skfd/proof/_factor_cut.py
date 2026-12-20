"""Open a composition proof at the two hypotheses of the commuting square."""

from __future__ import annotations

from collections.abc import Mapping
from ._extraction import Graph
from ._patterns import Shape, Site

# Ordinary horizontal cuts also absorb the proof of the factorization.
# Here both its proof and the old section are boundary data. The context
# can recur many times in a single RPN proof even with only one caller.
SQUARE: Shape = ("eqtrid", (("coass", ()), ("eqtrd", (("coeq2d", (None,)), None))))


def _ports(graph: Graph, node: int) -> tuple[int, ...]:
    rule, args = graph[node]
    if rule != "eqtrid" or len(args) != 6:
        return ()
    p, lhs, assoc, goal, rotate, follow = args
    turn, triple = graph[rotate]
    if turn != "coass" or len(triple) != 3:
        return ()
    g, t, q = triple
    by, right = graph[follow]
    if by != "eqtrd" or len(right) != 6:
        return ()
    r, first, mid, end, post, _ = right
    congr, cs = graph[post]
    if congr != "coeq2d" or len(cs) != 5:
        return ()
    cond, tq, f, after, _ = cs
    restr, idargs = graph[goal]
    if restr != "cres" or len(idargs) != 2 or graph[idargs[0]] != ("cid", ()):
        return ()
    if not (p == r == cond and first == assoc and end == goal and g == after):
        return ()
    if (
        graph[tq] != ("ccom", (t, q))
        or graph[mid] != ("ccom", (g, f))
        or graph[assoc] != ("ccom", (g, tq))
    ):
        return ()
    name, z = graph[lhs]
    if name != "ccom" or len(z) != 2 or z[1] != q or graph[z[0]] != ("ccom", (g, t)):
        return ()
    return p, g, t, q, f, idargs[1]


def factors(graphs: Mapping[str, Graph]) -> dict[Site, tuple[int, ...]]:
    """Recover the six ordered parameters without using project labels."""
    return {
        (k, i): ports
        for k, g in graphs.items()
        for i in range(len(g))
        if (ports := _ports(g, i))
    }
