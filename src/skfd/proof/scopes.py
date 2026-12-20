"""Infer search candidates from checked contracts. No proof labels are inputs."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations

from ._scope_geometry import (
    JOINT,
    bounds,
    check,
    compare,
    dot,
    extensions,
    join,
    literals,
    resolve,
)
from ._scope_syntax import Outside, Point, Problem, parse, relevant, require
from . import brackets, observer_models, reverse_rules, premise_reversal, coherent_study
from .cost import CostIndex
from ._scope_rules import candidate, exclusion
from .slice import Contract
from .witness import Row
from .synchrony import Selection, identify
from .rigidity import Landmarks, identify as rigidity_role


@dataclass(frozen=True)
class Discovery:
    sha256: str
    scanned: int
    rejected: dict[str, str]
    results: dict[str, Row]
    pairs: tuple[Row, ...]
    mesh: int
    synchrony: Selection | None = None
    rigidity: Landmarks | None = None
    bracket_choices: tuple[brackets.Selection, ...] = ()

    reversals: tuple[tuple[str, reverse_rules.Rule], ...] = ()

    premise_hints: tuple[tuple[str, tuple[Row, ...]], ...] = ()
    coherent_lifts: tuple[tuple[str, Row], ...] = ()

    @property
    def pools(self) -> tuple[tuple[str, ...], ...]:
        return tuple(
            labels
            for p in self.pairs
            if p["eligible"] and isinstance(labels := p["callers"], tuple)
        )

    def describe(self) -> Row:
        return dict(
            schema="skfd.scope.v1",
            **(
                {"coherent_lifts": dict(self.coherent_lifts)}
                if self.coherent_lifts
                else {}
            ),
            **(
                {"premise_reversals": dict(self.premise_hints)}
                if self.premise_hints
                else {}
            ),
            **(
                {
                    "witness_reversals": {
                        label: r.describe() for label, r in self.reversals
                    },
                    "bracket_sign_source": sign_source(dict(self.reversals)),
                }
                if self.reversals
                else {}
            ),
            observer_covers=observer_models.discover(
                self.bracket_choices, self.rigidity
            ),
            **(
                {"synchrony": self.synchrony.describe()}
                if self.synchrony and self.synchrony.hits
                else {}
            ),
            **(
                {"rigidity": self.rigidity.describe()}
                if self.rigidity and self.rigidity.hits
                else {}
            ),
            **(
                {"bracket_charts": [item.describe() for item in self.bracket_choices]}
                if self.bracket_choices
                else {}
            ),
            sha256=self.sha256,
            proofs_scanned=self.scanned,
            mesh=self.mesh,
            rejected=self.rejected,
            accepted=self.results,
            pairs=self.pairs,
            pools=self.pools,
        )


def sign_source(rules: dict[str, reverse_rules.Rule]) -> str:
    if not any(r.kind == "alternating_candidate" for r in rules.values()):
        return "cyclic_default"
    return (
        "rule_coefficients"
        if reverse_rules.signs(rules)
        else "inconsistent_or_unsupported"
    )


def discover(
    contracts: Iterable[tuple[str, Contract]], sha256: str, *, mesh: int = 100
) -> Discovery:
    """Recognize definitions in each local context before solving the inferred tasks."""
    if type(mesh) is not int or not 1 <= mesh <= 100:
        raise ValueError("mesh must be an integer in 1..100")
    landmarks: dict[str, tuple[str, dict[str, str]]] = {}
    charts: dict[str, brackets.Role] = {}
    reverse: dict[str, reverse_rules.Rule] = {}
    premise_hints = []
    lifts = []
    scanned = 0
    maps: dict[str, Row] = {}
    guards: list[tuple[int, str, Contract]] = []
    positions: dict[str, int] = {}
    tasks: dict[str, Problem] = {}
    rejects: dict[str, str] = {}
    seeds: dict[int, set[Point]] = defaultdict(set)
    for label, c in contracts:
        scanned += 1
        if mirrors := premise_reversal.hints(c):
            premise_hints.append((label, mirrors))
            if len(mirrors) >= 2 and (info := coherent_study.hint(label, c)):
                lifts.append((label, info))
        if (rr := reverse_rules.identify(c)) is not None:
            reverse[label] = rr
        if (chart := brackets.identify(c)) is not None:
            charts[label] = chart
        if (role := rigidity_role(c)) is not None:
            landmarks[label] = role
        if (candidate_map := identify(c)) is not None:
            maps[label] = candidate_map
        if candidate(c):
            guards.append((scanned, label, c))
        if not relevant(c):
            continue
        try:
            problem = parse(c)
            points = literals(problem)
            require(
                all(dot(x, x) < problem.square for x in points),
                "literal outside domain",
            )
            require(len(problem.calls) <= 8, "call budget")
            positions[label] = scanned
            tasks[label] = problem
            seeds[problem.square].update(points)
        except Outside as e:
            rejects[label] = str(e)
    if len(tasks) > 128:
        raise ValueError("scope search task budget exceeded")
    # Only coordinates are pooled across interpreted contracts. Every call
    # is evaluated against the definition in its own mandatory hypotheses.
    results: dict[str, Row] = {}
    solved: dict[Problem, Row] = {}
    ground: dict[str, Problem] = {}
    extensions_by_scope: dict[Problem, list[str]] = defaultdict(list)
    for k, p in tasks.items():
        try:
            if p not in solved:
                if p.comparison:
                    result = extensions(p, seeds[p.square])
                elif p.prefix:
                    result = join(p, mesh)
                else:
                    require(len(p.calls) == 1 and not p.negative)
                    ok, rows = check(p, resolve(p.calls[0]))
                    result = dict(kind="ground", feasible=ok, blocks=rows)
                solved[p] = result
            outcome = solved[p]
            rules: dict[str, Row] = {}
            if outcome.get("separator"):
                site, _, boxes = bounds(p)
                for pos, label, c in guards:
                    if pos >= positions[k]:
                        break
                    hint = exclusion(c, p, site, boxes)
                    if hint is not None:
                        rules[label] = hint
            results[k] = dict(
                scope=p.scope(), analysis=outcome, exclusion_candidates=rules
            )
            if (
                outcome["kind"] == "ground"
                and outcome["feasible"]
                and p.blocks == JOINT
            ):
                ground[k] = p
            if (
                outcome["kind"] == "extension"
                and outcome["common_endpoint"] == "optional"
                and outcome["transports"]
            ):
                extensions_by_scope[p].append(k)
        except Outside as e:
            rejects[k] = str(e)
    pairs: list[Row] = []
    for (k, a), (other, b) in combinations(ground.items(), 2):
        first = resolve(a.calls[0])
        second = resolve(b.calls[0])
        if a.square != b.square or first[1] != second[1]:
            continue
        action = compare(first, second)
        pairs.append(
            dict(callers=(k, other), eligible=action["mode"] != "separate", **action)
        )
    for labels in extensions_by_scope.values():
        if len(labels) >= 2:
            pairs.append(
                dict(callers=tuple(labels), eligible=True, mode="same_extension_scope")
            )
    if len(pairs) > 64:
        raise ValueError("scope search pair budget exceeded")
    return Discovery(
        sha256,
        scanned,
        rejects,
        results,
        tuple(pairs),
        mesh,
        Selection(maps),
        Landmarks(landmarks),
        brackets.select(charts, reverse_rules.signs(reverse))
        if sign_source(reverse) != "inconsistent_or_unsupported"
        else (),
        tuple(reverse.items()),
        tuple(premise_hints),
        tuple(lifts),
    )


def from_index(index: CostIndex, mesh: int = 100) -> Discovery:
    return discover(
        ((k, e.contract) for k, e in index.entries.items() if e.proof_hash is not None),
        index.sha256,
        mesh=mesh,
    )
