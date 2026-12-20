"""Exact local tests and joins for the disk/interval scope reader."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from fractions import Fraction as Q
from itertools import combinations, product
from math import isqrt, prod
from typing import TypeAlias

from . import _reynolds as avg
from ._equivariant import axis_lift, antipodes
from ._scope_syntax import Call, Point, Problem, require
from .witness import Frame, Row, _affine, _chart

Segment: TypeAlias = tuple[Point, Point, Point]
Box: TypeAlias = list[tuple[Q, Q]]
JOINT = ((0, 1),)


def dot(p: Point, q: Point) -> Q:
    return p[0] * q[0] + p[1] * q[1]


def literals(problem: Problem) -> set[Point]:
    return {p for call in problem.calls for p in call if not isinstance(p, int)}


def resolve(call: Call, values: tuple[Point, ...] = ()) -> Segment:
    p, m, q = (values[t] if isinstance(t, int) else t for t in call)
    return p, m, q


def show(p: Point) -> tuple[str, str]:
    return str(p[0]), str(p[1])


def frame(seg: Segment) -> Frame:
    return list(zip(*seg, strict=True))


def check(problem: Problem, seg: Segment) -> tuple[bool, list[Row]]:
    data = frame(seg)
    probes = [_affine([(*data[j], Q(1)) for j in block]) for block in problem.blocks]
    return all(ok for ok, _ in probes), [r for _, r in probes]


def compare(first: Segment, second: Segment) -> Row:
    """Optional diagonal identification of two different lexical scopes."""
    f, g = frame(first), frame(second)
    ok, common = _affine([(*row, Q(1)) for row in f + g])
    if ok:
        return dict(mode="literal", weights=common["weights"])
    scale = _chart(f, g)
    if scale is not None:
        ok, root = _affine([(*r, Q(1)) for r in f] + [(*r, scale) for r in g])
        if ok:
            return dict(
                mode="transport",
                factor=str(scale),
                root=root["weights"],
                local=_affine([(*r, Q(1)) for r in g])[1]["weights"],
            )
    return dict(mode="separate", literal_conflict=common["obstruction"])


def _metric(square: int, p: Point, q: Point) -> Q:
    return (square - dot(p, q)) ** 2 / ((square - dot(p, p)) * (square - dot(q, q)))


def _disjoint(a: Point, m: Point, b: Point) -> str:
    u = (a[0] - m[0], a[1] - m[1])
    v = (b[0] - m[0], b[1] - m[1])
    if u[0] * v[1] != u[1] * v[0]:
        return "transverse_rays"
    return "opposite_rays" if dot(u, v) < 0 else "unresolved"


def extensions(problem: Problem, seeds: set[Point]) -> Row:
    """Test partial uniformization over the start, holding other inputs fixed."""
    require(
        problem.blocks == JOINT and not problem.negative and len(problem.calls) == 1
    )
    p, m, q = problem.calls[0]
    require(isinstance(p, int) and isinstance(m, int) and isinstance(q, int))
    require(len(problem.comparison) == 4 and problem.comparison[:2] == (m, q))
    require(
        problem.guard in ((p, m), (m, p))
        and len({p, m, q, *problem.comparison[2:]}) == 5
    )
    assert isinstance(p, int) and isinstance(q, int)
    n = problem.prefix
    require(
        len(n) == 5
        and n.count("A.") == 4
        and n[q] == "E."
        and (q == 4 or (q == 3 and p == 4)),
        "unsupported quantifier order",
    )
    require(1 <= len(seeds) <= 10, "no or too many ground points")
    grid = sorted(
        seeds
        | {((x[0] + y[0]) / 2, (x[1] + y[1]) / 2) for x, y in combinations(seeds, 2)}
    )
    square = problem.square
    targets: dict[Q, tuple[Point, Point]] = {}
    for x, y in product(sorted(seeds), repeat=2):
        targets.setdefault(_metric(square, x, y), (x, y))
    counts: Counter[str] = Counter()
    examples: dict[str, Row] = {}
    # Group by the numeric distance requested, with a fixed reference pair
    # for each distance. An absent endpoint on the finite grid is unknown.
    transports = []
    for mid in sorted(seeds):
        fibers: dict[Q, dict[Point, set[Point]]] = defaultdict(lambda: defaultdict(set))
        for end in grid:
            d = _metric(square, mid, end)
            if d not in targets:
                continue
            for start in grid:
                if start != mid and check(problem, (start, mid, end))[0]:
                    fibers[d][start].add(end)
        for d in sorted(targets):
            choices = fibers[d]
            counts["covered_inputs"] += len(choices)
            counts["unsampled_or_empty"] += len(grid) - 1 - len(choices)
            for a, b in combinations(sorted(choices), 2):
                endpoints = sorted(choices[a] & choices[b])
                base = dict(
                    starts=[show(a), show(b)],
                    through=show(mid),
                    distance=str(d),
                    reference=[show(x) for x in targets[d]],
                )
                if not endpoints:
                    # Nonzero length forces a positive displacement on the
                    # opposite ray. Distinct rays are disjoint off the centre.
                    kind = _disjoint(a, mid, b) if d != 1 else "unresolved"
                    counts[kind] += 1
                    examples.setdefault(
                        kind,
                        dict(
                            **base, individual=[show(min(choices[x])) for x in (a, b)]
                        ),
                    )
                    continue
                end = endpoints[0]
                action = compare((a, mid, end), (b, mid, end))
                mode = str(action["mode"])
                counts[mode] += 1
                result = dict(**base, endpoint=show(end), **action)
                examples.setdefault(mode, result)
                if mode == "transport":
                    transports.append(result)
    orbit = extension_symmetry(problem, seeds, common=q < p)
    return dict(
        kind="extension",
        reconstruction=orbit.pop("reconstruction") if orbit else None,
        symmetry=orbit,
        common_endpoint="required" if q < p else "optional",
        uniform_obstruction=bool(counts["opposite_rays"] or counts["transverse_rays"]),
        empty_layer="endpoint"
        if q < p and (counts["opposite_rays"] or counts["transverse_rays"])
        else None,
        seed_points=len(seeds),
        grid_points=len(grid),
        distances=list(map(str, sorted(targets))),
        counts=dict(counts),
        examples=examples,
        transports=transports[:32],
    )


def _bounds(problem: Problem, calls: list[Call]) -> Box:
    # Closed *outer* bounds, even when the disk boundary is excluded.
    radius = Q(isqrt(problem.square - 1) + 1)
    box = [(-radius, radius)] * 2
    for call in calls:
        p, m, q = call
        if isinstance(p, int):
            p, q = q, p
        require(
            not isinstance(p, int) and not isinstance(m, int) and isinstance(q, int),
            "expected one variable endpoint",
        )
        assert not isinstance(p, int) and not isinstance(m, int)
        for axis, (u, v) in enumerate(zip(p, m, strict=True)):
            lo, hi = box[axis]
            if u < v:
                lo = max(lo, v)
            elif u > v:
                hi = min(hi, v)
            elif p != m and problem.blocks == JOINT:
                # Another coordinate forces nonzero endpoint weight.
                lo = hi = v
                require(box[axis][0] <= v <= box[axis][1], "empty point bounds")
            require(lo <= hi, "empty point bounds")
            box[axis] = (lo, hi)
    return box


def extension_symmetry(
    problem: Problem, seeds: set[Point], *, common: bool = False
) -> Row | None:
    """Probe antipodes with centre 0 and the same scalar radius in both fibers."""
    origin = (Q(0), Q(0))
    if origin not in seeds or problem.blocks != JOINT:
        return None
    candidates = sorted(
        p
        for p in seeds
        if p != origin and (-p[0], -p[1]) in seeds and dot(p, p) < problem.square
    )
    if not candidates:
        return None
    a = candidates[0]
    b = (-a[0], -a[1])
    if not all(check(problem, seg)[0] for seg in ((a, origin, b), (b, origin, a))):
        return None
    # On the disk D(0,u) = R^2/(R^2-|u|^2). The origin between u,z
    # forces an opposite ray. Equal nonzero radii then force z=-u.
    d = _metric(problem.square, a, origin)
    if d <= 1 or _metric(problem.square, origin, b) != d:
        return None
    plane = tuple(g for g in avg.plane() if avg.act(g, a) in (a, b))
    moves = []
    for g in plane:
        shifted = tuple(i + 2 if i > 0 else i - 2 for i in g)
        moves.append(g + shifted if avg.act(g, a) == a else shifted + g)
    group = tuple(moves)
    r = Q(isqrt(problem.square - 1) + 1)
    diagonal = tuple((i, j, i, j) for i, j in product((-r, r), repeat=2))
    independent = b + a
    proof = avg.separate(group, (diagonal,), independent)
    return dict(
        kind="antipodal_pair",
        reconstruction=antipodes(a, b, common),
        starts=[show(a), show(b)],
        through=show(origin),
        metric=str(d),
        single_group=[list(g) for g in plane],
        single_fixed_dimension=len(avg.basis(plane, 2)),
        single_average=avg.show(avg.mean(plane, b)),
        independent=avg.show(independent),
        paired_average=avg.show(avg.mean(group, independent)),
        diagonal=proof,
        restriction="common_endpoint_only",
    )


def join_symmetry(boxes: list[Box], m: Point, unary: list[list[Call]]) -> Row:
    """Check the action on unary constraints, bound vertices and endpoint slots."""
    parts = tuple(tuple(sorted(set(product(*box)))) for box in boxes)

    def rows(calls: list[Call], g: avg.Move) -> list[tuple[avg.Vector, avg.Vector]]:
        pairs = []
        for a, y, b in calls:
            x = b if isinstance(a, int) else a
            assert not isinstance(x, int) and not isinstance(y, int)
            pairs.append((avg.act(g, x), avg.act(g, y)))
        return sorted(pairs)

    signatures = [rows(c, (1, 2)) for c in unary]
    lifts = []
    for g in avg.plane():
        if avg.act(g, m) != m:
            continue
        for swap in (0, 1):
            if all(
                rows(unary[i], g) == signatures[i ^ swap]
                and {avg.act(g, p) for p in parts[i]} == set(parts[i ^ swap])
                for i in range(2)
            ):
                lifts.append((g, swap))
    group = tuple(dict.fromkeys(g for g, _ in lifts))
    proof = avg.separate(group, parts, m)
    proof["endpoint_action"] = [
        dict(coordinates=list(g), permutation=[swap, 1 - swap]) for g, swap in lifts
    ]
    return proof


def _candidates(
    problem: Problem, calls: list[Call], box: Box, mesh: int
) -> list[Point]:
    ranges = [range(int(lo * mesh), int(hi * mesh) + 1) for lo, hi in box]
    require(len(ranges[0]) * len(ranges[1]) <= 50000, "point grid budget exceeded")
    result = []
    for x, y in product(*ranges):
        if x * x + y * y >= problem.square * mesh**2:
            continue
        p = (Q(x, mesh), Q(y, mesh))
        if all(check(problem, resolve(call, (p, p)))[0] for call in calls):
            result.append(p)
    return result


def _conflict(rows: Iterable[Row]) -> str:
    for row in rows:
        conflict = row["obstruction"]
        if isinstance(conflict, dict):
            return str(conflict["reason"])
    raise ValueError("missing conflict")


def _deletions(problem: Problem) -> list[Row]:
    """Certify irreducibility by positive solutions, never by a failed search."""
    proofs: list[Row] = []
    points = sorted(literals(problem))
    for removed in range(len(problem.calls)):
        for a, b in product(points, repeat=2):
            keep = [
                check(problem, resolve(c, (a, b)))
                for j, c in enumerate(problem.calls)
                if j != removed
            ]
            if all(ok for ok, _ in keep):
                proofs.append(
                    dict(
                        removed=removed,
                        points=[show(a), show(b)],
                        witnesses=[[r["weights"] for r in rows] for _, rows in keep],
                    )
                )
                break
    return proofs


def bounds(problem: Problem) -> tuple[int, list[list[Call]], list[Box]]:
    """Order constraints by support, retaining original occurrence IDs."""
    require(
        problem.prefix == ("E.", "E.") and not problem.guard and not problem.comparison
    )
    unary: list[list[Call]] = [[], []]
    links = []
    for i, call in enumerate(problem.calls):
        deps = [t for t in call if isinstance(t, int)]
        if len(deps) == 1:
            unary[deps[0]].append(call)
        else:
            links.append(i)
    require(len(links) == 1 and all(unary), "expected one binary join")
    site = links[0]
    p, m, q = problem.calls[site]
    require(
        {p, q} == {0, 1} and not isinstance(m, int), "expected a literal through point"
    )
    return site, unary, [_bounds(problem, calls) for calls in unary]


def join(problem: Problem, mesh: int) -> Row:
    """Semijoin unary constraints first, independent of conjunct order."""
    site, unary, boxes = bounds(problem)
    relation = problem.calls[site]
    m = relation[1]
    assert not isinstance(m, int)
    symmetry = join_symmetry(boxes, m, unary) if problem.blocks == JOINT else None
    sep = symmetry["separator"] if symmetry is not None else None
    # Avoid a huge search after a scope split. A concrete integer solution
    # still proves existence, and no failed sample is a negative proof.
    if prod(int((hi - lo) * mesh) + 1 for box in boxes for lo, hi in box) > 50000:
        mesh = 1
    pools = [
        _candidates(problem, calls, box, mesh)
        for calls, box in zip(unary, boxes, strict=True)
    ]
    require(len(pools[0]) * len(pools[1]) <= 50000, "join budget exceeded")
    reasons: Counter[str] = Counter()
    coordinatewise = 0
    examples: dict[str, Row] = {}
    # At most two coordinate witnesses per block are needed as a certificate.
    for values in product(*pools):
        segment = resolve(relation, values)
        ok, rows = check(problem, segment)
        if all(_affine([(*row, Q(1))])[0] for row in frame(segment)):
            coordinatewise += 1
        reason = "feasible" if ok else _conflict(rows)
        reasons[reason] += 1
        if reason not in examples:
            examples[reason] = dict(
                points=[show(v) for v in values],
                blocks=rows,
                earlier=[
                    check(problem, resolve(call, values))[1]
                    for i, call in enumerate(problem.calls)
                    if i != site
                ],
            )
    require(not (sep and reasons["feasible"]), "inconsistent separator")
    deletions = _deletions(problem) if sep else []
    return dict(
        kind="join",
        reconstruction=axis_lift(problem.square, unary, m)
        if symmetry is not None
        else None,
        symmetry=symmetry,
        site=site,
        mesh=mesh,
        domains=list(map(len, pools)),
        coordinatewise_feasible=coordinatewise,
        boxes=[[[str(a), str(b)] for a, b in box] for box in boxes],
        separator=sep,
        deletions=deletions,
        minimal_obstruction=bool(sep and len(deletions) == len(problem.calls)),
        counts=dict(reasons),
        examples=examples,
        status="witness" if reasons["feasible"] else "separated" if sep else "unknown",
        empty_layer="weights" if sep and all(pools) else None,
    )
