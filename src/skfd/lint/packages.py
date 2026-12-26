"""Data-only, advisory rules supplied by installed native proof packages."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

import tomllib
from graphlib import CycleError, TopologicalSorter

from skfd.analysis import Fact
from skfd.interop.store import Manifest, locate

from .model import Context, Report, Rule

FILENAME = "skfd-lint.toml"
_NAME = re.compile(r"[A-Za-z0-9_.-]+")


@dataclass(frozen=True)
class Spec:
    id: str
    kind: str
    value: str


def read_specs(path: Path) -> tuple[Spec, ...]:
    if path.is_symlink():
        raise ValueError(f"Symbolic rule file: {path}")
    if not path.exists():
        return ()
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    if (
        set(data) != {"version", "rule"}
        or type(data["version"]) is not int
        or data["version"] != 1
        or not isinstance(data["rule"], list)
        or not data["rule"]
    ):
        raise ValueError(f"{path}: expected version 1 and [[rule]] records")
    rules: dict[str, Spec] = {}
    for row in data["rule"]:
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "kind", "value"}
            or not all(isinstance(s, str) and _NAME.fullmatch(s) for s in row.values())
        ):
            raise ValueError(f"{path}: each rule needs only id, kind and value")
        item = Spec(**row)
        if item.id in rules:
            raise ValueError(f"{path}: duplicate rule {item.id}")
        if item.kind == "proof-encoding":
            if item.value not in ("compressed", "uncompressed"):
                raise ValueError(f"{path}: unknown proof encoding {item.value}")
        elif item.kind not in ("avoid-call", "avoid-dependency"):
            raise ValueError(f"{path}: unknown rule kind {item.kind}")
        rules[item.id] = item
    return tuple(rules.values())


def _collect(
    root: Path, direct: Mapping[str, Manifest]
) -> dict[str, tuple[Manifest, Spec]]:
    """Visit each package once, but validate every incoming pin, including diamonds."""
    todo = list(sorted(direct))
    units = dict(direct)
    graph: dict[str, list[str]] = {}
    exported: dict[str, tuple[Manifest, Spec]] = {}
    while todo:
        name = todo.pop()
        if name in graph:
            continue
        m = units[name]
        graph[name] = []
        if m.language != "mm":
            continue
        folder = locate(root, name)
        if folder is None:
            raise ValueError(f"Missing provider {name}")
        for rule in read_specs(folder / "files" / FILENAME):
            exported[f"{name}::{rule.id}"] = (m, rule)
        for dep in sorted(m.dependencies):
            if dep not in units:
                location = locate(root, dep)
                if location is None:
                    raise ValueError(f"Missing dependency {dep} of {name}")
                units[dep] = Manifest.read(location)
            expected = m.dependency_sha256.get(dep)
            if expected is not None and units[dep].sha256 != expected:
                raise ValueError(
                    f"Dependency pin mismatch: {name} requires {dep}@{expected}, found {units[dep].sha256}"
                )
            graph[name].append(dep)
            todo.append(dep)
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as exc:
        raise ValueError(f"Cyclic rule inheritance: {exc.args[1]}") from exc
    return exported


def _encoding(ctx: Context, *, value: str) -> None:
    for d in ctx.theorems():
        if ctx.facts.references(d.site.label).compressed != (value == "compressed"):
            ctx.emit(d.site, f"Package requests {value} proofs")


def _avoid(ctx: Context, *, unit: str, label: str, indirect: bool = False) -> None:
    qualified = f"{unit}::{label}"
    if ctx.facts.provider(qualified) != unit:
        # Only direct exports can be referenced from this entry.
        if unit in ctx.facts.imports:
            ctx.report.skipped[ctx.code] = f"Unknown exported assertion {qualified}"
        return
    provider = ctx.facts.provider(label)
    if provider is None and any(
        label in ctx.facts.direct_calls(d.site.label) for d in ctx.theorems()
    ):
        ctx.report.skipped[ctx.code] = f"Ambiguous call to {label}, qualify the label"
        return
    # A reference to another imported API is opaque. Propagate through
    # earlier local theorems only, keeping one witness step per proof.
    reached: dict[str, int] = {}
    for d in ctx.theorems():
        calls = ctx.facts.direct_calls(d.site.label)
        if qualified in calls or (label in calls and provider == unit):
            if not indirect:
                ctx.emit(d.site, f"Package discourages direct calls to {qualified}")
                continue
            via = qualified
            distance = 1
            related = None
        elif (
            indirect
            and (parent := next((k for k in calls if k in reached), None)) is not None
        ):
            via = parent
            distance = reached[parent] + 1
            related = ctx.facts.declarations[parent].site
        else:
            continue
        reached[d.site.label] = distance
        ctx.observe(
            d.site,
            f"Local proof depends on {qualified} via {via}",
            {"provider": unit, "target": label, "via": via, "hops": distance},
            related,
        )


@dataclass
class Inherited:
    rules: list[Rule] = field(default_factory=list)
    records: dict[str, dict[str, str]] = field(default_factory=dict)
    skipped: dict[str, str] = field(default_factory=dict)

    def annotate(self, report: Report) -> None:
        report.skipped.update(self.skipped)
        for code, record in self.records.items():
            if code in report.skipped and record["status"] == "active":
                record["status"] = "unavailable"
        report.inherited.update(self.records)


def resolve(
    root: Path, direct: Mapping[str, Manifest], ignore: Sequence[str] = ()
) -> Inherited:
    result = Inherited()
    try:
        exports = _collect(root, direct)
    except (ValueError, OSError, TypeError) as exc:
        # A partial graph can hide a conflict. Do not run a partial policy.
        result.skipped["inherited"] = str(exc)
        return result
    groups: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for code, (m, spec) in sorted(exports.items()):
        result.records[code] = {
            "provider": m.name,
            "sha256": m.sha256,
            "kind": spec.kind,
            "value": spec.value,
            "status": "ignored" if code in ignore else "active",
        }
        if code not in ignore:
            scope = m.name if spec.kind in ("avoid-call", "avoid-dependency") else ""
            groups[spec.kind, scope, spec.value].append(code)
    encodings = [
        code
        for (kind, _, _), codes in groups.items()
        if kind == "proof-encoding"
        for code in codes
    ]
    conflict = len({result.records[code]["value"] for code in encodings}) > 1
    if conflict:
        detail = ", ".join(
            f"{c}={result.records[c]['value']}" for c in sorted(encodings)
        )
        result.skipped["proof-encoding"] = f"Conflicting package rules: {detail}"
    for (kind, unit, value), codes in groups.items():
        if kind == "proof-encoding" and conflict:
            for key in codes:
                result.records[key]["status"] = "conflict"
            continue
        code = codes[0]
        for key in codes[1:]:
            result.records[key].update(status="merged", merged_into=code)
        if kind == "proof-encoding":
            result.rules.append(
                Rule(code, kind, (Fact.REFERENCES,), partial(_encoding, value=value))
            )
        else:
            result.rules.append(
                Rule(
                    code,
                    kind,
                    (Fact.CALLS, Fact.NAMES),
                    partial(
                        _avoid,
                        unit=unit,
                        label=value,
                        indirect=kind == "avoid-dependency",
                    ),
                )
            )
    return result
