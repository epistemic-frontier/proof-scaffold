"""Source evidence for reviewing how Metamath assertions are used."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from skfd.proof.slice import Contract, Formula
from skfd.verifier.mmverify import MMError, compressed_indices

from .mm import Comment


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


@dataclass(frozen=True)
class Target:
    label: str
    theorems: int
    axiomatic_statements: int
    additional: int


@dataclass
class Usage:
    targets: list[Target] = field(default_factory=list)
    # Local assertion -> direct local proof -> explicit invocation count.
    callers: dict[str, dict[str, int]] = field(default_factory=dict)


@dataclass(frozen=True)
class Origin:
    owner: str
    site: Site


class Boxes:
    """Only explicit set.mm section markers establish a mathbox owner."""

    def __init__(self) -> None:
        self.owner = ""
        self.labels: dict[str, Origin] = {}
        self.constants: dict[str, Origin] = {}

    def comment(self, words: Comment) -> None:
        if not words:
            return
        first = words[0][1]
        if (
            first.startswith("#*#*")
            and len(words) >= 5
            and words[-1][1] == first
            and words[1][1] == "Mathbox"
            and words[2][1] == "for"
        ):
            self.owner = " ".join(w for _, w in words[3:-1])
        elif first == "(End" and self.owner:
            if " ".join(w for _, w in words) == f"(End of {self.owner}'s mathbox.)":
                self.owner = ""

    def declare(self, site: Site, op: str, body: list[str]) -> None:
        if not self.owner:
            return
        if op in ("$a", "$p"):
            self.labels[site.label] = Origin(self.owner, site)
        elif op == "$c":
            for name in body:
                self.constants[name] = Origin(
                    self.owner, Site(site.path, site.line, name)
                )


def _binary(expr: Formula, op: str) -> tuple[Formula, Formula] | None:
    """A literal parenthesized split. Never infer precedence or parse a grammar."""
    if len(expr) < 5 or expr[0] != "(" or expr[-1] != ")":
        return None
    depth = 0
    split = -1
    for i, token in enumerate(expr[1:-1], 1):
        if token == "(":
            depth += 1
        elif token == ")":
            depth -= 1
            if depth < 0:
                return None
        elif token == op and depth == 0:
            if split != -1:
                return None
            split = i
    if depth or not 1 < split < len(expr) - 2:
        return None
    return expr[1:split], expr[split + 1 : -1]


def _grouped_input(frame: Contract) -> bool:
    r"""|- ( P -> ( ( A /\ B ) -> C ) ) with an existing |- ( P -> ... ) premise."""
    expr = frame.conclusion
    if not expr or expr[0] != "|-" or "/\\" not in expr or expr.count("->") < 2:
        return False
    outer = _binary(expr[1:], "->")
    if not outer:
        return False
    inner = _binary(outer[1], "->")
    if not inner or not _binary(inner[0], "/\\"):
        return False
    return any(
        h.kind == "$e"
        and h.formula[:1] == ("|-",)
        and (premise := _binary(h.formula[1:], "->"))
        and premise[0] == outer[0]
        for h in frame.hypotheses
    )


def _references(proof: list[str], mandatory: int) -> Counter[str]:
    if not proof or proof[0] != "(":
        return Counter(proof)
    if ")" not in proof:
        raise MMError("missing compressed header terminator")
    end = proof.index(")")
    names = proof[1:end]
    size = mandatory + len(names)
    # Every saved result has already contributed its original instructions.
    return Counter(
        names[index - mandatory]
        for index in compressed_indices(proof[end + 1 :], size)
        if index is not None and mandatory <= index < size
    )


class ProofUses:
    """Collect local direct calls once. Keep a full graph only on request."""

    def __init__(self, targets: tuple[str, ...]) -> None:
        self.targets = targets
        self.boxes = Boxes()
        self.sites: dict[str, Site] = {}
        self.candidates: list[str] = []
        self.callers: dict[str, dict[str, int]] = {}
        self.dependencies: dict[str, list[str]] = {}
        self.crossings: list[Finding] = []
        self.failure = ""

    def observe(
        self,
        site: Site,
        op: str,
        body: list[str],
        frame: Contract | None,
        findings: list[Finding],
    ) -> None:
        if op not in ("$c", "$a", "$e", "$p"):
            return
        boxes = self.boxes
        boxes.declare(site, op, body)
        if op == "$c":
            return
        if boxes.owner and boxes.constants:
            for token in dict.fromkeys(frame.conclusion if frame else body):
                origin = boxes.constants.get(token)
                if origin and origin.owner != boxes.owner:
                    findings.append(
                        Finding(
                            site.path,
                            site.line,
                            site.label,
                            "RV007",
                            f"{op} in {boxes.owner} contains {token}, declared by $c in {origin.owner}",
                            origin.site,
                        )
                    )
        if op == "$e" or self.failure:
            return
        candidate = frame is not None and _grouped_input(frame)
        if self.targets or candidate:
            self.sites[site.label] = site
            self.callers[site.label] = {}
        if frame is None:
            return
        if candidate:
            self.candidates.append(site.label)
        try:
            counts = _references(
                body[len(frame.conclusion) + 1 :], len(frame.hypotheses)
            )
        except MMError as exc:
            self.failure = f"{site.label}: {exc}"
            return
        local: list[str] = []
        for name, count in counts.items():
            if name in self.callers:
                self.sites[site.label] = site
                self.callers[name][site.label] = count
                if self.targets:
                    local.append(name)
            if boxes.owner:
                origin = boxes.labels.get(name)
                if origin and boxes.owner != origin.owner:
                    self.crossings.append(
                        Finding(
                            site.path,
                            site.line,
                            site.label,
                            "RV006",
                            f"Proof in {boxes.owner} uses {name} from {origin.owner}",
                            origin.site,
                        )
                    )
        if self.targets:
            self.dependencies[site.label] = local

    def finish(self, findings: list[Finding], skipped: dict[str, str]) -> Usage | None:
        if self.failure:
            skipped["RV005"] = skipped["RV006"] = self.failure
            if self.targets:
                skipped["RV008"] = self.failure
            return None
        findings.extend(self.crossings)
        for name in self.candidates:
            calls = self.callers[name]
            if len(calls) == 1:
                site = self.sites[name]
                caller, count = next(iter(calls.items()))
                unit = "call" if count == 1 else "calls"
                findings.append(
                    Finding(
                        site.path,
                        site.line,
                        name,
                        "RV005",
                        f"Nested implication with a conjunctive input. Sole local caller {caller} "
                        f"({count} {unit}). Check whether separate $e premises fit that caller.",
                        self.sites[caller],
                    )
                )
        if not self.targets:
            return None
        missing = [name for name in self.targets if name not in self.dependencies]
        if missing:
            skipped["RV008"] = "Expected local $p targets: " + ", ".join(missing)
            return None
        used: set[str] = set()
        usage = Usage(callers=self.callers)
        for name in self.targets:
            reached: set[str] = set()
            stack = [name]
            while stack:
                label = stack.pop()
                if label not in reached:
                    reached.add(label)
                    stack.extend(self.dependencies.get(label, ()))
            proofs = sum(label in self.dependencies for label in reached)
            usage.targets.append(
                Target(name, proofs, len(reached) - proofs, len(reached - used))
            )
            used.update(reached)
        for name, site in self.sites.items():
            if name not in used:
                calls = self.callers[name]
                findings.append(
                    Finding(
                        site.path,
                        site.line,
                        name,
                        "RV008",
                        f"Outside selected proof closures. Direct local callers: {len(calls)}",
                        self.sites[next(iter(calls))] if len(calls) == 1 else None,
                    )
                )
        return usage
