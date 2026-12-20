"""Finite, proof-relevant covers. A combinatorial certificate is advisory.

A row is a possible history. Movements transport *guard predicates* back
to these rows. Neither orbit quotients nor observations replace origin IDs.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations

from .witness import Perm, Row


@dataclass(frozen=True)
class Cell:
    origin: str
    seen: str
    rank: int = 1
    weight: int = 1


@dataclass(frozen=True)
class Rule:
    name: str
    kind: str
    support: frozenset[int]
    evidence: str


@dataclass(frozen=True)
class Action:
    name: str
    cells: Perm
    rules: Perm
    price: int = 1


def heights(rows: Iterable[Cell]) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for row in rows:
        if (
            not row.origin
            or not row.seen
            or any(type(t) is not int or t < 1 for t in (row.rank, row.weight))
        ):
            raise ValueError(
                "nonempty identifiers and positive integer ranks and weights required"
            )
        old, w = out.get(row.origin, (0, row.weight))
        if w != row.weight:
            raise ValueError("origin weight changed")
        out[row.origin] = max(row.rank, old), w
    return out


def potential(rows: Iterable[Cell]) -> int:
    return sum(h * w for h, w in heights(rows).values())


def step(
    before: Sequence[Cell], after: Sequence[Cell], parent: Sequence[int], closed: Rule
) -> Row:
    """Check explicit parent links. Terminal evidence is an external obligation."""
    if (
        len(parent) != len(after)
        or closed.kind != "close"
        or not closed.evidence.strip()
    ):
        raise ValueError("missing links or terminal evidence")
    total = set(range(len(before)))
    if (
        not closed.support <= total
        or not set(parent) <= total
        or set(parent) | closed.support != total
    ):
        raise ValueError("unjustified disappearance or invented parent")
    for child, i in zip(after, parent, strict=True):
        a = before[i]
        if child.origin != a.origin or child.weight != a.weight or child.rank > a.rank:
            raise ValueError("invalid descent")
    x, y = potential(before), potential(after)
    return dict(
        before=x,
        after=y,
        strict=y < x,
        discharged=sorted(total - set(parent)),
        evidence=closed.evidence,
    )


def _perm(p: Perm, n: int) -> bool:
    return len(p) == n and all(type(i) is int for i in p) and set(p) == set(range(n))


def _descend(colors: Sequence[str], p: Perm) -> dict[str, str] | None:
    image: dict[str, str] = {}
    for i, j in enumerate(p):
        if image.setdefault(colors[i], colors[j]) != colors[j]:
            return None
    return image


def _check(rows: Sequence[Cell], rules: Sequence[Rule], a: Action) -> str:
    if not _perm(a.cells, len(rows)) or not _perm(a.rules, len(rules)):
        return "not_bijective"
    if _descend([r.origin for r in rows], a.cells) is None:
        return "origin_split"
    if any(
        (rows[j].rank, rows[j].weight) != (rows[i].rank, rows[i].weight)
        for i, j in enumerate(a.cells)
    ):
        return "weight_or_rank_changed"
    for i, j in enumerate(a.rules):
        if (
            rules[i].kind != rules[j].kind
            or {a.cells[k] for k in rules[i].support} != rules[j].support
        ):
            return "guard_not_covariant"
    return ""


def _words(
    seeds: Sequence[int], actions: Sequence[Action]
) -> dict[int, tuple[str, ...]]:
    # Forward closure is enough for permutations on a finite set.
    words: dict[int, tuple[str, ...]] = {i: () for i in seeds}
    todo = list(words)
    for i in todo:
        for a in actions:
            j = a.rules[i]
            if j not in words:
                words[j] = (*words[i], a.name)
                todo.append(j)
    return words


def _section(
    rows: Sequence[Cell],
    common: dict[str, set[int]],
    reachable: set[int],
    actions: Sequence[Action],
    rules: Sequence[Rule],
    frame_keys: Mapping[str, tuple[str, ...]] | None = None,
) -> Row:
    """Propagate every candidate from an orbit representative around all loops."""

    # A value equality is an additional premise. It never identifies proofs.
    def representatives(s: str, order: Perm) -> tuple[int, ...]:
        if frame_keys is None:
            return order
        result = {}
        first: dict[str, int] = {}
        for i, j in enumerate(order):
            if j in common[s] and j in reachable and rules[j].kind == "frame":
                result[i] = first.setdefault(frame_keys[s][j], i)
            else:
                result[i] = i
        return tuple(result.values())

    identity = tuple(range(len(rules)))
    reps = {s: representatives(s, identity) for s in common}
    edges: list[tuple[dict[str, str], Perm]] = []
    for a in actions:
        image = _descend([r.seen for r in rows], a.cells)
        if image is None:
            return dict(status="action_not_defined_on_observations", generator=a.name)
        if frame_keys is not None and any(
            reps[s] != representatives(image[s], a.rules) for s in common
        ):
            return dict(status="incompatible_frame_equality", generator=a.name)
        edges.append((image, a.rules))
    answer: dict[str, int] = {}
    for s in common:
        if s in answer:
            continue
        for start in sorted(common[s] & reachable):
            labels = {s: start}
            todo = [s]
            ok = True
            for t in todo:
                for f, p in edges:
                    u, j = f[t], p[labels[t]]
                    if j not in common[u] or (
                        u in labels and reps[u][labels[u]] != reps[u][j]
                    ):
                        ok = False
                        break
                    if u not in labels:
                        labels[u] = j
                        todo.append(u)
                if not ok:
                    break
            if ok:
                answer.update(labels)
                break
        else:
            return dict(
                status="obstructed",
                representative=s,
                choices=[rules[i].name for i in sorted(common[s] & reachable)],
            )
    return dict(status="exists", section={s: rules[i].name for s, i in answer.items()})


def solve(
    rows: Sequence[Cell],
    rules: Sequence[Rule],
    seeds: Sequence[int],
    candidates: Sequence[Action],
    *,
    budget: int = 100000,
    frame_keys: Mapping[str, tuple[str, ...]] | None = None,
) -> Row:
    """Exact finite generator and rule selection with a bounded subset search.

    Order objectives by rule count, generator count, generator price, overlap.
    Refuse to claim optimality or impossibility on exhaustion. All input
    evidence names still need independent semantic or kernel verification.
    """
    if (
        not rows
        or not rules
        or len(rows) > 8192
        or len(rules) > 64
        or len(candidates) > 16
    ):
        raise ValueError("outside finite cover limits")
    if (
        not 0 < budget <= 1000000
        or not seeds
        or any(type(i) is not int or not 0 <= i < len(rules) for i in seeds)
    ):
        raise ValueError("bad seeds or budget")
    if len({r.name for r in rules}) != len(rules) or len(
        {a.name for a in candidates}
    ) != len(candidates):
        raise ValueError("ambiguous names")
    if any(not a.name or type(a.price) is not int or a.price < 0 for a in candidates):
        raise ValueError("bad action")
    if any(
        not r.name
        or not r.evidence.strip()
        or r.kind not in ("frame", "close")
        or any(type(i) is not int or not 0 <= i < len(rows) for i in r.support)
        for r in rules
    ):
        raise ValueError("untyped guard or missing evidence")
    phi = potential(rows)
    rejected = {a.name: why for a in candidates if (why := _check(rows, rules, a))}
    good = tuple(a for a in candidates if a.name not in rejected)
    permitted = [
        {j for j, r in enumerate(rules) if i in r.support} for i in range(len(rows))
    ]
    fibres: dict[str, list[int]] = defaultdict(list)
    common: dict[str, set[int]] = {}
    for i, r in enumerate(rows):
        fibres[r.seen].append(i)
        common.setdefault(r.seen, permitted[i].copy()).intersection_update(permitted[i])
    if frame_keys is not None and (
        set(frame_keys) != set(common)
        or any(len(keys) != len(rules) or not all(keys) for keys in frame_keys.values())
    ):
        raise ValueError("frame equality table must cover all observations and rules")
    all_reachable = set(_words(seeds, good))
    bare = [i for i, x in enumerate(permitted) if not x & all_reachable]
    blocked = [s for s, x in common.items() if not x & all_reachable]
    base: Row = dict(
        schema="skfd.observer-cover.v1",
        advisory=True,
        rows=len(rows),
        origins=len(heights(rows)),
        potential=phi,
        rejected=rejected,
        missing=bare,
        blocked_observations=blocked,
    )
    if blocked:
        return dict(**base, status="uncovered" if bare else "indistinguishable")
    full = (1 << len(common)) - 1
    masks = [
        sum(1 << i for i, x in enumerate(common.values()) if j in x)
        for j in range(len(rules))
    ]
    capacity = max(mask.bit_count() for mask in masks)
    lower = (len(common) + capacity - 1) // capacity
    tried = 0
    best: tuple[int, int, int, int, tuple[int, ...], tuple[int, ...]] | None = None
    for k in range(len(good) + 1):
        if best and best[0] == lower and k > best[1]:
            break
        for group in combinations(range(len(good)), k):
            tried += 1
            if tried > budget:
                return dict(**base, status="budget_exhausted", tried=budget)
            gen = tuple(good[i] for i in group)
            orbit = sorted(_words(seeds, gen))
            if any(not allowed.intersection(orbit) for allowed in common.values()):
                continue
            price = sum(a.price for a in gen)
            for n in range(lower, len(orbit) + 1):
                if best and (n, k, price) > best[:3]:
                    break
                for ids in combinations(orbit, n):
                    tried += 1
                    if tried > budget:
                        return dict(**base, status="budget_exhausted", tried=budget)
                    union = 0
                    for j in ids:
                        union |= masks[j]
                    if union == full:
                        cost = (
                            n,
                            k,
                            price,
                            sum(len(rules[j].support) for j in ids),
                            group,
                            ids,
                        )
                        if not best or cost < best:
                            best = cost
    if not best:
        raise AssertionError("full orbit passed coverage but no plan was found")
    n, k, price, raw, group, ids = best
    gen = tuple(good[i] for i in group)
    words = _words(seeds, gen)
    owner = {s: next(j for j in ids if j in x) for s, x in common.items()}
    plans = []
    for j in ids:
        assigned = [i for s in fibres if owner[s] == j for i in fibres[s]]
        selected_rule = rules[j]
        plans.append(
            dict(
                rule=selected_rule.name,
                kind=selected_rule.kind,
                evidence=selected_rule.evidence,
                word=words[j],
                hits=len(selected_rule.support),
                assigned=assigned,
            )
        )
    # Debit only independently closed histories. Frames remain live.
    live = [row for row in rows if rules[owner[row.seen]].kind != "close"]
    return dict(
        **base,
        status="covered",
        tried=tried,
        generators=[a.name for a in gen],
        objective=[n, k, price, raw],
        plan=plans,
        overlap=raw - len(rows),
        assigned_terminal_residual=potential(live),
        equivariance=_section(rows, common, set(words), gen, rules),
        **(
            dict(
                value_equivariance=_section(
                    rows, common, set(words), gen, rules, frame_keys
                )
            )
            if frame_keys is not None
            else {}
        ),
    )


def orbit_cover(rows: Sequence[Cell], seed: Rule, turns: dict[str, Perm]) -> Row:
    """Generate every translated guard of a seed from finite candidate movements."""
    if (
        not rows
        or len(rows) > 8192
        or len(turns) > 16
        or any(not _perm(p, len(rows)) for p in turns.values())
    ):
        raise ValueError("invalid carrier for guard orbit")
    if not seed.support <= set(range(len(rows))):
        raise ValueError("invalid guard")
    todo = [seed.support]
    ids = {seed.support: 0}
    images: dict[str, list[int]] = {name: [] for name in turns}
    for s in todo:
        for name, p in turns.items():
            t = frozenset(p[i] for i in s)
            if t not in ids:
                if len(ids) == 64:
                    return dict(status="orbit_limit", advisory=True)
                ids[t] = len(ids)
                todo.append(t)
            images[name].append(ids[t])
    rules = [
        Rule(f"{seed.name}@{j}", seed.kind, f, seed.evidence)
        for j, f in enumerate(todo)
    ]
    return solve(
        rows,
        rules,
        [0],
        [Action(name, p, tuple(images[name])) for name, p in turns.items()],
    )


def cyclic_lift(n: int, m: int, moves: dict[str, tuple[Perm, int]]) -> Row:
    """Minimal reachable sheets over one connected carrier with additive Z/m transport."""
    from math import gcd

    if not (1 <= n <= 8192 and 1 < m <= 65536 and 0 < len(moves) <= 16) or any(
        not _perm(p, n) or type(d) is not int for p, d in moves.values()
    ):
        raise ValueError("invalid cyclic action")
    distance = {0: 0}
    todo = [0]
    divisor = m
    witness: Row = {}
    for i in todo:
        for name, (p, d) in moves.items():
            j = p[i]
            y = (distance[i] + d) % m
            if j not in distance:
                distance[j] = y
                todo.append(j)
            diff = (y - distance[j]) % m
            if diff and not witness:
                witness = dict(
                    start=i, generator=name, end=j, via_edge=y, via_tree=distance[j]
                )
            divisor = gcd(divisor, diff)
    if len(todo) != n:
        raise ValueError("expected a single orbit")
    return dict(
        modulus=m,
        connected_cells=n,
        section=divisor == m,
        subgroup_step=divisor,
        sheets=m // divisor,
        first_conflict=witness,
        tree_labels=[distance[i] for i in range(n)],
    )


def three_phase(j: Perm, r: Perm) -> Row:
    """Discover constant permutation actions of an edge flip and a ternary turn.

    No coordinates, pentagon flags or phase shifts are given. The orbit of
    (flag 0,start) is the smallest invariant relation containing that pair.
    """
    from itertools import permutations

    n = len(j)
    if (
        not 0 < n <= 8192
        or not _perm(j, n)
        or not _perm(r, n)
        or any(j[j[i]] != i or r[r[r[i]]] != i for i in range(n))
    ):
        raise ValueError("expected involution and ternary turn")
    colors = (0, 1, 2)
    results: list[Row] = []
    solutions: list[Row] = []
    smallest = 3
    for s in permutations(colors):
        if any(s[s[i]] != i for i in colors):
            continue
        for t in permutations(colors):
            if any(t[i] == i for i in colors):
                continue
            unseen = set(colors)
            while unseen:
                todo = [(0, min(unseen))]
                seen = set(todo)
                for v, a in todo:
                    for pair in ((j[v], s[a]), (r[v], t[a])):
                        if pair not in seen:
                            seen.add(pair)
                            todo.append(pair)
                starts = sorted(a for v, a in todo if v == 0)
                if len({v for v, _ in todo}) != n:
                    raise ValueError("expected one flag orbit")
                if len(seen) != n * len(starts):
                    raise AssertionError("nonuniform fiber of a transitive action")
                unseen.difference_update(starts)
                smallest = min(smallest, len(starts))
                results.append(dict(flip=s, turn=t, starts=starts, sheets=len(starts)))
                if len(starts) == 1:
                    solutions.append(
                        dict(flip=s, turn=t, labels=[a for _, a in sorted(todo)])
                    )
    return dict(
        schema="skfd.three-phase.v1",
        flags=n,
        assignments=24,
        components=results,
        min_sheets=smallest,
        sections=solutions,
        section_count=len(solutions),
    )
