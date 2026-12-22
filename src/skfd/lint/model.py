"""Review diagnostics and the authoring boundary for trusted built-in checks."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field

from skfd.analysis import Declaration, Fact, Queries, Site


@dataclass(frozen=True)
class Finding(Site):
    code: str
    message: str
    related: Site | None = None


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

    def to_dict(self) -> dict[str, object]:
        raw = asdict(self)
        if not self.inherited:
            del raw["inherited"]
        return raw

    def sort(self) -> None:
        self.findings.sort(key=lambda f: (f.path, f.line, f.label, f.code))


@dataclass(frozen=True)
class Context:
    facts: Queries
    report: Report
    code: str
    targets: tuple[str, ...]

    def assertions(self) -> Iterator[Declaration]:
        return (d for d in self.facts.declarations.values() if d.kind in ("$a", "$p"))

    def theorems(self) -> Iterator[Declaration]:
        return (d for d in self.facts.declarations.values() if d.kind == "$p")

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
