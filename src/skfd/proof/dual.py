"""Compile local dual witnesses. Publication of edits requires full verified replay."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace

from ._dual_plan import Plan, helpers, infer, matches, side, template
from ._dual_returns import binder, returns
from ._scope_syntax import relevant
from ._reynolds import sharp_margin
from ._dual_rpn import RPN, Term
from ._dual_study import extension_study, support_study
from ._orbit_study import averaged_support, pair_obstruction, fixed_challenges
from ._dual_sum import side_proof, sum_proof
from ._extraction import (
    Collector,
    Edit,
    Encoding,
    Graph,
    Layout,
    Skip,
    encode,
    normal,
    splice,
)
from .cost import Cost, CostIndex, _measure
from .cost_advice import impact
from .slice import Contract
from .witness import Row


@dataclass(frozen=True)
class Result:
    data: bytes
    study: bytes
    report: Row


def _retain(c: Contract) -> bool:
    return len(c.conclusion) > 15 and (
        relevant(c)
        or binder(c)
        or side(c)
        or (c.conclusion[:6] == ("|-", "(", "ph", "->", "-.", "E.") and matches(c))
    )


def _routes(
    index: CostIndex, plan: Plan, key: str, r: RPN
) -> Iterator[tuple[str, Term]]:
    c = index.entries[key].contract
    earlier = helpers(index, key)
    if key in plan.projections:
        yield "closed_sign", side_proof(r, c, earlier)
        yield "deduced_sign", side_proof(r, c, earlier, short=True)
        return
    yield "support_one", sum_proof(r, c, tight=True)
    for k, entry in index.entries.items():
        if k == key:
            break
        if k in plan.projections:
            if any(
                key in info["matching"]
                and plan.orbits.get(label, {}).get("basis") == [[1, 1]]
                for label, info in plan.joins.items()
                if isinstance(info["matching"], list)
            ):
                yield (
                    f"orbit_support_three/{k}",
                    sum_proof(
                        r,
                        c,
                        tight=False,
                        side=k,
                        helpers=earlier,
                        short=True,
                        exchange=True,
                    ),
                )
            for short in (False, True):
                yield (
                    f"support_three/{k}/" + ("short" if short else "ordinary"),
                    sum_proof(r, c, tight=False, side=k, helpers=earlier, short=short),
                )
        if (
            k in index.entries[key].cost.dependencies
            and len(entry.slots) == 9
            and entry.contract.conclusion[:5] == ("|-", "(", "ph", "->", "-.")
        ):
            try:
                proof = sum_proof(r, c, tight=False, via=k)
            except ValueError:
                continue
            yield f"reuse/{k}", proof


def _reasons(a: Cost, b: Cost, control: int) -> list[str]:
    checks = {
        "height": a.profile.regression(b.profile) is not None,
        "expanded_work": a.profile.regression(b.profile, work=True) is not None,
        "new_axioms": bool(a.axioms - b.axioms),
        "stored_size": a.operations >= b.operations,
        "same_encoder": a.operations >= control,
    }
    return [k for k, v in checks.items() if v]


def _rewrite(
    index: CostIndex, layout: Layout, plan: Plan, graphs: Mapping[str, Graph]
) -> tuple[list[Edit], dict[str, Row]]:
    entries = dict(index.entries)
    edits = []
    trials: dict[str, Row] = {}
    extensions = set(plan.starts)
    for target in plan.starts:
        extensions.update(
            d
            for d in index.entries[target].cost.dependencies
            if binder(index.entries[d].contract)
        )
    eligible = extensions | set(plan.projections) | set(plan.targets)
    for k in (name for name in index.entries if name in eligible):
        if k not in layout.proofs or k not in graphs:
            continue
        old = entries[k]
        try:
            baseline = encode(
                entries, old.contract, normal(graphs[k], {}), True
            ).operations
        except Skip:
            continue
        candidates: dict[str, Row] = {}
        best: tuple[Encoding, Cost, str] | None = None
        routes = (
            returns(
                entries,
                old.contract,
                graphs[k],
                fixed_base=k in plan.starts and k in plan.orbits,
            )
            if k in extensions
            else _routes(index, plan, k, RPN(entries))
        )
        for mode, t in routes:
            if t.formula != old.contract.conclusion:
                raise ValueError("invalid proof target")
            enc = encode(entries, old.contract, t.proof, True)
            cost = replace(
                _measure(entries, old.contract, t.proof), operations=enc.operations
            )
            guards = _reasons(cost, old.cost, baseline)
            candidates[mode] = dict(
                operations=enc.operations,
                uses=cost.profile.uses,
                work_delta=cost.profile.work - old.cost.profile.work,
                height_delta=cost.profile.height() - old.cost.profile.height(),
                rejected=guards,
            )
            if not guards and (best is None or enc.operations < best[0].operations):
                best = enc, cost, mode
        trials[k] = dict(
            before=old.cost.operations,
            uses=old.cost.profile.uses,
            control=baseline,
            candidates=candidates,
            chosen=best[2] if best else None,
        )
        if best is not None:
            enc, cost, _ = best
            entries[k] = replace(old, cost=cost)
            span = layout.proofs[k]
            edits.append((span.start, span.end, enc.text))
    return edits, trials


def _draft(data: bytes, index: CostIndex, graphs: Mapping[str, Graph]) -> Result:
    plan = infer(index)
    study = b""
    r = RPN(index.entries)
    layout = Layout.scan(data)
    if plan.starts:
        study += extension_study(r, layout)
    if plan.joins:
        frame = template()
        study += support_study(r, frame, sum_proof(r, frame, tight=True))
    if any(label in plan.orbits for label in plan.starts):
        study += pair_obstruction(r, layout) + fixed_challenges(r, layout)
    if any(plan.orbits.get(k, {}).get("basis") == [[1, 1]] for k in plan.joins):
        study += averaged_support(r, layout)
    edits, trials = _rewrite(index, layout, plan, graphs)
    return Result(
        splice(data, edits),
        study,
        dict(
            schema="skfd.dual.v1",
            extensions=plan.starts,
            orbits=plan.orbits,
            optimal_margins={k: sharp_margin(v) for k, v in plan.orbits.items()},
            joins=plan.joins,
            trials=trials,
        ),
    )


def compile_duals(data: bytes, *, sha256: str | None = None) -> Result:
    """Verify both databases. Study statements are checked after, and priced apart from, edits."""
    meter = Collector(retain=_retain)
    index = CostIndex._checked(data, sha256, meter)
    graphs = meter.graphs
    del meter
    draft = _draft(data, index, graphs)
    merged = (
        CostIndex.read(draft.data + draft.study)
        if draft.study or draft.data != data
        else index
    )
    existing = {k: merged.entries[k] for k in index.entries}
    after = CostIndex(hashlib.sha256(draft.data).hexdigest(), len(draft.data), existing)
    report = impact(index, after)
    extra = merged.entries.keys() - existing.keys()
    if report["regressions"] or any(
        merged.entries[k].proof_hash is None for k in extra
    ):
        raise ValueError("dual replay refused an unsafe change")
    if report["edits"] and after.operations >= index.operations:
        raise ValueError("dual replay did not save operations")
    return Result(
        draft.data,
        draft.study,
        dict(
            draft.report,
            impact=report,
            mmverify=True,
            study_sha256=hashlib.sha256(draft.study).hexdigest(),
            joint_sha256=merged.sha256,
            study_operations={
                k: merged.entries[k].cost.operations for k in sorted(extra)
            },
        ),
    )
