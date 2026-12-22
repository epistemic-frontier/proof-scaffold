"""Advisory, source-level observations for skfd lint --review."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from skfd.proof.slice import Contract, Hypothesis

from .mm import Comment
from .store import Manifest

_LABEL = re.compile(r"[A-Za-z0-9_.-]+")
_HEADERS = ("####", "#*#*", "=-=-", "-.-.")


@dataclass(frozen=True)
class Site:
    path: str
    line: int
    label: str


@dataclass(frozen=True)
class Finding(Site):
    code: str
    message: str
    related: Site | None = None


@dataclass
class Report:
    entry: str
    imports: dict[str, str]
    compared_imports: list[str]
    skipped: dict[str, str] = field(default_factory=dict)
    theorems: int = 0
    axiomatic_statements: list[Site] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)


@dataclass
class _Scope:
    hypotheses: list[Hypothesis] = field(default_factory=list)
    distinct: list[frozenset[str]] = field(default_factory=list)


class Frames:
    """Index the first $p with each literal mandatory frame. No proof execution."""

    def __init__(self) -> None:
        self.scopes = [_Scope()]
        self.first: dict[Contract, Site] = {}

    def observe(
        self, path: Path, line: int, label: str, op: str, body: list[str]
    ) -> Contract | None:
        scope = self.scopes[-1]
        if op == "${":
            self.scopes.append(_Scope())
        elif op == "$}" and len(self.scopes) > 1:
            self.scopes.pop()
        elif op == "$d":
            scope.distinct.append(frozenset(body))
        elif op == "$e" or (op == "$f" and len(body) == 2):
            # Keep hypothesis order, kind and formula but ignore the local name.
            scope.hypotheses.append(Hypothesis(op, "", tuple(body)))
        elif op == "$p" and "$=" in body:
            expr = tuple(body[: body.index("$=")])
            active = [h for s in self.scopes for h in s.hypotheses]
            needed = set(expr)
            for h in active:
                if h.kind == "$e":
                    needed.update(h.formula)
            mandatory = tuple(
                h for h in active if h.kind == "$e" or h.formula[1] in needed
            )
            # Project each $d group before enumerating pairs. A variable may
            # occur only in a premise, or only in the proof and thus be optional.
            pairs = frozenset(
                pair
                for s in self.scopes
                for group in s.distinct
                for pair in combinations(sorted(group & needed), 2)
            )
            key = Contract(mandatory, expr, pairs)
            self.first.setdefault(key, Site(str(path), line, label))
            return key
        return None


class Provider:
    """Cache native public labels and self-contained frames during normal import lint."""

    def __init__(self, manifest: Manifest) -> None:
        self.manifest = manifest
        self.assertions: set[str] = set()
        self.index = (
            Frames()
            if manifest.language == "mm" and not manifest.dependencies
            else None
        )

    def observe(
        self, path: Path, line: int, label: str, op: str, body: list[str]
    ) -> None:
        if op in ("$a", "$p"):
            self.assertions.add(label)
        if self.index:
            self.index.observe(path, line, label, op, body)


class Review:
    """One entry and its include closure. Imported comments never generate findings."""

    def __init__(self, entry: Path, providers: dict[str, Provider]) -> None:
        self.report = Report(
            str(entry), {k: p.manifest.sha256 for k, p in providers.items()}, []
        )
        self.links: list[tuple[Site, str]] = []
        self.assertions: set[str] = set()
        self.indexes: list[Frames] = []
        self.local = Frames()
        if any(p.manifest.language == "py" for p in providers.values()):
            self.report.skipped = dict.fromkeys(
                ("RV003", "RV004"), "Python exports unknown"
            )
            return
        for name, provider in providers.items():
            self.assertions.update(provider.assertions)
            if provider.index:
                self.indexes.append(provider.index)
                self.report.compared_imports.append(name)
                if provider.manifest.foundation:
                    self.local.scopes[0].hypotheses.extend(
                        h for h in provider.index.scopes[0].hypotheses if h.kind == "$f"
                    )
            elif provider.manifest.foundation:
                # Its ambient typing hypotheses depend on a further environment.
                self.report.skipped["RV004"] = "Foundation has its own imports"
        if self.report.skipped:
            self.report.compared_imports.clear()

    def describe(
        self, path: Path, line: int, label: str, op: str, words: Comment
    ) -> None:
        source = str(path)
        self.assertions.add(label)
        if op == "$a":
            self.report.axiomatic_statements.append(Site(source, line, label))
        else:
            self.report.theorems += 1
        findings = self.report.findings
        if not words or words[0][1] in ("$j", "$t") or words[0][1].startswith(_HEADERS):
            findings.append(
                Finding(source, line, label, "RV001", "No leading description")
            )
            return

        opening: int | None = None
        for i, (number, word) in enumerate(words):
            # A doubled grave accent is literal. Ignore tildes inside math.
            if word.count("`") % 2:
                opening = number if opening is None else None
            if (
                opening is not None
                or not word.startswith("~")
                or word.startswith("~~")
                or "RV003" in self.report.skipped
            ):
                continue
            target = word[1:]
            if not target and i + 1 < len(words):
                target = words[i + 1][1]
            if not target:
                findings.append(
                    Finding(source, number, label, "RV003", "Missing ~ target")
                )
            # Match the Proof Explorer's reserved page prefix (e.g. mmnotes.txt).
            elif not target.startswith("mm") and _LABEL.fullmatch(target):
                self.links.append((Site(source, number, label), target))
        if opening is not None:
            findings.append(
                Finding(source, opening, label, "RV002", "Unpaired math backtick")
            )

    def observe(
        self, path: Path, line: int, label: str, op: str, body: list[str]
    ) -> None:
        if "RV004" in self.report.skipped:
            return
        key = self.local.observe(path, line, label, op, body)
        if key is not None:
            for index in [*self.indexes, self.local]:
                earlier = index.first.get(key)
                if earlier is not None and earlier.label != label:
                    self.report.findings.append(
                        Finding(
                            str(path),
                            line,
                            label,
                            "RV004",
                            f"Same literal theorem frame as {earlier.label}",
                            earlier,
                        )
                    )
                    break

    def finish(self) -> Report:
        # Description links may point forward, even across $[ ... $] boundaries.
        for site, target in self.links:
            if target not in self.assertions:
                self.report.findings.append(
                    Finding(
                        site.path,
                        site.line,
                        site.label,
                        "RV003",
                        f"Unresolved description reference ~ {target}",
                    )
                )
        self.report.findings.sort(key=lambda f: (f.path, f.line, f.label, f.code))
        return self.report
