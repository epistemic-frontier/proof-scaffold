"""Author against a pinned frame. Compare complete snapshots after refactoring."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import asdict, dataclass
from typing import Literal

from .cost import Cost, CostIndex, Profile, Vector, _measure
from .session import ProofSession
from .slice import Contract, TheoremSlice
from .witness import Witness

Objective = Literal["height", "work", "multiplicity"]


def _priority(
    p: Profile, heights: Vector | None, work: Vector | None, objective: Objective
) -> tuple[int, ...]:
    h, w = p.height(heights), p.expanded(work)
    if objective == "multiplicity":
        return p.excess_uses, max(p.uses, default=0), w, h
    if objective == "work":
        return w, h
    if objective == "height":
        return h, w
    raise ValueError("unknown cost objective")


@dataclass(frozen=True)
class Candidate:
    rpn: tuple[str, ...]
    cost: Cost


def _check(env: TheoremSlice, rpn: tuple[str, ...]) -> None:
    attempt = ProofSession(env).start_attempt()
    attempt.replace_steps(0, 0, rpn, revision=0)
    result = attempt.check()
    if result.status != "accepted_locally":
        raise ValueError(f"{env.target}: invalid proposal ({result.diagnostic})")


def assess(index: CostIndex, env: TheoremSlice, rpn: tuple[str, ...]) -> Candidate:
    """Measure one complete normal proposal in the caller's authoring slice."""
    if env.digest != index.sha256 or env.proof:
        raise ValueError("expected an empty authoring slice of this snapshot")
    frame = Contract.from_active(
        tuple(env.hypotheses.values()), env.conclusion, env.variables, env.disjoint
    )
    target = index.entries[env.target]
    if (
        target.proof_hash is None
        or frame != target.contract
        or any(index.entries[k].contract != c for k, c in env.imports.items())
    ):
        raise ValueError("authoring slice does not match the indexed contracts")
    _check(env, rpn)
    return Candidate(rpn, _measure(index.entries, frame, rpn))


@dataclass(frozen=True)
class RuleFamily:
    """An explicit set of interchangeable derived rules, usable before a target exists."""

    index: CostIndex
    rules: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.rules or len(set(self.rules)) != len(self.rules):
            raise ValueError("supply distinct alternative rules")
        shapes = set()
        for name in self.rules:
            e = self.index.entries.get(name)
            if e is None or e.proof_hash is None or e.contract.conclusion[0] != "|-":
                raise ValueError(f"expected a derived rule: {name}")
            shapes.add(e.contract.anchors("shared").contract_digest)
        if len(shapes) != 1:
            raise ValueError("alternatives must share the ordered logical contract")

    @classmethod
    def discover(
        cls, index: CostIndex, like: str, *, before: str | None = None
    ) -> RuleFamily:
        """Use an authorized prefix. Never search at or after the authoring target."""
        if before is not None and before not in index.entries:
            raise ValueError(f"unknown target: {before}")
        cls(index, (like,))
        base = index.entries[like].contract
        digest = base.anchors("shared").contract_digest
        options = []
        for k, entry in index.entries.items():
            if k == before:
                break
            c = entry.contract
            if (
                entry.proof_hash is not None
                and c.conclusion[0] == "|-"
                and len(c.hypotheses) == len(base.hypotheses)
                and len(c.conclusion) == len(base.conclusion)
                and c.anchors("shared").contract_digest == digest
            ):
                options.append(k)
        if like not in options:
            raise ValueError(f"rule is not visible before {before}: {like}")
        return cls(index, (like, *(k for k in options if k != like)))

    def permitted(self, witness: Witness | None) -> tuple[str, ...]:
        """Filter before scoring. Unannotated alternatives are closed by default."""
        if witness is None:
            return self.rules
        witness.check(self.index.sha256, self.index.entries.keys())
        return tuple(k for k in self.rules if witness.allows(k))

    def rank(
        self,
        *,
        heights: Vector | None = None,
        work: Vector | None = None,
        objective: Objective = "height",
        prefer: str | None = None,
        witness: Witness | None = None,
    ) -> tuple[str, ...]:
        """Rank a single call. The caller still checks visibility, substitution and DV."""

        def key(name: str) -> tuple[tuple[int, ...], bool, str]:
            p = self.index.entries[name].cost.profile
            return _priority(p, heights, work, objective), name != prefer, name

        return tuple(sorted(self.permitted(witness), key=key))


def advise(
    index: CostIndex,
    data: bytes,
    target: str,
    rules: tuple[str, ...],
    *,
    sketch: tuple[str, ...] | None = None,
    heights: Vector | None = None,
    work: Vector | None = None,
    objective: Objective = "height",
    nonincrease: bool = False,
    witness: Witness | None = None,
) -> Mapping[str, Candidate]:
    """Fill selected rule positions in a checked sketch, preserving all other steps.

    Only use explicitly offered, earlier derived rules of one ordered contract.
    The one-call default uses the target's own mandatory labels. No target proof
    is used to generate or rank proposals.
    """
    family = RuleFamily(index, rules)
    entry = index.entries[target]
    if not entry.proof_hash or entry.contract.conclusion[0] != "|-":
        raise ValueError("expected a logical $p target")
    body = (
        sketch
        if sketch is not None
        else (*(h.label for h in entry.contract.hypotheses), rules[0])
    )
    allowed = set(rules)
    if not allowed.intersection(body):
        raise ValueError("no offered rule occurs in the sketch")
    env = TheoremSlice.for_authoring(
        data, target, verified_sha256=index.sha256, references=allowed.union(body)
    )

    def shape(c: Contract) -> str:
        return c.anchors("shared").contract_digest

    if sketch is None and shape(entry.contract) != shape(env.imports[rules[0]]):
        raise ValueError("one-call target has a different contract, supply a sketch")
    initial = assess(index, env, body)
    initial.cost.profile.height(heights)
    initial.cost.profile.expanded(work)
    permitted = family.permitted(witness)
    if not permitted:
        return {}
    # Rejected calls still mark editable slots. They may never re-enter via
    # the original sketch or a nonincrease fallback.
    alternatives = RuleFamily(index, permitted)
    choices: list[str] = []

    def select(label: str, children: tuple[Profile, ...]) -> str:
        if label in allowed and objective == "multiplicity":
            # Two distinct inputs can carry the same outer premise. Compose
            # their actual vectors before counting copies in the target frame.
            def key(name: str) -> tuple[tuple[int, ...], bool, str]:
                rule = index.entries[name].cost.profile
                applied = rule.apply(children, len(entry.slots))
                return _priority(applied, heights, work, objective), name != label, name

            label = min(permitted, key=key)
        elif label in allowed:
            x = tuple(c.height(heights) for c in children)
            y = tuple(c.expanded(work) for c in children)

            label = alternatives.rank(
                heights=x, work=y, objective=objective, prefer=label
            )[0]
        choices.append(label)
        return label

    _measure(index.entries, entry.contract, body, select)
    # Dispatch sees assertion calls only. Keep active hypothesis tokens verbatim.
    calls = iter(choices)
    mixed = tuple(next(calls) if t in index.entries else t for t in body)
    proposals = {
        "sketch": initial,
        **{
            f"only:{r}": assess(
                index, env, tuple(r if t in allowed else t for t in body)
            )
            for r in permitted
        },
        "selected": assess(index, env, mixed),
    }
    if nonincrease:
        # A locally good swap can increase a different input distance. Test
        # complete candidates, including the unchanged sketch as a fallback.
        eligible = (
            c
            for name, c in proposals.items()
            if (name != "sketch" or allowed.intersection(body) <= set(permitted))
            and c.cost.operations <= initial.cost.operations
            and _dominates(c.cost, initial.cost)
        )
        winner = min(
            eligible,
            key=lambda c: _priority(c.cost.profile, heights, work, objective),
            default=None,
        )
        if winner is None:
            return {}
        proposals["selected"] = winner
    return proposals


def _dominates(new: Cost, old: Cost) -> bool:
    return (
        new.axioms <= old.axioms
        and new.profile.regression(old.profile) is None
        and new.profile.regression(old.profile, work=True) is None
    )


def reuse_rule(
    index: CostIndex,
    target: str,
    *,
    allowed: Collection[str] | None = None,
    nonincrease: bool = False,
    witness: Witness | None = None,
) -> str | None:
    """Find a shorter one-call replacement under a conservative, uniform policy.

    This is a shortlist of one. Use advise to materialize and check its RPN.
    """
    if witness is not None:
        witness.check(index.sha256, index.entries.keys())
    goal = index.entries[target]
    if goal.proof_hash is None or goal.contract.conclusion[0] != "|-":
        raise ValueError("expected a logical $p target")
    width = len(goal.contract.hypotheses)
    if width + 1 >= goal.cost.operations:
        return None
    shape = goal.contract.anchors("shared").contract_digest
    old = goal.cost.profile
    options: list[tuple[int, int, int, str]] = []
    for k, e in index.entries.items():
        if k == target:
            break
        if (
            e.proof_hash is None
            or (allowed is not None and k not in allowed)
            or (witness is not None and not witness.allows(k))
            or len(e.contract.hypotheses) != width
            or (
                not nonincrease
                and (
                    e.cost.axioms != goal.cost.axioms or e.cost.profile.uses != old.uses
                )
            )
            or e.contract.anchors("shared").contract_digest != shape
        ):
            continue
        q = e.cost.profile
        if _dominates(e.cost, goal.cost):
            options.append((q.excess_uses, q.work, q.height(), k))
    return min(options)[3] if options else None


def _witness(
    new: Profile, old: Profile, *, work: bool = False
) -> dict[str, object] | None:
    values = new.regression(old, work=work)
    if values is None:
        return None
    evaluate = Profile.expanded if work else Profile.height
    return {
        "inputs": values,
        "before": evaluate(old, values),
        "after": evaluate(new, values),
    }


def change(old: Cost, new: Cost) -> dict[str, object]:
    """Distinguish formal input witnesses from observed changes to consumers."""
    p, q = old.profile, new.profile
    return {
        "height_zero_delta": q.height() - p.height(),
        "work_zero_delta": q.work - p.work,
        "operations_delta": new.operations - old.operations,
        "height_regression": _witness(q, p),
        "work_regression": _witness(q, p, work=True),
        "uses_changed": q.uses != p.uses,
        "uses_before": p.uses,
        "uses_after": q.uses,
        "uses_delta": tuple(b - a for a, b in zip(p.uses, q.uses, strict=True)),
        "axioms_added": sorted(new.axioms - old.axioms),
        "axioms_removed": sorted(old.axioms - new.axioms),
        "dependencies_added": sorted(new.dependencies - old.dependencies),
        "dependencies_removed": sorted(old.dependencies - new.dependencies),
    }


def describe(
    cost: Cost, heights: Vector | None = None, work: Vector | None = None
) -> dict[str, object]:
    return {
        "profile": asdict(cost.profile),
        "excess_uses": cost.profile.excess_uses,
        "height": cost.profile.height(heights),
        "expanded_work": cost.profile.expanded(work),
        "operations": cost.operations,
        "axioms": sorted(cost.axioms),
        "dependencies": sorted(cost.dependencies),
    }


def impact(
    before: CostIndex, after: CostIndex, *, protect: Collection[str] = ()
) -> dict[str, object]:
    """Freeze every existing assertion. Charge added $p helpers once per artifact."""
    old, new = before.entries, after.entries
    if missing := set(protect) - old.keys():
        raise ValueError(f"unknown protected labels: {sorted(missing)}")
    added = new.keys() - old.keys()
    if old.keys() - new.keys():
        raise ValueError("removed assertions")
    if any(new[k].proof_hash is None for k in added):
        raise ValueError("new axiom")
    changed: set[str] = set()
    for k, a in old.items():
        b = new[k]
        if (a.proof_hash is None) != (b.proof_hash is None) or a.contract != b.contract:
            raise ValueError(f"changed declaration or frame: {k}")
        if a.proof_hash != b.proof_hash or a.cost != b.cost:
            changed.add(k)
    # Root edits are identified by proof tokens. A cost-only difference is
    # inherited, unless the same tokens resolve differently in a changed scope.
    roots = {k for k in changed if old[k].proof_hash != new[k].proof_hash}
    callers: dict[str, set[str]] = defaultdict(set)
    for db in (old, new):
        for label, entry in db.items():
            for parent in entry.cost.dependencies:
                callers[parent].add(label)
    affected = changed | added
    pending = list(affected)
    while pending:
        for name in callers[pending.pop()] - affected:
            affected.add(name)
            pending.append(name)
    if conflict := set(protect) & affected:
        raise ValueError(f"protected derivations affected: {sorted(conflict)}")
    rows = {
        k: {
            "edited": k in roots,
            "slots": old[k].slots,
            "height_zero_before": old[k].cost.profile.height(),
            "work_zero_before": old[k].cost.profile.work,
            **change(old[k].cost, new[k].cost),
        }
        for k in sorted(affected - added)
    }
    risks = [
        k
        for k, row in rows.items()
        if row["height_regression"] is not None
        or row["work_regression"] is not None
        or row["uses_changed"]
        or row["axioms_added"]
        or row["axioms_removed"]
    ]
    return {
        "uniform_risks": risks,
        # The work witness already tests every coefficient independently.
        "regressions": [
            k
            for k in risks
            if rows[k]["height_regression"] is not None
            or rows[k]["work_regression"] is not None
            or rows[k]["axioms_added"]
        ],
        "before_sha256": before.sha256,
        "after_sha256": after.sha256,
        "bytes_delta": after.size - before.size,
        "operations_delta": after.operations - before.operations,
        "added_proofs": {k: describe(new[k].cost) for k in sorted(added)},
        "edits": sorted(roots),
        "affected": rows,
    }
