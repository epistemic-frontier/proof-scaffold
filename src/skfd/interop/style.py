"""Static checks and conservative source formatting. Never import the user's code."""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

from skfd.analysis import AnalysisCache, ChangeLog, Fact, Queries, Unavailable
from skfd.analysis.advice import advise
from skfd.analysis.source import Library, Source, read_library
from skfd.lint import Plan, Report, plan
from skfd.lint.model import Observation
from skfd.lint.packages import Inherited, resolve
from skfd.verifier.mmverify import MMError

from .mm import IncludeGraph, iter_statements
from .static_blocks import StaticBlocks
from .store import Manifest, locate

_ENCODED = re.compile("[A-Z]+")
_MISPLACED_SAVE = re.compile(r"(?<![A-T])Z")


def _valid_encoding(code: str) -> bool:
    # A nonempty sequence of [U-Y]*[A-T]Z? groups. Avoid allocating a
    # regex backtracking state per proof step on a long compressed proof.
    return (
        _ENCODED.fullmatch(code) is not None
        and code[-1] not in "UVWXY"
        and ("Z" not in code or _MISPLACED_SAVE.search(code) is None)
    )


@dataclass(frozen=True)
class Issue:
    path: str
    line: int
    code: str
    message: str


@dataclass
class Analysis:
    root: Path
    issues: list[Issue] = field(default_factory=list)
    files: set[Path] = field(default_factory=set)
    exports: dict[Path, set[str]] = field(default_factory=dict)

    review: bool = False
    review_targets: tuple[str, ...] = ()
    reports: list[Report] = field(default_factory=list)
    providers: dict[str, Library] = field(default_factory=dict)
    review_rules: tuple[str, ...] = ()
    ignore_inherited: tuple[str, ...] = ()
    cache: AnalysisCache | None = None

    capture: bool = False
    snapshot: Queries | None = None
    baseline: Queries | None = None
    axiom_prefixes: tuple[str, ...] = ("ax-",)
    caller_limit: int | None = 2
    probe: tuple[str, ...] = ()
    bounds: tuple[str, ...] = ()
    changes: ChangeLog | None = None
    advice: bool = False
    donor: Path | None = None
    delta: bool = False
    overlay: dict[Path, Path] = field(default_factory=dict)
    absent: set[Path] = field(default_factory=set)
    inherit_delta: bool = False

    def review_plan(self) -> Plan:
        return plan(
            select=self.review_rules,
            targets=self.review_targets,
            axiom_prefixes=self.axiom_prefixes,
            caller_limit=self.caller_limit,
            probe=self.probe,
            bounds=self.bounds,
            changes=self.changes,
            delta=self.delta,
        )

    def imported(self, name: str, expected: str | None) -> set[str] | None:
        directory = locate(self.root, name)
        if directory is None:
            raise ValueError(f"Missing proof import {name!r} on SKFD_PATH")
        m = Manifest.read(directory)
        if expected and expected != m.sha256:
            raise ValueError(f"Wrong payload SHA-256 for {name}")
        base = directory / "files"
        if self.review and name not in self.providers:
            lib = read_library(directory, m, self.review_plan().requires, self.cache)
            self.providers[name] = lib
            if m.language == "mm":
                self.exports[base] = set(lib.assertions).union(
                    h.label for h in lib.ambient
                )
        if m.language != "mm":
            # Discovering Python exports requires executing the builder.
            return None
        if base not in self.exports:
            labels: set[str] = set()
            depth = 0
            for _, _, label, op, _ in iter_statements(
                base / m.entry, IncludeGraph(base)
            ):
                if op in ("$p", "$a") or (m.foundation and not depth and op == "$f"):
                    labels.add(label)
                depth += int(op == "${") - int(op == "$}")
            self.exports[base] = labels
        return self.exports[base]

    def metamath(
        self,
        path: Path,
        base: Path,
        imports: list[str],
        pins: dict[str, str],
        lint: bool,
        ignored: tuple[str, ...] = (),
    ) -> None:
        graph = IncludeGraph(base, overlay=self.overlay, absent=self.absent)
        known: set[str] = set()
        dynamic = False
        if lint:
            for name in imports:
                labels = self.imported(name, pins.get(name))
                if labels is None:
                    dynamic = True
                else:
                    known.update(labels)
                    known.update(f"{name}::{label}" for label in labels)
        before = len(self.issues)
        selection = self.review_plan() if lint and self.review else None
        inherited = Inherited()
        if selection and (not self.review_rules or self.inherit_delta) and imports:
            inherited = resolve(
                self.root,
                {k: self.providers[k].manifest for k in imports},
                (*self.ignore_inherited, *ignored),
            )
            selection = replace(selection, rules=(*selection.rules, *inherited.rules))
        extra = {Fact.FRAMES, Fact.DESCRIPTIONS} if self.advice else set()
        collector = (
            Source(
                path,
                {k: self.providers[k] for k in imports},
                selection.requires | extra,
                cache=self.cache,
                retain=selection.reads | extra,
                probe=() if self.capture and not self.delta else selection.probe,
            )
            if selection
            else None
        )
        statements = (
            collector.statements(graph) if collector else iter_statements(path, graph)
        )
        declared: set[str] = set()
        active: set[str] = set()
        scopes: list[tuple[Path, int, set[str]]] = [(path, 1, set())]
        stats = self.cache.stats if collector and self.cache else None
        blocks = None
        if collector and stats and not dynamic:
            blocks = StaticBlocks(self.issues, scopes, known, declared, active)
            collector.block_observer = blocks
        current, number = path, 1

        def error(code: str, message: str) -> None:
            self.issues.append(Issue(str(current), number, code, message))

        try:
            for current, number, label, op, body in statements:
                if op == "${":
                    scopes.append((current, number, set()))
                    continue
                if op == "$}":
                    if len(scopes) == 1:
                        error("MM003", "Unexpected scope end")
                    else:
                        expired = scopes.pop()[2]
                        active.difference_update(expired)
                        if blocks:
                            blocks.popped(expired)
                    continue
                if not lint:
                    continue
                block_reused = blocks is not None and blocks.reuse
                syntax_reused = block_reused
                check_names = not block_reused
                if check_names and op == "$p" and blocks is not None:
                    syntax_reused, check_names = blocks.proof(body)
                if stats:
                    if syntax_reused:
                        stats.static_bodies_reused += 1
                        if op == "$p":
                            stats.static_proofs_reused += 1
                            if check_names:
                                stats.static_proofs_rebound += 1
                            elif not block_reused:
                                stats.static_proofs_guarded += 1
                    else:
                        stats.static_bodies_checked += 1
                        if op == "$p":
                            stats.static_proofs_checked += 1
                if check_names and op == "$p":
                    if not syntax_reused and (
                        body.count("$=") != 1 or body[0] == "$=" or body[-1] == "$="
                    ):
                        error("MM001", "Expected a formula and a nonempty proof")
                        continue
                    refs = body[body.index("$=") + 1 :]
                    if not syntax_reused and "?" in refs:
                        error("MM004", f"Unfinished proof {label}")
                        continue
                    if refs[0] == "(":
                        if not syntax_reused and ")" not in refs:
                            error("MM006", "Unclosed compressed proof header")
                            continue
                        end = refs.index(")")
                        if not syntax_reused and not _valid_encoding(
                            "".join(refs[end + 1 :])
                        ):
                            error("MM006", "Invalid compressed proof encoding")
                        refs = refs[1:end]
                    if blocks:
                        blocks.references(refs)
                    for ref in refs:
                        if (
                            ref not in active
                            and ref not in known
                            and (not dynamic or ref in declared)
                        ):
                            error(
                                "MM005",
                                f"{label} uses unknown or inactive label {ref!r}",
                            )
                            break
                elif (
                    not block_reused
                    and op == "$d"
                    and (len(body) < 2 or len(set(body)) != len(body))
                ):
                    error(
                        "MM001",
                        "Distinct variable lists require at least two different variables",
                    )
                elif not block_reused and op == "$f" and len(body) != 2:
                    error("MM001", "Expected a typecode and a variable")
                elif op == "$c" and len(scopes) > 1:
                    error("MM003", "Constant declaration in a local scope")
                if not syntax_reused and any(
                    token.startswith("$") and not (op == "$p" and token == "$=")
                    for token in body
                ):
                    error("MM001", "Unexpected directive in statement")
                if label:
                    if label in declared or label in known:
                        error("MM002", f"Duplicate label {label!r}")
                    declared.add(label)
                    active.add(label)
                    if op in ("$f", "$e"):
                        scopes[-1][2].add(label)
            if len(scopes) > 1:
                current, number, _ = scopes[-1]
                error("MM003", "Unclosed scope")
            if (
                lint
                and not declared
                and path not in self.absent
                and not self.overlay.get(path, path).stat().st_size
            ):
                error("MM001", "Empty Metamath source")
        except (ValueError, MMError) as exc:
            if graph.active:
                current = graph.active[-1]
            error("MM001", str(exc))
        if selection and collector and len(self.issues) == before:
            if self.capture:
                self.snapshot = collector.snapshot()
            else:
                facts = collector.snapshot() if self.advice else None
                report = (
                    selection.consume(collector)
                    if self.baseline is None
                    else selection.consume(collector, base=self.baseline)
                )
                if facts is not None:
                    try:
                        only = None
                        if self.delta:
                            only = {
                                (f.label, str(f.evidence["forbidden"]))
                                for f in report.findings
                                if isinstance(f, Observation) and f.code == "RV026"
                            }
                        report.advice = advise(facts, self.donor, only=only)
                    except Unavailable as exc:
                        report.skipped["advice"] = str(exc)
                inherited.annotate(report)
                self.reports.append(report)
        self.files.update(graph.seen)

    def python(self, path: Path, imports: list[str] | None) -> None:
        self.files.add(path)
        try:
            data = path.read_bytes()
            tree = ast.parse(data, filename=str(path))
            compile(tree, str(path), "exec")
        except SyntaxError as exc:
            self.issues.append(Issue(str(path), exc.lineno or 1, "PY001", exc.msg))
            return
        if imports is None:
            return
        names = set(imports) | {d.replace("-", "_") for d in imports}
        for name in imports:
            directory = locate(self.root, name)
            if directory:
                names.add(Manifest.read(directory).module)
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Subscript)
                and isinstance(node.value, ast.Attribute)
                and node.value.attr == "deps"
                and isinstance(node.value.value, ast.Name)
                and node.value.value.id == "ctx"
                and isinstance(node.slice, ast.Constant)
            ):
                continue
            dep = node.slice.value
            if isinstance(dep, str) and dep not in names:
                self.issues.append(
                    Issue(
                        str(path),
                        node.lineno,
                        "PY002",
                        f"Undeclared ctx.deps import {dep!r}. Check build-dependencies or --require.",
                    )
                )


_LEXEMES = re.compile(rb"(?<!\S)\$\((?=\s).*?(?<!\S)\$\)(?!\S)|\S+", re.S)


def _wrap(raw: bytes, newline: bytes, width: int) -> bytes:
    """Reflow at token boundaries. Keep scopes, proofs and comments readable."""
    out = bytearray()
    line = bytearray()
    depth = 0
    indent = 0

    def flush() -> None:
        if line:
            out.extend(line)
            out.extend(newline)
            line.clear()

    for match in _LEXEMES.finditer(raw):
        word = match.group()
        if word.startswith(b"$("):
            flush()
            out.extend(b" " * indent + word + newline)
        elif word in (b"${", b"$}"):
            flush()
            if word == b"$}":
                depth = max(0, depth - 1)
            out.extend(b"  " * depth + word + newline)
            if word == b"${":
                depth += 1
            indent = 2 * depth
        else:
            if line and len(line) + 1 + len(word) > width:
                flush()
                indent = 2 * depth + 2
            line.extend(b" " if line else b" " * indent)
            line.extend(word)
            if word in (b"$.", b"$]", b"$="):
                flush()
                indent = 2 * depth + (2 if word == b"$=" else 0)
    flush()
    return bytes(out)


def format_mm(raw: bytes, width: int | None = None) -> bytes:
    """Keep line breaks, indent width, aligned statements and exact comment bytes."""
    data = bytearray()
    previous = b""
    end = 0
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    if width:
        result = _wrap(raw, newline, width)
    else:
        for item in _LEXEMES.finditer(raw):
            gap = raw[end : item.start()]
            if b"\n" in gap:
                data.extend(newline * gap.count(b"\n"))
                data.extend(gap.rpartition(b"\n")[2].expandtabs(4))
            elif not previous or previous == b"$.":
                data.extend(gap.expandtabs(4))
            else:
                data.extend(b" ")
            previous = item.group()
            data.extend(previous)
            end = item.end()
        if data:
            data.extend(newline)
        result = bytes(data)
    if re.sub(rb"\s+", b" ", result).strip() != re.sub(rb"\s+", b" ", raw).strip():
        raise ValueError("Refusing to change Metamath tokens")
    return result


def format_python(path: Path, raw: bytes, width: int | None = None) -> bytes:
    ruff = shutil.which("ruff")
    if not ruff:
        raise ValueError(
            "Python formatting requires Ruff. Install proof-scaffold[style]."
        )
    cmd = [
        ruff,
        "format",
        "--isolated",
        "--no-cache",
        "--stdin-filename",
        str(path),
        "-",
    ]
    if width:
        cmd[2:2] = ["--line-length", str(width)]
    result = subprocess.run(cmd, input=raw, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip())
    if ast.dump(ast.parse(raw)) != ast.dump(ast.parse(result.stdout)):
        raise ValueError(f"Refusing to change the Python syntax tree in {path}")
    return result.stdout


def replace_source(path: Path, before: bytes, after: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        stage = Path(temp.name)
        temp.write(after)
    try:
        if path.is_symlink() or path.read_bytes() != before:
            raise ValueError(f"File changed while formatting {path}")
        shutil.copymode(path, stage)
        os.replace(stage, path)
    finally:
        stage.unlink(missing_ok=True)
