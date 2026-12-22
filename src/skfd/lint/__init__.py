"""Compile trusted rule selection to fact requirements, then run on any Queries."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from skfd.analysis import Fact, Queries
from skfd.analysis.facts import requirements

from .model import Context, Report, Rule
from .rules import RULES


@dataclass(frozen=True)
class Plan:
    rules: tuple[Rule, ...]
    targets: tuple[str, ...] = ()

    @property
    def requires(self) -> frozenset[Fact]:
        return requirements({f for rule in self.rules for f in rule.requires})

    def run(self, facts: Queries) -> Report:
        report = Report(facts.entry, dict(facts.imports), list(facts.compared_imports))
        for decl in facts.declarations.values():
            if decl.kind == "$a":
                report.axiomatic_statements.append(decl.site)
            elif decl.kind == "$p":
                report.theorems += 1
        for rule in self.rules:
            reason = next(
                (facts.unavailable[f] for f in rule.requires if f in facts.unavailable),
                None,
            )
            if reason:
                report.skipped[rule.code] = reason
            else:
                rule.check(Context(facts, report, rule.code, self.targets))
        report.sort()
        return report


def plan(*, select: Sequence[str] = (), targets: Sequence[str] = ()) -> Plan:
    codes = {rule.code for rule in RULES}
    wanted = set(select) if select else codes - {"RV008"}
    if targets:
        wanted.add("RV008")
    if wanted - codes:
        raise ValueError("Unknown review rule: " + ", ".join(sorted(wanted - codes)))
    if "RV008" in wanted and not targets:
        raise ValueError("RV008 requires --review-target")
    return Plan(
        tuple(r for r in RULES if r.code in wanted), tuple(dict.fromkeys(targets))
    )


__all__ = ["Context", "Plan", "Report", "Rule", "RULES", "plan"]
