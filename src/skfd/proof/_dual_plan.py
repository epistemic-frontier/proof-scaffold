"""Lower a recognized scope to a dual strategy; reject other arithmetic shapes."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as Q

from ._scope_geometry import JOINT, join_symmetry, bounds
from ._scope_rules import exclusion
from ._scope_syntax import Problem, parse
from .cost import CostIndex
from .scopes import from_index
from .slice import Contract, Hypothesis
from .witness import Row


def _tokens(c: Contract) -> str:
    return " ".join(c.conclusion)


def side(c: Contract) -> bool:
    return _tokens(
        c
    ) == "|- ( ph -> ( ( S x. B ) + ( T x. -u 2 ) ) <_ ( S x. 3 ) )" and [
        h.formula for h in c.hypotheses if h.kind == "$e"
    ] == [
        tuple(f"|- ( ph -> {s} )".split())
        for s in ("B e. RR", "S e. RR", "T e. RR", "B < 3", "0 <_ S", "0 <_ T")
    ]


def helpers(index: CostIndex, before: str) -> dict[str, str]:
    """Find earlier specializations by formula and ordered essential premises."""
    shapes = {
        ("|- ( ph -> A e. RR )", ("|- A e. RR",)): "lift",
        (
            "|- ( ph -> ( ( A x. B ) + ( C x. .|| ) ) e. RR )",
            tuple(f"|- ( ph -> {v} e. RR )" for v in "A B C .||".split()),
        ): "row",
        (
            "|- ( ph -> ( A C B ) = D )",
            ("|- ( ph -> A = .|| )", "|- ( ph -> ( .|| C B ) = D )"),
        ): "subst",
        (
            "|- ( ph -> ( A + B ) = ( B + A ) )",
            tuple(f"|- ( ph -> {v} e. CC )" for v in "AB"),
        ): "swap",
    }
    found: dict[str, str] = {}
    for label, e in index.entries.items():
        if label == before:
            break
        if e.proof_hash is None or len(e.contract.conclusion) > 22:
            continue
        key = (
            _tokens(e.contract),
            tuple(" ".join(h.formula) for h in e.contract.hypotheses if h.kind == "$e"),
        )
        if key in shapes:
            found[shapes[key]] = label
    return found if found.keys() == set(shapes.values()) else {}


def supports(p: Problem) -> Row | None:
    """Use the outer box, not the finite grid. Only this stencil has an RPN backend."""
    if p.blocks != JOINT or not p.negative or p.prefix != ("E.", "E."):
        return None
    site, unary, boxes = bounds(p)
    if p.calls[site] != (0, (Q(2), Q(2)), 1) or boxes != [
        [(Q(2), Q(3)), (Q(-2), Q(-2))],
        [(Q(-2), Q(-2)), (Q(2), Q(3))],
    ]:
        return None
    separator = join_symmetry(boxes, (Q(2), Q(2)), unary)["separator"]
    if (
        not isinstance(separator, dict)
        or separator.get("normal") != [1, 1]
        or separator.get("gap") != "3"
    ):
        return None
    return separator


def template() -> Contract:
    """Parameter interface for the independent support theorem, even without a caller."""
    types = tuple(
        Hypothesis("$f", label, tuple(s.split()))
        for label, s in (
            ("wph", "wff ph"),
            ("vt", "setvar t"),
            ("cB", "class B"),
            ("cC", "class C"),
            ("vs", "setvar s"),
        )
    )
    given = tuple(
        Hypothesis("$e", f"dtsep.{i}", tuple(f"|- ( ph -> {f} )".split()))
        for i, f in enumerate(("B e. RR", "C e. RR", "B < 3", "C < 3"), 1)
    )
    dv = frozenset((a, b) for a in ("ph", "B", "C") for b in ("s", "t")) | {("s", "t")}
    body = r"|- ( ph -> -. E. s e. RR E. t e. RR ( ( 0 <_ s /\ 0 <_ t /\ ( s + t ) = 1 ) /\ ( ( ( s x. B ) + ( t x. -u 2 ) ) = 2 /\ ( ( s x. -u 2 ) + ( t x. C ) ) = 2 ) ) )"
    return Contract(types + given, tuple(body.split()), dv)


def matches(c: Contract) -> bool:
    f = template()
    return (
        c.conclusion == f.conclusion
        and c.disjoint == f.disjoint
        and [(h.kind, h.formula) for h in c.hypotheses]
        == [(h.kind, h.formula) for h in f.hypotheses]
    )


@dataclass(frozen=True)
class Plan:
    starts: tuple[str, ...]
    joins: dict[str, Row]
    targets: tuple[str, ...]
    projections: tuple[str, ...]
    orbits: dict[str, Row]


def infer(index: CostIndex) -> Plan:
    starts = []
    orbits: dict[str, Row] = {}
    joins: dict[str, Row] = {}
    targets: set[str] = set()
    discovered = from_index(index)
    for label, item in discovered.results.items():
        p = parse(index.entries[label].contract)
        analysis = item["analysis"]
        if not isinstance(analysis, dict):
            continue
        if isinstance(sym := analysis.get("symmetry"), dict):
            orbits[label] = sym
        if (
            analysis["kind"] == "extension"
            and p.prefix == ("A.",) * 4 + ("E.",)
            and p.calls == ((0, 1, 4),)
            and p.guard == (0, 1)
            and p.comparison == (1, 4, 2, 3)
        ):
            # Specialize (a,b) to (X,Y) before moving the start binder inside.
            starts.append(label)
        if analysis["kind"] != "join" or (cert := supports(p)) is None:
            continue
        site, _, boxes = bounds(p)
        if cert != analysis.get("separator"):
            raise ValueError("inconsistent support computation")
        rules = item["exclusion_candidates"]
        available = []
        if isinstance(rules, dict):
            for key in rules:
                c = index.entries[key].contract
                if matches(c) and exclusion(c, p, site, boxes) is not None:
                    targets.add(key)
                    available.append(key)
        joins[label] = dict(
            site=site,
            separator=cert,
            matching=available,
            domains=analysis["domains"],
            coordinatewise=analysis["coordinatewise_feasible"],
            boxes=analysis["boxes"],
        )
    order = tuple(k for k in index.entries if k in targets)
    # Only consider side estimates already in the selected rule's dependency cone.
    cone = set(order)
    for k in reversed(tuple(index.entries)):
        if k in cone:
            cone.update(index.entries[k].cost.dependencies)
    sides = tuple(
        k
        for k, e in index.entries.items()
        if k in cone and e.proof_hash is not None and side(e.contract)
    )
    return Plan(tuple(starts), joins, order, sides, orbits)
