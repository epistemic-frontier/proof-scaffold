"""Reuse a verified derivation only when one substitution reconstructs its DAG."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from ._extraction import Edit, Graph, Layout, Skip, encode, normal
from .cost import CostIndex
from .scopes import Discovery
from .slice import Contract
from .witness import Row


def pools(index: CostIndex, d: Discovery) -> dict[str, tuple[str, ...]]:
    """Keep proved local prerequisites of a reconstructed chart, grouped by disk."""
    db = index.entries
    charts: dict[str, set[str]] = {}
    for name, item in d.results.items():
        analysis, scope = item["analysis"], item["scope"]
        if not isinstance(analysis, dict) or not isinstance(scope, dict):
            continue
        fit = analysis.get("reconstruction")
        if not isinstance(fit, dict):
            continue
        if fit.get("prefix") == "legal":
            charts.setdefault(str(scope["radius_squared"]), set()).add(name)
        elif fit.get("full") == "equivariant_retraction":
            # Keep the whole weighted expression in the pool. The failed
            # prefix is never used to identify its endpoint arguments.
            roots = charts.setdefault(str(scope["radius_squared"]), set())
            roots.add(name)
            guards = item["exclusion_candidates"]
            if isinstance(guards, dict):
                roots.update(guards)
    out = {}
    for square, roots in charts.items():
        near = set(roots)
        for _ in range(3):
            near.update(
                {
                    k
                    for p in near
                    for k in db[p].cost.dependencies
                    if db[k].proof_hash and db[k].contract.conclusion[0] == "|-"
                }
            )
        active = False
        names = []
        for k, e in db.items():
            if k not in near:
                continue
            if any(
                h.kind == "$e"
                and h.formula[2:5] == ("=", "{", "<.")
                and square in h.formula
                for h in e.contract.hypotheses
            ):
                active = True
            if active:
                names.append(k)
        if 1 < len(names) <= 192:
            out["reconstructed_disk_" + square] = tuple(names)
    return out


def match(
    body: Graph, pattern: Graph, at: int, frame: Contract
) -> tuple[int, ...] | None:
    """All occurrences of one formal input must bind to exactly one original node."""
    keys = tuple(h.label for h in frame.hypotheses)
    seen: dict[int, int] = {}
    pending = [(len(pattern) - 1, at)]
    while pending:
        i, j = pending.pop()
        if i in seen:
            if seen[i] != j:
                return None
            continue
        seen[i] = j
        op, x = pattern[i]
        if op in keys:
            continue
        fn, y = body[j]
        if op != fn or len(x) != len(y):
            return None
        pending.extend(zip(x, y, strict=True))
    bindings = {pattern[i][0]: j for i, j in seen.items() if pattern[i][0] in keys}
    if bindings.keys() != set(keys):
        return None
    return tuple(bindings[k] for k in keys)


def _move(
    data: bytes, index: CostIndex, layout: Layout, key: str, before: int
) -> tuple[Edit, ...] | None:
    """Only move an intact, isolated top-level block with already visible dependencies."""
    span = layout.proofs[key]
    end = layout.defined[key]
    if end <= before:
        return ()
    if before >= span.insert:
        return None
    block = data[span.insert : end]
    trailer = re.match(rb"\s+\$\}(?=\s|$)", data[end : end + 256])
    if not trailer or not block.lstrip().startswith(b"${"):
        return None
    tokens = re.sub(rb"\$\(.*?\$\)", b" ", block, flags=re.S).split()
    if (
        tokens.count(b"${") != 1
        or tokens.count(b"$p") != 1
        or any(t in tokens for t in (b"$}", b"$(", b"$[", b"$v", b"$c", b"$f", b"$a"))
    ):
        return None
    e = index.entries[key]
    if any(layout.defined.get(k, len(data)) > before for k in e.cost.dependencies):
        return None
    active = {h.label for endpos, h in layout.globals if endpos <= before}
    if any(h.kind == "$f" and h.label not in active for h in e.contract.hypotheses):
        return None
    last = end + trailer.end()
    return ((span.insert, last, b""), (before, before, data[span.insert : last]))


@dataclass(frozen=True)
class Plan:
    edits: list[Edit]
    trials: dict[str, Row]
    helpers: dict[str, str]


def propose(
    data: bytes,
    index: CostIndex,
    layout: Layout,
    graphs: Mapping[str, Graph],
    groups: dict[str, tuple[str, ...]],
) -> Plan:
    db = index.entries
    edits: list[Edit] = []
    trials: dict[str, Row] = {}
    helpers: dict[str, str] = {}
    reserved: set[str] = set()
    for group in groups.values():
        eligible = [
            k
            for k in group
            if k in graphs and k in layout.proofs and len(graphs[k]) >= 4
        ]
        # A constant affine row is unchanged by either lift. A matching
        # existing proof can also be outside the immediate dependency cone.
        patterns = eligible + [
            k
            for k in graphs
            if k not in group
            and k in layout.proofs
            and db[k].contract.conclusion
            == tuple("|- ( ph -> ( ( S x. A ) + ( T x. A ) ) = A )".split())
        ]
        for caller in eligible:
            if caller in reserved:
                continue
            g = graphs[caller]
            e = db[caller]
            span = layout.proofs[caller]
            try:
                control = encode(db, e.contract, normal(g, {}), True).operations
            except Skip:
                continue
            best = min(control, e.cost.operations)
            chosen = None
            for key in patterns:
                if key in reserved or key == caller or key in e.cost.dependencies:
                    continue
                pat = graphs[key]
                frame = db[key].contract
                sites = {
                    i: (key, a)
                    for i, (k, _) in enumerate(g)
                    if k == pat[-1][0] and (a := match(g, pat, i, frame)) is not None
                }
                if not sites:
                    continue
                move = _move(data, index, layout, key, span.insert)
                if move is None:
                    continue
                try:
                    enc = encode(db, e.contract, normal(g, sites), True)
                except Skip:
                    continue
                if enc.operations < best:
                    chosen = (key, move, enc, len(sites))
                    best = enc.operations
            if chosen is not None:
                key, move, enc, count = chosen
                edits.extend(move)
                edits.append((span.start, span.end, enc.text))
                reserved.update((key, caller))
                helpers[caller] = key
                trials[caller] = dict(
                    rule=key,
                    sites=count,
                    moved=bool(move),
                    before=e.cost.operations,
                    control=control,
                    after=enc.operations,
                )
    return Plan(edits, trials, helpers)
