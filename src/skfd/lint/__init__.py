"""Compile trusted rule selection to fact requirements, then run on any Queries."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from skfd.analysis import Fact, Queries
from skfd.analysis.facts import requirements
from skfd.analysis.source import Source

from .model import Context, Report, Rule
from .rules import RULES


@dataclass(frozen=True)
class Plan:
    rules: tuple[Rule, ...]
    targets: tuple[str, ...] = ()

    @property
    def reads(self) -> frozenset[Fact]:
        return frozenset(f for rule in self.rules for f in rule.requires)

    @property
    def requires(self) -> frozenset[Fact]:
        return requirements(self.reads)

    def run(self, facts: Queries) -> Report:
        return self._run(facts)

    def consume(self, source: Source) -> Report:
        """CLI-only ownership transfer. Never retire a caller's public snapshot."""
        return self._run(source.snapshot(), source)

    def _run(self, facts: Queries, source: Source | None = None) -> Report:
        report = Report(facts.entry, dict(facts.imports), list(facts.compared_imports))
        for decl in facts.declarations.values():
            if decl.kind == "$a":
                report.axiomatic_statements.append(decl.site)
            elif decl.kind == "$p":
                report.theorems += 1
        last = {f: i for i, r in enumerate(self.rules) for f in r.requires}
        for i, rule in enumerate(self.rules):
            reason = next(
                (facts.unavailable[f] for f in rule.requires if f in facts.unavailable),
                None,
            )
            if reason:
                report.skipped[rule.code] = reason
            else:
                rule.check(Context(facts, report, rule.code, self.targets))
            if source is not None:
                retire = {f for f in rule.requires if last[f] == i}
                if retire:
                    source.release(retire)
                    facts = source.snapshot()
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
