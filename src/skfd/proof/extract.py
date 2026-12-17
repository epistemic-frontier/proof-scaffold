"""Conservative extraction of repeated open subderivations in checked Metamath."""

from __future__ import annotations

import subprocess
from collections import Counter, defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory

from ._extraction import (
    Collector,
    Edit,
    Encoding,
    Graph,
    Layout,
    Skip,
    check_result,
    encode,
    normal,
    splice,
)
from ._patterns import Abstractor, Fragment, Site, mine
from .cost import CostIndex, Entry
from .slice import Contract, Formula, fingerprint


def _family(frame: Contract) -> str:
    """Conservative duplicate filter, invariant under variable and premise order.

    Collapse parameters absent from the conclusion to their type. Ignore DVs.
    False positives discard opportunities, never permit an extra duplicate.
    """
    types = {h.formula[1]: h.formula[0] for h in frame.hypotheses if h.kind == "$f"}
    order: dict[str, int] = {}
    for t in frame.conclusion:
        if t in types:
            order.setdefault(t, len(order))

    def signature(f: Formula) -> tuple[tuple[str, int], ...]:
        return tuple((types[t], order.get(t, -1)) if t in types else (t, -2) for t in f)

    return fingerprint(
        [
            signature(frame.conclusion),
            sorted(signature(h.formula) for h in frame.hypotheses if h.kind == "$e"),
        ]
    )


@dataclass(frozen=True)
class _Rewrite:
    label: str
    start: int
    end: int
    original: int
    control: Encoding
    new: Encoding

    @property
    def edit(self) -> Edit:
        return self.start, self.end, self.new.text


@dataclass(frozen=True)
class _Plan:
    fragment: Fragment
    family: str
    declaration: bytes
    definition_ops: int
    changes: tuple[_Rewrite, ...]

    @property
    def net(self) -> int:
        return (
            sum(
                min(c.original, c.control.operations) - c.new.operations
                for c in self.changes
            )
            - self.definition_ops
        )

    @property
    def byte_gain(self) -> int:
        return sum(c.end - c.start - len(c.new.text) for c in self.changes) - len(
            self.declaration
        )

    @property
    def edits(self) -> list[Edit]:
        point = self.fragment.insert
        return [(point, point, self.declaration), *(c.edit for c in self.changes)]

    def describe(self) -> dict[str, object]:
        f = self.fragment
        return {
            "label": f.name,
            "statement": f.frame.conclusion,
            "parameters": [h.formula for h in f.frame.hypotheses if h.kind == "$f"],
            "premises": [h.formula for h in f.frame.hypotheses if h.kind == "$e"],
            "disjoint": sorted(f.frame.disjoint),
            "logical_rules": f.rules,
            "normal_proof": f.proof,
            "declaration": self.declaration.decode("ascii"),
            "definition_operations": self.definition_ops,
            "definition_bytes": len(self.declaration),
            "callers": len(self.changes),
            "caller_operations_before": sum(c.original for c in self.changes),
            "caller_operations_reencoded": sum(
                c.control.operations for c in self.changes
            ),
            "caller_operations_after": sum(c.new.operations for c in self.changes),
            "net_operations_floor": self.net,
            "bytes_saved": self.byte_gain,
            "changes": [
                {
                    "label": c.label,
                    "before": c.original,
                    "reencoded": c.control.operations,
                    "after": c.new.operations,
                }
                for c in self.changes
            ],
        }


def _price(
    part: Fragment,
    family: str,
    sites: list[Site],
    graphs: Mapping[str, Graph],
    layout: Layout,
    entries: Mapping[str, Entry],
    controls: dict[str, Encoding],
    shrink_bytes: bool,
) -> _Plan:
    """Rewrite each caller once. Enclosing matches consume nested ones naturally."""
    arity = len(part.frame.hypotheses)
    encoded = min(
        (encode(entries, part.frame, part.proof, mode) for mode in (False, True)),
        key=lambda e: (e.operations, len(e.text)),
    )
    by_label: dict[str, dict[int, tuple[str, tuple[int, ...]]]] = defaultdict(dict)
    for row, (k, i) in enumerate(sites):
        by_label[k][i] = (part.name, tuple(col[row] for col in part.columns))
    changes = []
    for k, mapping in by_label.items():
        span = layout.proofs[k]
        original = entries[k].cost.operations
        if original <= arity + 1:
            continue
        frame = entries[k].contract
        try:
            if k not in controls:
                controls[k] = encode(
                    entries, frame, normal(graphs[k], {}), span.compressed
                )
            new = encode(
                entries,
                frame,
                normal(graphs[k], mapping),
                span.compressed,
                part.name,
                arity,
            )
        except Skip:
            continue
        if new.operations >= min(original, controls[k].operations):
            continue
        if shrink_bytes and len(new.text) >= span.end - span.start:
            continue
        changes.append(_Rewrite(k, span.start, span.end, original, controls[k], new))
    return _Plan(
        part, family, part.render(encoded.text), encoded.operations, tuple(changes)
    )


def _select(
    plans: list[_Plan],
    limit: int,
    minimum: int,
    shrink: bool,
) -> list[_Plan]:
    """Greedily reserve whole callers and reprice overlapping proposals."""
    selected: list[_Plan] = []
    while plans and len(selected) < limit:
        eligible = [
            p
            for p in plans
            if len(p.changes) >= minimum
            and p.net > 0
            and (not shrink or p.byte_gain > 0)
        ]
        if not eligible:
            break
        best = max(eligible, key=lambda p: (p.net, p.byte_gain))
        selected.append(best)
        reserved = {c.label for c in best.changes}
        plans = [
            replace(p, changes=tuple(c for c in p.changes if c.label not in reserved))
            for p in eligible
            if p.family != best.family
        ]
    return selected


def _frozen(index: CostIndex, protect: Collection[str]) -> set[str]:
    frozen = set(protect)
    if missing := frozen - index.entries.keys():
        raise ValueError(f"unknown protected labels: {sorted(missing)}")
    pending = list(frozen)
    while pending:
        for k in index.entries[pending.pop()].cost.dependencies - frozen:
            frozen.add(k)
            pending.append(k)
    return frozen


def _verify_knife(data: bytes, path: Path) -> None:
    with TemporaryDirectory() as tmp:
        artifact = Path(tmp) / "extracted.mm"
        artifact.write_bytes(data)
        p = subprocess.run(
            [str(path), "--verify", str(artifact)],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if p.returncode:
            raise ValueError("metamath-knife failed: " + (p.stdout + p.stderr)[-1000:])


@dataclass(frozen=True)
class Extraction:
    data: bytes
    report: dict[str, object]


def extract(
    data: bytes,
    *,
    sha256: str | None = None,
    only: Collection[str] | None = None,
    protect: Collection[str] = (),
    depth: int = 4,
    minimum: int = 3,
    limit: int = 3,
    budget: int = 200,
    shrink_bytes: bool = False,
    knife: Path | None = None,
) -> Extraction:
    """Propose a new database. Never mutate the input or add an axiom."""
    if not 2 <= depth <= 12 or minimum < 2 or limit < 1 or budget < 1:
        raise ValueError("depth must be 2..12, minimum >= 2, limit and budget positive")
    if isinstance(only, str) or isinstance(protect, str):
        raise TypeError("expected a collection of labels")
    reader = Collector(only)
    before = CostIndex._checked(data, sha256, reader)
    if only is not None and (bad := set(only) - reader.graphs.keys()):
        raise ValueError(f"unknown or nonlogical proof targets: {sorted(bad)}")
    frozen = _frozen(before, protect)
    layout = Layout.scan(data)
    graphs = {
        k: g for k, g in reader.graphs.items() if k in layout.proofs and k not in frozen
    }
    del reader
    entries = before.entries
    seen = {
        _family(e.contract)
        for e in entries.values()
        if e.contract.conclusion[0] == "|-"
    }
    groups = mine(graphs, entries, depth, minimum)
    prefix = "px"
    while any(t.startswith(prefix) for t in layout.occupied):
        prefix += "x"
    width = len(str(min(budget, len(groups))))
    controls: dict[str, Encoding] = {}
    plans: list[_Plan] = []
    skipped: Counter[str] = Counter()
    for j, (shape, sites) in enumerate(groups[:budget], 1):
        name = prefix + str(j).zfill(width)
        try:
            frag = Abstractor(name, layout, entries, graphs, sites).build(shape)
            family = _family(frag.frame)
            if family in seen:
                raise Skip("existing statement family")
            plan = _price(
                frag, family, sites, graphs, layout, entries, controls, shrink_bytes
            )
            if len(plan.changes) < minimum:
                raise Skip("too few profitable callers")
            if plan.net <= 0:
                raise Skip("definition cost")
            if shrink_bytes and plan.byte_gain <= 0:
                raise Skip("declaration bytes")
            plans.append(plan)
        except Skip as err:
            skipped[str(err)] += 1
    selected = _select(plans, limit, minimum, shrink_bytes)
    rewrites = [c for p in selected for c in p.changes]
    changed = {c.label for c in rewrites}
    added = {p.fragment.name for p in selected}
    result = splice(data, (edit for p in selected for edit in p.edits))
    after, affected = (
        check_result(before, graphs, result, added, changed, protect)
        if selected
        else (before, 0)
    )
    control_ops = before.operations + sum(
        c.control.operations - c.original for c in rewrites
    )
    control_size = len(data) + sum(
        len(c.control.text) - (c.end - c.start) for c in rewrites
    )
    expected = (
        before.operations
        + sum(c.new.operations - c.original for c in rewrites)
        + sum(p.definition_ops for p in selected)
    )
    if after.operations != expected or (
        selected and after.operations >= min(control_ops, before.operations)
    ):
        raise ValueError("cost accounting mismatch")
    if knife is not None:
        _verify_knife(result, knife)
    return Extraction(
        result,
        {
            "schema": "skfd.extract.v1",
            "before_sha256": before.sha256,
            "after_sha256": after.sha256,
            "eligible_proofs": len(graphs),
            "repeated_patterns": len(groups),
            "considered": min(len(groups), budget),
            "skipped": dict(skipped),
            "profitable": len(plans),
            "helpers": [p.describe() for p in selected],
            "callers": len(changed),
            "affected_old_proofs": affected,
            "operations_before": before.operations,
            "operations_reencoded": control_ops,
            "operations_after": after.operations,
            "operations_saved": before.operations - after.operations,
            "controlled_savings": control_ops - after.operations,
            "bytes_before": before.size,
            "bytes_reencoded": control_size,
            "bytes_after": after.size,
            "bytes_saved": before.size - after.size,
            "inlined_equal": len(changed),
            "mmverify": True,
            "knife": knife is not None,
            "constraints": {
                "protect": sorted(protect),
                "only": sorted(only) if only is not None else None,
                "minimum": minimum,
                "depth": depth,
                "budget": budget,
                "limit": limit,
                "shrink_bytes": shrink_bytes,
            },
        },
    )
