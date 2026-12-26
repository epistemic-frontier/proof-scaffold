"""Compile trusted rule selection to fact requirements, then run on any Queries."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from skfd.analysis import ChangeLog, Fact, Queries, Unavailable
from skfd.analysis.facts import requirements
from skfd.analysis.impact import Impact
from skfd.analysis.source import Source

from .bounds import parse_bounds
from .changes import PREVIEW, comparison
from .changelog import LOG_RULES
from .delta import compare_snapshot
from .model import AxiomBound, Context, Report, Rule
from .promises import USAGE
from .rules import RULES

_DEFAULT = tuple(r.code for r in RULES if r.code != "RV008")
DELTA_RULES = (*_DEFAULT, "RV009", *(r.code for r in USAGE), "RV032")


@dataclass(frozen=True)
class Plan:
    rules: tuple[Rule, ...]
    targets: tuple[str, ...] = ()
    axiom_prefixes: tuple[str, ...] = ("ax-",)
    caller_limit: int | None = 2
    probe: tuple[str, ...] = ()
    bounds: tuple[AxiomBound, ...] = ()
    changes: ChangeLog | None = None
    delta: bool = False

    @property
    def reads(self) -> frozenset[Fact]:
        return frozenset(f for rule in self.rules for f in rule.requires)

    @property
    def requires(self) -> frozenset[Fact]:
        return requirements(self.reads)

    def run(self, facts: Queries, *, base: Queries | None = None) -> Report:
        return self._run(facts, base=base)

    def consume(self, source: Source, *, base: Queries | None = None) -> Report:
        """CLI-only ownership transfer. Never retire a caller's public snapshot."""
        return self._run(source.snapshot(), source, base)

    def _run(
        self, facts: Queries, source: Source | None = None, base: Queries | None = None
    ) -> Report:
        if self.delta and base is None:
            raise ValueError("Delta review requires a baseline")
        report = Report(
            facts.entry,
            dict(facts.imports),
            list(facts.compared_imports),
            delta=self.delta,
        )
        for decl in facts.declarations.values():
            if decl.kind == "$a" and not self.delta:
                report.axiomatic_statements.append(decl.site)
            elif decl.kind == "$p":
                report.theorems += 1
        preview = [r.code for r in self.rules if r in PREVIEW]
        view = (
            Impact(facts, base, self.axiom_prefixes, self.caller_limit, self.probe)
            if preview or self.delta
            else None
        )
        if view and base is not None:
            report.comparison = comparison(
                view,
                [r.code for r in self.rules] if self.delta else preview,
                compact=self.delta,
            )
        last = {f: i for i, r in enumerate(self.rules) for f in r.requires}
        for i, rule in enumerate(self.rules):
            reason = next(
                (facts.unavailable[f] for f in rule.requires if f in facts.unavailable),
                None,
            )
            if (
                not reason
                and (
                    self.delta
                    or (rule in PREVIEW and rule.code not in ("RV017", "RV018"))
                )
                and base is not None
            ):
                reason = next(
                    (
                        "Base: " + base.unavailable[f]
                        for f in rule.requires
                        if f in base.unavailable
                    ),
                    None,
                )
            if reason:
                report.skipped[rule.code] = reason
            else:
                start = len(report.findings)
                try:
                    ctx = Context(
                        facts,
                        report,
                        rule.code,
                        self.targets,
                        view,
                        self.bounds,
                        self.changes,
                    )
                    if (
                        self.delta
                        and base is not None
                        and (rule not in PREVIEW or rule.code in ("RV017", "RV018"))
                    ):
                        compare_snapshot(rule, ctx, base)
                    else:
                        rule.check(ctx)
                except Unavailable as exc:
                    del report.findings[start:]
                    report.skipped[rule.code] = str(exc)
            if source is not None:
                retire = {f for f in rule.requires if last[f] == i}
                if retire:
                    source.release(retire)
                    facts = source.snapshot()
        if self.delta:
            # Absolute closure tables and positive probe evidence belong to a full review.
            report.usage = None
            report.dv_usage.clear()
            report.axiom_bounds.clear()
        report.sort()
        return report


def plan(
    *,
    select: Sequence[str] = (),
    targets: Sequence[str] = (),
    axiom_prefixes: Sequence[str] = ("ax-",),
    caller_limit: int | None = 2,
    probe: Sequence[str] = (),
    bounds: Sequence[str] = (),
    changes: ChangeLog | None = None,
    delta: bool = False,
) -> Plan:
    codes = {rule.code for rule in (*RULES, *PREVIEW)}
    wanted = set(select or (DELTA_RULES if delta else _DEFAULT))
    if delta and changes is not None and not select:
        wanted.update(r.code for r in LOG_RULES)
    if not axiom_prefixes or any(
        not k or any(c.isspace() for c in k) for k in axiom_prefixes
    ):
        raise ValueError("Expected nonempty axiom label prefixes")
    if caller_limit is not None and caller_limit < 0:
        raise ValueError("Caller limit must be nonnegative")
    if probe:
        wanted.add("RV017")
    if "RV017" in wanted and not probe:
        raise ValueError("RV017 requires --review-dv LABEL")
    if bounds:
        wanted.add("RV018")
    if "RV018" in wanted and not bounds:
        raise ValueError("RV018 requires --review-axiom-bound THEOREM=BOUND")
    if targets:
        wanted.add("RV008")
    if wanted - codes:
        raise ValueError("Unknown review rule: " + ", ".join(sorted(wanted - codes)))
    if "RV008" in wanted and not targets:
        raise ValueError("RV008 requires --review-target")
    return Plan(
        tuple(r for r in (*RULES, *PREVIEW) if r.code in wanted),
        tuple(dict.fromkeys(targets)),
        tuple(dict.fromkeys(axiom_prefixes)),
        caller_limit,
        tuple(dict.fromkeys(probe)),
        parse_bounds(bounds),
        changes,
        delta,
    )


__all__ = [
    "Context",
    "Plan",
    "Report",
    "Rule",
    "RULES",
    "PREVIEW",
    "DELTA_RULES",
    "plan",
]
