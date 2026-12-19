"""Select verified rule families participating in a supported dual action."""

from __future__ import annotations

from collections.abc import Mapping
from ._dual_plan import matches
from ._extraction import Graph
from ._scope_syntax import relevant
from .cost import CostIndex, Entry
from .scopes import Discovery
from .slice import Contract


def _interval(c: Contract) -> bool:
    f = c.conclusion
    return f.count("E.") == 4 and "<->" in f and f.count("RR") >= 4 and "x." in f


def _support(c: Contract) -> bool:
    f = c.conclusion
    return ("3" in f and "-u" in f and "2" in f and "x." in f and "<_" in f) or (
        f[:6] == ("|-", "(", "ph", "->", "-.", "E.") and matches(c)
    )


def _axes(c: Contract) -> bool:
    f = c.conclusion
    return "1st" in f and "2nd" in f and "x." in f and "+" in f and "=" in f


def retain(c: Contract) -> bool:
    return relevant(c) or _axes(c) or _interval(c) or _support(c)


def pools(index: CostIndex, d: Discovery) -> dict[str, tuple[str, ...]]:
    roots: set[str] = set()
    guards: set[str] = set()
    for k, row in d.results.items():
        info = row["analysis"]
        if not isinstance(info, dict) or not isinstance(
            sym := info.get("symmetry"), dict
        ):
            continue
        if info["kind"] == "join":
            if not sym.get("separator") or sym.get("basis") != [[1, 1]]:
                continue
            roots.add(k)
            rules = row.get("exclusion_candidates")
            if isinstance(rules, dict):
                guards.update(rules)
        if (
            info["kind"] == "extension"
            and [2, 1] in sym["single_group"]
            and sym["diagonal"]["separator"]
        ):
            # Look only for map-level sharing, never for a single endpoint.
            roots.add(k)
    db = index.entries
    nearby = set(roots)
    for _ in range(3):
        nearby.update({j for k in nearby for j in db[k].cost.dependencies})
    support = set(guards)
    for k in reversed(tuple(db)):
        if k in support:
            support.update(db[k].cost.dependencies)
    candidates = {
        "shared_weight_transport": tuple(
            k for k, e in db.items() if k in nearby and _interval(e.contract)
        ),
        "exchanged_estimates": tuple(
            k for k, e in db.items() if k in support and _support(e.contract)
        ),
        "coordinate_projections": tuple(
            k for k, e in db.items() if k in nearby and _axes(e.contract)
        ),
    }
    return {k: pool for k, pool in candidates.items() if pool}


def mirrors(g: Graph, entries: Mapping[str, Entry]) -> dict[int, int]:
    """Identify site pairs related by the exact 1st/2nd syntactic involution."""
    axes: dict[str, str] = {}
    for name, _ in g:
        if name in entries:
            f = entries[name].contract.conclusion
            if f in (("class", "1st"), ("class", "2nd")):
                axes[f[1]] = name
    if len(axes) != 2:
        return {}
    first, second = axes["1st"], axes["2nd"]
    perm = {first: second, second: first}
    positions = {node: i for i, node in enumerate(g)}
    mirror: dict[int, int] = {}
    for j, (k, args) in enumerate(g):
        if all(t in mirror for t in args):
            t0 = positions.get((perm.get(k, k), tuple(mirror[t] for t in args)))
            if t0 is not None:
                mirror[j] = t0
    return {i: j for i, j in mirror.items() if j != i and mirror.get(j) == i}
