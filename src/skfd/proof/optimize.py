"""Bounded witness search and shared-cut pricing on actual rule applications."""

from __future__ import annotations

import re
from collections.abc import Collection
from typing import Literal

from ._coordinates import Alternative, Term, Terms
from ._extraction import Layout, Skip
from ._sharing import Sharing, SharingPlan
from .cost import CostIndex, _measure
from .cost_advice import change, impact
from .extract import Extraction, _frozen


def _scope(index: CostIndex, names: set[str], endpoint: str | None) -> dict[str, int]:
    live = names if endpoint is None else names & _frozen(index, [endpoint])
    return {
        "proofs": len(names),
        "operations": sum(index.entries[k].cost.operations for k in names),
        "live_proofs": len(live),
        "live_operations": sum(index.entries[k].cost.operations for k in live),
    }


def _logical_steps(
    data: bytes, layout: Layout, index: CostIndex, names: set[str]
) -> int:
    """Count distinct logical applications and used essentials in ordinary proofs."""
    count = 0
    for name in names:
        span = layout.proofs[name]
        stack: list[int] = []
        nodes: dict[tuple[str, tuple[int, ...]], int] = {}
        essentials = set(index.entries[name].slots)
        for label in data[span.start : span.end].decode().split():
            rule = index.entries.get(label)
            n = len(rule.contract.hypotheses) if rule else 0
            start = len(stack) - n
            key = (label, tuple(stack[start:]))
            del stack[start:]
            if key not in nodes:
                nodes[key] = len(nodes)
                if label in essentials or (
                    rule and rule.contract.conclusion[0] == "|-"
                ):
                    count += 1
            stack.append(nodes[key])
    return count


def _check_inlining(
    data: bytes,
    layout: Layout,
    index: CostIndex,
    roots: dict[str, Term],
    added: list[str],
) -> None:
    """Check every shared proof against the selected, possibly recoordinated tree.

    Calls emitted by SharingPlan pass one leaf per mandatory slot. Flatten
    definitions in dependency order, then compare every caller token by token.
    """
    templates: dict[str, list[str]] = {}
    for name in [*added, *roots]:
        span = layout.proofs[name]
        restored: list[str] = []
        for label in data[span.start : span.end].decode().split():
            if label not in templates:
                restored.append(label)
                continue
            frame = index.entries[label].contract
            start = len(restored) - len(frame.hypotheses)
            values = dict(
                zip((h.label for h in frame.hypotheses), restored[start:], strict=True)
            )
            del restored[start:]
            restored.extend(values.get(k, k) for k in templates[label])
            if len(restored) > 32768:
                raise ValueError("helper expansion exceeds input bound")
        if name in roots:
            if restored != list(roots[name].steps()):
                raise ValueError(f"helper expansion changed selected proof: {name}")
        else:
            templates[name] = restored


def optimize(
    data: bytes,
    *,
    only: Collection[str] | None = None,
    prefix: str | None = None,
    endpoint: str | None = None,
    protect: Collection[str] = (),
    lock: Collection[str] = (),
    sha256: str | None = None,
    sharing: Sharing = "logic",
    max_sites: int = 4,
    max_helpers: int = 50,
    guard: Literal["uniform", "storage"] = "uniform",
    helper_prefix: str = "skopt",
) -> Extraction:
    """Optimize a bounded set of callers. Verify one winner, including all users.

    Only ordinary proof bodies are editable. Compressed, commented, protected
    and unsupported proofs remain in the accounting and verification boundary.
    """
    if any(isinstance(items, (str, bytes)) for items in (only, protect, lock)):
        raise TypeError("expected label collections")
    if (only is None) == (prefix is None) or not (only or prefix):
        raise ValueError("supply a nonempty only list or a project prefix")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", helper_prefix):
        raise ValueError("invalid helper prefix")
    if not 0 <= max_sites <= 8 or not 0 <= max_helpers <= 4096:
        raise ValueError("invalid search bounds")
    if guard not in ("uniform", "storage") or sharing not in ("none", "logic", "all"):
        raise ValueError("invalid optimization policy")
    before = CostIndex.read(data, sha256=sha256)
    entries = before.entries
    scope = (
        set(only)
        if only is not None
        else {
            k
            for k, e in entries.items()
            if k.startswith(prefix or "") and e.proof_hash is not None
        }
    )
    if not scope or any(
        k not in entries or entries[k].proof_hash is None for k in scope
    ):
        raise ValueError("expected existing project proofs")
    if endpoint is not None and endpoint not in scope:
        raise ValueError("endpoint must belong to the project")
    if not set(lock) <= scope:
        raise ValueError("locked proofs must belong to the project")
    frozen = _frozen(before, protect)
    layout = Layout.scan(data)
    terms = Terms(before, layout)
    initial: dict[str, Term] = {}
    candidates: dict[str, Alternative] = {}
    observations: list[dict[str, object]] = []
    skipped: dict[str, str] = {}
    for name, entry in entries.items():
        if name not in scope:
            continue
        span = layout.proofs.get(name)
        if name in frozen:
            skipped[name] = "protected"
        elif name in lock:
            skipped[name] = "locked body"
        elif span is None:
            skipped[name] = "comments or scope"
        elif span.compressed:
            skipped[name] = "compressed"
        elif entry.cost.operations > 32768:
            skipped[name] = "large body"
        elif entry.contract.conclusion[0] != "|-":
            skipped[name] = "syntax"
        else:
            try:
                nodes = terms.decode(name, data[span.start : span.end].decode().split())
            except Skip as exc:
                skipped[name] = str(exc)
                continue
            initial[name] = nodes[-1]
            for option in terms.alternatives(nodes):
                cost = _measure(entries, entry.contract, option.tree.steps())
                delta = change(entry.cost, cost)
                unsafe = bool(
                    delta["axioms_added"]
                    or delta["height_regression"] is not None
                    or delta["work_regression"] is not None
                )
                observations.append(
                    dict(
                        caller=name, **option.evidence, delta=delta, uniform=not unsafe
                    )
                )
                if unsafe and guard == "uniform":
                    continue
                if (
                    name not in candidates
                    or option.tree.size < candidates[name].tree.size
                ):
                    candidates[name] = option
    sites = sorted(
        candidates, key=lambda k: (candidates[k].tree.size - initial[k].size, k)
    )[:max_sites]
    planner = SharingPlan(terms, sharing)
    if sharing != "none" and max_helpers:
        for name, tree in initial.items():
            planner.add(name, tree)
            if name in sites:
                planner.add(name, candidates[name].tree)
    fixed = before.operations - sum(t.size for t in initial.values())
    best = (before.operations, 0, 0)
    selected: list[str] = []
    winner = initial
    cuts: frozenset[int] = frozenset()
    plans = []
    for mask in range(1 << len(sites)):
        chosen = [k for j, k in enumerate(sites) if (mask >> j) & 1]
        roots = {**initial, **{k: candidates[k].tree for k in chosen}}
        price, helpers = planner.price(roots, max_helpers)
        score = (fixed + price, len(helpers), len(chosen))
        plans.append(
            dict(
                callers=chosen,
                helpers=len(helpers),
                operations_delta=score[0] - before.operations,
                unshared_delta=sum(roots[k].size - initial[k].size for k in chosen),
            )
        )
        if score < best:
            best, selected, winner, cuts = score, chosen, roots, helpers
    output, added = planner.render(data, initial, winner, cuts, helper_prefix)
    after = CostIndex.read(output) if output != data else before
    audit = impact(before, after, protect=protect)
    if after.operations != best[0] or after.entries.keys() - entries.keys() != set(
        added
    ):
        raise ValueError("measured artifact differs from the priced plan")
    if guard == "uniform" and audit["regressions"]:
        raise ValueError("uniform guard failed during whole-database replay")
    new_layout = Layout.scan(output) if output != data else layout
    if any(entries[k].proof_hash != after.entries[k].proof_hash for k in lock):
        raise ValueError("a locked proof changed")
    _check_inlining(output, new_layout, after, winner, added)
    report: dict[str, object] = dict(
        inlined_to_selected=True,
        locked=sorted(set(lock)),
        before_sha256=before.sha256,
        after_sha256=after.sha256,
        endpoint=endpoint,
        guard=guard,
        sharing=sharing,
        verified=True,
        before=_scope(before, scope, endpoint),
        after=_scope(after, scope | set(added), endpoint),
        operations_delta=after.operations - before.operations,
        bytes_delta=len(output) - len(data),
        logical_steps_before=_logical_steps(data, layout, before, set(initial)),
        logical_steps_after=_logical_steps(
            output, new_layout, after, set(initial) | set(added)
        ),
        scanned=len(initial),
        skipped=skipped,
        search=dict(terms.stats),
        observations=observations,
        sites=sites,
        omitted_callers=sorted(candidates.keys() - set(sites)),
        plans=plans,
        selected=selected,
        helpers=added,
        regressions=audit["regressions"],
        uniform_risks=audit["uniform_risks"],
        edits=audit["edits"],
    )
    if endpoint:
        report["endpoint_change"] = change(
            entries[endpoint].cost, after.entries[endpoint].cost
        )
    return Extraction(output, report)
