"""Exact equivariant retracts of finite witness forests with invariant observations."""

from __future__ import annotations

from collections import defaultdict
from fractions import Fraction as Q
from itertools import product

from .witness import Row


def reconstruct(
    parents: tuple[int | None, ...],
    observations: tuple[str, ...],
    generators: tuple[tuple[int, ...], ...],
) -> Row:
    """Choose a fixed vertex for each orbit, preserving observations and parents.

    Each input observation is already projected. Singleton orbits retract
    to themselves. Parents precede children, with one parent per nonroot.
    """
    n = len(parents)
    if len(observations) != n or not 1 <= n <= 512 or len(generators) > 32:
        raise ValueError("finite tower size")
    if any(
        p is not None and (type(p) is not int or not 0 <= p < i)
        for i, p in enumerate(parents)
    ):
        raise ValueError("expected topologically ordered forest")
    for g in generators:
        if len(g) != n or any(type(x) is not int for x in g) or set(g) != set(range(n)):
            raise ValueError("invalid generator")
        for i, p in enumerate(parents):
            if parents[g[i]] != (None if p is None else g[p]):
                raise ValueError("noncommuting projection")
            if observations[i] != observations[g[i]]:
                raise ValueError("observations must be projected first")
    orbit: dict[int, int] = {}
    members: dict[int, list[int]] = {}
    for i in range(n):
        if i in orbit:
            continue
        todo = [i]
        members[i] = []
        while todo:
            v = todo.pop()
            if v in orbit:
                continue
            members[i].append(v)
            orbit[v] = i
            todo.extend(g[v] for g in generators)
    children: dict[int, list[int]] = defaultdict(list)
    level = [0] * n
    for i, p in enumerate(parents):
        if p is not None:
            level[i] = level[p] + 1
            if i == orbit[i]:
                children[orbit[p]].append(i)
    fixed = {k for k, m in members.items() if len(m) == 1}
    valid: dict[int, set[int]] = {}
    evidence: list[Row] = []
    for k in reversed(members):
        initial = (
            {k}
            if k in fixed
            else {
                u
                for u in fixed
                if level[u] == level[k] and observations[u] == observations[k]
            }
        )
        live = initial.copy()
        removed = []
        for child in children[k]:
            possible = {parents[u] for u in valid[child]}
            for x in sorted(live):
                if x not in possible:
                    live.remove(x)
                    removed.append(dict(candidate=x, excluded_by=child))
        valid[k] = live
        evidence.append(
            dict(
                orbit=sorted(members[k]),
                candidates=sorted(initial),
                removed=removed,
                survive=sorted(live),
            )
        )
    failed = [k for k in members if parents[k] is None and not valid[k]]
    if failed:
        return dict(status="blocked", roots=failed, orbits=evidence[::-1])
    result = [-1] * n
    for k, group in members.items():
        parent = parents[k]
        z = min(x for x in valid[k] if parent is None or parents[x] == result[parent])
        for v in group:
            result[v] = z
    for i, x in enumerate(result):
        p = parents[i]
        if (
            x not in fixed
            or result[x] != x
            or observations[x] != observations[i]
            or (p is not None and parents[x] != result[p])
            or any(result[g[i]] != x for g in generators)
        ):
            raise ValueError("failed equivariant replay")
    return dict(status="retract", mapping=result, orbits=evidence[::-1])


def join_test(fit: Row) -> Row:
    """A minimal two-weight restriction plus the fixed images of its outputs."""
    nodes = fit["nodes"]
    if not isinstance(nodes, list) or len(nodes) != 2:
        raise ValueError("expected interpolation nodes")
    low, h = map(Q, nodes)
    base = list(product((low, h), repeat=2))
    ends = [(b, c, s, 1 - s) for b, c in base for s in (Q(0), Q(1))]
    ends.extend((b, b, Q(1, 2), Q(1, 2)) for b in (low, h))
    bperm = tuple(base.index((c, b)) for b, c in base)
    eperm = tuple(ends.index((c, b, t, s)) for b, c, s, t in ends)
    view = tuple(str(s * b + t * c) for b, c, s, t in ends)
    flat = reconstruct((None,) * len(ends), view, (eperm,))
    tower = reconstruct(
        (None,) * len(base) + tuple(base.index((b, c)) for b, c, _, _ in ends),
        ("free",) * len(base) + view,
        (bperm + tuple(len(base) + j for j in eperm),),
    )
    if flat["status"] != "retract" or tower["status"] != "blocked":
        raise ValueError("inconsistent chart and finite tower")
    return dict(
        endpoints=[list(map(str, b)) for b in base],
        leaves=[list(map(str, v)) for v in ends],
        unfiltered=flat,
        filtered=tower,
    )
