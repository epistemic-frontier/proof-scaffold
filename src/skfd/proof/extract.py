"""Conservative extraction of repeated open subderivations in checked Metamath."""

from __future__ import annotations

import subprocess
from collections import Counter, defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal
from tempfile import TemporaryDirectory

from ._extraction import (
    Collector,
    Edit,
    Encoding,
    Graph,
    Layout,
    Skip,
    check_result,
    demands,
    encode,
    normal,
    splice,
)
from ._patterns import Abstractor, Fragment, Site, align_roots, mine
from .cost import CostIndex, Entry, Profile, _measure
from .slice import Contract, Formula, fingerprint
from ._scope_syntax import relevant
from . import _orbit_mining, _lift_rules
from .scopes import from_index
from .witness import Witness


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
    expanded_calls: int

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
    profile: Profile

    @property
    def expanded_calls(self) -> int:
        return sum(c.expanded_calls for c in self.changes)

    @property
    def repeated_inputs(self) -> int:
        return self.expanded_calls * self.profile.excess_uses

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
            "slots": [h.label for h in f.frame.hypotheses if h.kind == "$e"],
            "premise_uses": self.profile.uses,
            "expanded_calls": self.expanded_calls,
            "repeated_inputs": self.repeated_inputs,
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
                    "expanded_calls": c.expanded_calls,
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
    profile: Profile,
    counts: Mapping[str, int] | None,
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
        demand = demands(
            graphs[k], entries, replacements=mapping, helper=(part.frame, profile)
        )
        uses = sum(demand[i] for i in mapping)
        changes.append(
            _Rewrite(
                k,
                span.start,
                span.end,
                original,
                controls[k],
                new,
                uses * (counts[k] if counts is not None else 1),
            )
        )
    return _Plan(
        part,
        family,
        part.render(encoded.text),
        encoded.operations,
        tuple(changes),
        profile,
    )


def _select(
    plans: list[_Plan],
    limit: int,
    minimum: int,
    shrink: bool,
    priority: str,
    *,
    single_orbits: Collection[str] = (),
) -> list[_Plan]:
    """Greedily reserve whole callers and reprice overlapping proposals."""
    selected: list[_Plan] = []
    while plans and len(selected) < limit:
        eligible = [
            p
            for p in plans
            if len(p.changes) >= (1 if p.fragment.name in single_orbits else minimum)
            and p.net > 0
            and (not shrink or p.byte_gain > 0)
        ]
        if not eligible:
            break
        best = max(
            eligible,
            key=lambda p: (
                p.repeated_inputs if priority == "multiplicity" else 0,
                p.net,
                p.byte_gain,
            ),
        )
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
    priority: Literal["operations", "multiplicity"] = "operations",
    root: str | None = None,
    max_premise_uses: int | None = None,
    witness: Witness | None = None,
    align: bool = False,
    infer_scopes: bool = False,
    orbit_lemmas: bool = False,
    lift_lemmas: bool = False,
) -> Extraction:
    """Propose a new database. Never mutate the input or add an axiom."""
    if not 2 <= depth <= 12 or minimum < 2 or limit < 1 or budget < 1:
        raise ValueError("depth must be 2..12, minimum >= 2, limit and budget positive")
    if isinstance(only, str) or isinstance(protect, str):
        raise TypeError("expected a collection of labels")
    if priority not in ("operations", "multiplicity"):
        raise ValueError("unknown extraction priority")
    if max_premise_uses is not None and (
        type(max_premise_uses) is not int or max_premise_uses < 0
    ):
        raise ValueError("max_premise_uses must be a nonnegative integer")
    if witness is not None:
        if not witness.callers or witness.through is None:
            raise ValueError("missing witness extraction binding")
        if only is not None and not set(witness.callers) <= set(only):
            raise ValueError("witness callers outside editable pool")
        only = witness.callers
        align = True
    orbit_lemmas = orbit_lemmas or lift_lemmas
    infer_scopes = infer_scopes or orbit_lemmas
    if infer_scopes and (witness is not None or only is not None):
        raise ValueError("inferred scopes cannot use --only or --witness")
    reader = Collector(
        only,
        root=root,
        retain=None
        if lift_lemmas
        else _orbit_mining.retain
        if orbit_lemmas
        else relevant
        if infer_scopes
        else None,
    )
    before = CostIndex._checked(data, sha256, reader)
    if only is not None and (bad := set(only) - reader.graphs.keys()):
        raise ValueError(f"unknown or nonlogical proof targets: {sorted(bad)}")
    if witness is not None:
        witness.check(before.sha256, before.entries.keys())
    discovery = from_index(before) if infer_scopes else None
    orbit_pools = (
        _orbit_mining.pools(before, discovery) if discovery and orbit_lemmas else {}
    )
    if discovery and lift_lemmas:
        orbit_pools.update(_lift_rules.pools(before, discovery))
    if discovery:
        align = True
        keep = {k for pool in (*discovery.pools, *orbit_pools.values()) for k in pool}
        reader.graphs = {k: g for k, g in reader.graphs.items() if k in keep}
    frozen = _frozen(before, protect)
    counts = reader.expanded_calls() if root is not None else None
    layout = Layout.scan(data)
    graphs = {
        k: g
        for k, g in reader.graphs.items()
        if k in layout.proofs and k not in frozen and (counts is None or k in counts)
    }
    del reader
    if orbit_lemmas:
        # Use identical compressed encodings of the old DAG and the rewrite.
        for label in graphs:
            layout.proofs[label] = replace(layout.proofs[label], compressed=True)
    entries = before.entries
    seen = {
        _family(e.contract)
        for e in entries.values()
        if e.contract.conclusion[0] == "|-"
    }
    eligible = witness is None or witness.admits(witness.through)
    # A group is an allowed diagonal, never the union of unrelated callers.
    pools = discovery.pools if discovery else (tuple(graphs),)
    groups = []
    aligned = []
    if eligible:
        for pool in pools:
            subset = {k: graphs[k] for k in pool if k in graphs}
            if len(subset) < minimum:
                continue
            groups.extend(mine(subset, entries, depth, minimum))
            if align:
                aligned.extend(align_roots(subset, entries, depth, minimum))
    mirrored = 0
    if orbit_lemmas:
        for role, pool in orbit_pools.items():
            subset = {k: graphs[k] for k in pool if k in graphs}
            if not subset:
                continue
            groups.extend(mine(subset, entries, depth, minimum))
            if (
                lift_lemmas
                and role.startswith("reconstructed_disk_")
                and len(subset) >= minimum
            ):
                aligned.extend(align_roots(subset, entries, depth, minimum))
            if role == "coordinate_projections" and minimum == 2:
                for k, g in subset.items():
                    image = _orbit_mining.mirrors(g, entries)
                    if not image:
                        continue
                    for shape, sites in mine({k: g}, entries, depth, 1):
                        loc = {i for _, i in sites}
                        paired = [
                            site for site in sites if image.get(site[1], -1) in loc
                        ]
                        if len(paired) >= 2:
                            groups.append((shape, paired))
                            mirrored += 1
    if aligned:
        keys = {(shape, tuple(sites)) for shape, sites in aligned}
        groups = aligned + [
            (shape, sites)
            for shape, sites in groups
            if (shape, tuple(sites)) not in keys
        ]
    if priority == "multiplicity":
        # Prefer often-expanded sites within the search budget. Stable ties
        # retain the original shape order. Price the exact live cuts below.
        demand = {k: demands(g, entries) for k, g in graphs.items()}
        weights = counts if counts is not None else dict.fromkeys(graphs, 1)
        groups.sort(
            key=lambda group: -sum(weights[k] * demand[k][i] for k, i in group[1])
        )
        del demand
    prefix = "px"
    while any(t.startswith(prefix) for t in layout.occupied):
        prefix += "x"
    width = len(str(min(budget, len(groups))))
    controls: dict[str, Encoding] = {}
    plans: list[_Plan] = []
    skipped: Counter[str] = Counter()
    if not eligible:
        skipped["no common witness"] = 1

    def required(sites: list[Site]) -> int:
        if (
            orbit_lemmas
            and minimum == 2
            and len(sites) > 1
            and len({k for k, _ in sites}) == 1
        ):
            return 1
        return minimum

    for j, (shape, sites) in enumerate(groups[:budget], 1):
        name = prefix + str(j).zfill(width)
        try:
            frag = Abstractor(name, layout, entries, graphs, sites).build(shape)
            family = _family(frag.frame)
            if family in seen:
                raise Skip("existing statement family")
            profile = _measure(entries, frag.frame, frag.proof).profile
            if (
                max_premise_uses is not None
                and max(profile.uses, default=0) > max_premise_uses
            ):
                raise Skip("premise use limit")
            plan = _price(
                frag,
                family,
                sites,
                graphs,
                layout,
                entries,
                controls,
                shrink_bytes,
                profile,
                counts,
            )
            if len(plan.changes) < required(sites):
                raise Skip("too few profitable callers")
            if plan.net <= 0:
                raise Skip("definition cost")
            if shrink_bytes and plan.byte_gain <= 0:
                raise Skip("declaration bytes")
            plans.append(plan)
        except Skip as err:
            skipped[str(err)] += 1
    selected = _select(
        plans,
        limit,
        minimum,
        shrink_bytes,
        priority,
        single_orbits={p.fragment.name for p in plans if len(p.changes) == 1},
    )
    rewrites = [c for p in selected for c in p.changes]
    changed = {c.label for c in rewrites}
    added = {p.fragment.name for p in selected}
    result = splice(data, (edit for p in selected for edit in p.edits))
    after, affected = (
        check_result(before, graphs, result, added, changed, protect)
        if selected
        else (before, 0)
    )
    for plan in selected:
        if after.entries[plan.fragment.name].cost.profile != plan.profile:
            raise ValueError("extracted premise profile mismatch")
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
            **({"aligned_patterns": len(aligned)} if align else {}),
            **(
                {"witness": {**witness.describe(), "snapshot_checked": True}}
                if witness is not None
                else {}
            ),
            **({"scopes": discovery.describe()} if discovery else {}),
            **(
                dict(orbit_pools=orbit_pools, mirrored_patterns=mirrored)
                if orbit_lemmas
                else {}
            ),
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
                "priority": priority,
                "root": root,
                "max_premise_uses": max_premise_uses,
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
