"""Price repeated context inside single derivations near a rigidity transition."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from heapq import nlargest
from ._extraction import Graph, Skip
from ._patterns import Shape, Site, Column
from .cost import Entry
from .slice import Formula

Cut = tuple[int, Site, Shape, frozenset[Column]]


def _scan(
    entries: Mapping[str, Entry], key: str, graph: Graph, depth: int
) -> list[Cut]:
    # expansion lengths and variable substitutions on the already checked DAG
    if len(graph) > 10000:
        raise Skip("local search size")
    sizes: list[int] = []
    weights = [0] * len(graph)
    weights[-1] = 1
    for name, cs in graph:
        sizes.append(1 + sum(sizes[c] for c in cs))
    if sizes[-1] > 100000:
        raise Skip("ordinary expansion budget")
    for i in range(len(graph) - 1, -1, -1):
        for j in graph[i][1]:
            weights[j] += weights[i]
    logical: dict[int, list[tuple[int, Formula]]] = {}
    subst: dict[int, dict[str, int]] = {}
    for i, (k, cs) in enumerate(graph):
        if k not in entries:
            continue
        frame = entries[k].contract
        hys = tuple(zip(frame.hypotheses, cs, strict=True))
        subst[i] = {h.formula[1]: j for h, j in hys if h.kind == "$f"}
        if frame.conclusion[0] == "|-":
            logical[i] = [(j, h.formula) for h, j in hys if h.kind == "$e"]

    # An opaque argument must begin at the same token offset on both
    # sides of each internal premise. A term explicitly built by the rule
    # on one side cannot be hidden on the other. Final unification remains
    # the responsibility of Abstractor and the database checker.
    cache: dict[int, tuple[int, set[tuple[int, int]]]] = {}
    work = 0

    def markers(
        owner: int, f: Formula, level: int = 0
    ) -> tuple[int, set[tuple[int, int]]]:
        nonlocal work
        work += len(f)
        if work > 500000 or level > 128:
            raise Skip("syntax budget")
        marks: set[tuple[int, int]] = set()
        offset = 0
        for token in f[1:]:
            arg = subst[owner].get(token)
            if arg is None or arg not in subst:
                offset += 1
                continue
            if arg not in cache:
                cache[arg] = markers(
                    arg, entries[graph[arg][0]].contract.conclusion, level + 1
                )
            length, inner = cache[arg]
            work += len(inner)
            if work > 500000:
                raise Skip("syntax budget")
            marks.update((offset + t, j) for t, j in inner)
            if sizes[arg] > 3:
                marks.add((offset, arg))
            offset += length
        return offset, marks

    incompatible: dict[int, set[int]] = {}
    for i, children in logical.items():
        bad: set[int] = set()
        for j, statement in children:
            if j not in logical:
                continue
            left = markers(i, statement)[1]
            right = markers(j, entries[graph[j][0]].contract.conclusion)[1]
            bad.update(t for _, t in left ^ right)
        incompatible[i] = bad

    def shape(i: int, d: int) -> Shape | None:
        if d < 1 or i not in logical:
            return None
        return graph[i][0], tuple(shape(j, d - 1) for j, _ in logical[i])

    ans: list[Cut] = []
    for node in reversed(logical):
        if not logical[node] or sizes[node] < 36:
            continue
        frontier = [node]
        cost = 0
        roots: Counter[int] = Counter()
        forbidden: set[int] = set()
        previous: Shape | None = None
        for d in range(1, depth + 1):
            nxt: list[int] = []
            for u in frontier:
                if u in logical:
                    cost += 1
                    roots.update(subst[u].values())
                    nxt.extend(j for j, _ in logical[u])
            if cost > 32:
                break
            if d >= 2:
                tree = shape(node, d)
                if not tree or tree == previous:
                    break
                previous = tree
                counts = roots.copy()
                ports: dict[Column, int] = {}
                for j in range(node - 1, -1, -1):
                    count = counts[j]
                    if not count:
                        continue
                    if count > 1 and sizes[j] > 3 and j not in forbidden:
                        ports[(j,)] = (sizes[j] - 1) * (count - 1)
                    else:
                        for t in graph[j][1]:
                            counts[t] += count
                gain = sum(ports.values()) * weights[node]
                if gain >= 8:
                    ans.append((gain, (key, node), tree, frozenset(ports)))
            if not nxt:
                break
            for u in frontier:
                forbidden.update(incompatible.get(u, ()))
            frontier = nxt
    return ans


def cuts(
    entries: Mapping[str, Entry], graphs: Mapping[str, Graph], depth: int, budget: int
) -> tuple[list[Cut], int]:
    # Bound the retained proposals even on a large upstream database.
    top: list[Cut] = []
    skipped = 0
    for k, g in graphs.items():
        try:
            top.extend(_scan(entries, k, g, depth))
        except Skip:
            skipped += 1
        if len(top) > max(5000, 4 * budget):
            top = nlargest(budget, top, key=lambda a: a[0])
    return nlargest(budget, top, key=lambda a: a[0]), skipped
