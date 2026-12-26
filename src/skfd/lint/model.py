"""Review diagnostics and the authoring boundary for trusted built-in checks."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field

from skfd.analysis import ChangeLog, Declaration, Demand, Fact, Queries, Site
from skfd.analysis.advice import Advice
from skfd.analysis.impact import Impact


@dataclass(frozen=True)
class Finding(Site):
    code: str
    message: str
    related: Site | None = None


@dataclass(frozen=True)
class Observation(Finding):
    evidence: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class Target:
    label: str
    theorems: int
    axiomatic_statements: int
    additional: int


@dataclass
class Usage:
    targets: list[Target] = field(default_factory=list)
    callers: dict[str, dict[str, int]] = field(default_factory=dict)


@dataclass(frozen=True)
class AxiomBound:
    target: str
    reference: str | None
    add: tuple[str, ...]
    remove: tuple[str, ...]


@dataclass
class Report:
    entry: str
    imports: dict[str, str]
    compared_imports: list[str]
    skipped: dict[str, str] = field(default_factory=dict)
    theorems: int = 0
    axiomatic_statements: list[Site] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    usage: Usage | None = None
    inherited: dict[str, dict[str, str]] = field(default_factory=dict)

    comparison: dict[str, object] | None = None
    usage_checks: dict[str, object] | None = None
    advice: Advice | None = None
    dv_usage: dict[str, Demand] = field(default_factory=dict)
    axiom_bounds: dict[str, dict[str, object]] = field(default_factory=dict)

    delta: bool = False

    def to_dict(self) -> dict[str, object]:
        raw = asdict(self)
        if not self.delta:
            del raw["delta"]
        if not self.inherited:
            del raw["inherited"]
        if self.comparison is None:
            del raw["comparison"]
        if self.advice is None:
            del raw["advice"]
        if self.usage_checks is None:
            del raw["usage_checks"]
        if not self.dv_usage:
            del raw["dv_usage"]
        if not self.axiom_bounds:
            del raw["axiom_bounds"]
        return raw

    def sort(self) -> None:
        self.findings.sort(key=lambda f: (f.path, f.line, f.label, f.code))


@dataclass(frozen=True)
class Context:
    facts: Queries
    report: Report
    code: str
    targets: tuple[str, ...]

    impact: Impact | None = None
    bounds: tuple[AxiomBound, ...] = ()
    changes: ChangeLog | None = None

    labels: frozenset[str] | None = None

    @property
    def revisions(self) -> Impact:
        return self.impact if self.impact is not None else Impact(self.facts)

    def observe(
        self,
        site: Site,
        message: str,
        evidence: dict[str, object],
        related: Site | None = None,
    ) -> None:
        self.report.findings.append(
            Observation(
                site.path, site.line, site.label, self.code, message, related, evidence
            )
        )

    def declarations(self) -> Iterator[Declaration]:
        return (
            d
            for k, d in self.facts.declarations.items()
            if self.labels is None or k in self.labels
        )

    def assertions(self) -> Iterator[Declaration]:
        return (d for d in self.declarations() if d.kind in ("$a", "$p"))

    def theorems(self) -> Iterator[Declaration]:
        return (d for d in self.declarations() if d.kind == "$p")

    def emit(self, site: Site, message: str, related: Site | None = None) -> None:
        self.report.findings.append(
            Finding(site.path, site.line, site.label, self.code, message, related)
        )


@dataclass(frozen=True)
class Rule:
    code: str
    name: str
    requires: tuple[Fact, ...]
    check: Callable[[Context], None]
