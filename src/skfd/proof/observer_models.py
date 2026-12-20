"""Adapters admitting finite proposals only after typed frame recognition."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from .cost import Entry
from math import gcd
from .observer_cover import Action, Cell, Rule, solve
from .brackets import Selection
from .rigidity import Landmarks
from .witness import Row


def _ties(left: str, right: str, move: str) -> Row:
    """Split only the overlap using an external linear order on actual frames."""
    cells = [
        Cell(s, s) for s in ("00", "10", "01", "11.equal", "11.less", "11.greater")
    ]
    rules = [
        Rule(left, "frame", frozenset([1, 3, 4, 5]), "left"),
        Rule(right, "frame", frozenset([2, 3, 4, 5]), "right"),
        Rule("both-zero", "close", frozenset([0]), "zero-products"),
    ]
    keys = {c.seen: ("x", "x" if c.seen == "11.equal" else "y", "close") for c in cells}
    return solve(
        cells,
        rules,
        [0, 2],
        [Action(move, (0, 2, 1, 3, 5, 4), (1, 0, 2))],
        frame_keys=keys,
    )


def brackets(item: Selection) -> Row:
    """Universal Boolean abstraction. All zero-pair certificates are independent."""
    fs = item.factors
    pivot = fs.index(item.pivot)
    rows = [Cell(str(x), format(x, "08b")) for x in range(256)]
    rules = [
        Rule(
            "nonzero:" + f,
            "frame",
            frozenset(x for x in range(256) if x & (1 << j)),
            item.nonzero,
        )
        for j, f in enumerate(fs)
    ]
    pairs = [(i, j) for i in range(4) for j in range(4, 8)]
    for i, j in pairs:
        zero = frozenset(x for x in range(256) if not x & ((1 << i) | (1 << j)))
        rules.append(
            Rule(
                f"zero:{fs[i]}:{fs[j]}",
                "close",
                zero,
                "zero product on each side, with closure premises",
            )
        )
    actions = []
    for m in item.action.choices:
        perm = m.order
        states = tuple(
            sum(1 << perm[i] for i in range(8) if x & (1 << i)) for x in range(256)
        )
        dual = tuple(8 + pairs.index((perm[j], perm[i])) for i, j in pairs)
        actions.append(
            Action(m.permutation, states, perm + dual, 7 * m.cycles + m.moved)
        )
    result = solve(rows, rules, [pivot, *range(8, len(rules))], actions)
    advice: Row = {}
    m = item.best
    if (
        result.get("generators") == [m.permutation]
        and m.moved == 2
        and sum(x != y for x, y in zip(item.pivot, m.guard, strict=True)) == 1
    ):
        advice["ordered_overlap"] = _ties(item.pivot, m.guard, m.permutation)
        advice["order_requires"] = (
            "total order on ordered vector triples and transport of equal values"
        )
    return dict(
        **advice,
        target=item.target,
        model="eight bracket nonzero bits",
        result=result,
        requires=[
            "transport all coefficient and vector hypotheses",
            "verify cyclic and product reordering",
            "verify both zero products",
        ],
    )


def phases(order: int, *, boundary: str = "strict") -> Row:
    """Twelve rays and intervening open arcs, represented by indices modulo 24."""
    if order not in (1, 2, 3, 4, 6, 12) or boundary not in ("strict", "closed", "axis"):
        raise ValueError("unsupported phase model")
    width = 24 // order
    rows = [Cell(str(k), str(k)) for k in range(24)]
    rules = []
    for t in range(order):
        mask = frozenset(
            k
            for k in range(24)
            if (k - width * t + 6) % 24 <= 12
            and (boundary == "closed" or (k - width * t) % 24 not in (6, 18))
        )
        rules.append(
            Rule(
                f"phase:{t}/{order}",
                "frame",
                mask,
                "common rotated half-plane, equal modulus and exact imaginary part",
            )
        )
    seeds = [0]
    if boundary == "axis":
        if order != 2:
            raise ValueError("axis fallback is only invariant under a half-turn")
        rules.append(
            Rule(
                "axis",
                "close",
                frozenset((6, 18)),
                "zero real parts and equal imaginary parts determine both values",
            )
        )
        seeds.append(2)
    turns = [
        Action(
            f"turn:{t}/{order}",
            tuple((k + t * width) % 24 for k in range(24)),
            tuple((i + t) % order for i in range(order)) + tuple(seeds[1:]),
            order // gcd(t, order),
        )
        for t in range(1, order)
    ]
    return solve(rows, rules, seeds, turns)


def discover(charts: Sequence[Selection], rigidity: Landmarks | None) -> list[Row]:
    out = [brackets(t) for t in charts]
    roles = rigidity.roles() if rigidity else {}
    if {"disk_family", "inverse_recovery", "maximal_onto"} <= roles.keys():
        out.append(
            dict(
                model="nonzero extremal disk value",
                sources={
                    k: roles[k]
                    for k in ("disk_family", "inverse_recovery", "maximal_onto")
                },
                strict=phases(12),
                closed=phases(2, boundary="closed"),
                requires=[
                    "equal positive maximal modulus",
                    "same chart and exact scalar",
                    "Schwarz equality and inverse recovery",
                ],
                excludes="interior slack",
            )
        )
    if "pointed_unique" in roles:
        out.append(
            dict(
                model="fixed square projection",
                sources=roles["pointed_unique"],
                turns_mod_12=[i for i in range(12) if 2 * i % 12 == 0],
                fixed_nonzero_value=[0],
            )
        )
    if "equal_lifts" in roles:
        out.append(
            dict(
                model="compare lifts in one common closed chart",
                sources=roles["equal_lifts"],
                propose="derive base value equality then compare lifts",
                requires=[
                    "covering and connectedness hypotheses",
                    "equal projections",
                    "complex values with equal modulus and imaginary part",
                    "both real parts nonnegative after same sign",
                ],
            )
        )
    return out


def focus(
    charts: Sequence[Selection],
    rigidity: Landmarks | None,
    entries: Mapping[str, Entry],
) -> tuple[Row, set[str]]:
    """A closed cover may nominate sites. It cannot license an equality rewrite."""
    anchors: set[str] = set()
    proposals = discover(charts, rigidity)
    for chart, proposal in zip(charts, proposals[: len(charts)], strict=True):
        result = proposal["result"]
        if isinstance(result, dict) and result.get("status") == "covered":
            anchors.update((chart.target, chart.nonzero, chart.zero))
    if rigidity:
        roles = rigidity.roles()
        for proposal in proposals:
            if (
                "closed" in proposal
                and isinstance(plan := proposal["closed"], dict)
                and plan.get("status") == "covered"
            ):
                for role in ("disk_family", "maximal_onto", "inverse_recovery"):
                    anchors.update(roles[role])
            if (
                "propose" in proposal
                and phases(2, boundary="closed")["status"] == "covered"
            ):
                anchors.update(roles.get("equal_lifts", []))
    neighbors = anchors.copy()
    for k in anchors:
        neighbors.update(entries[k].cost.dependencies)
    neighbors.update(k for k, v in entries.items() if v.cost.dependencies & anchors)
    return dict(anchors=sorted(anchors), covers=proposals), neighbors
