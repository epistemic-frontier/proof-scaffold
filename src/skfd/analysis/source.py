"""Stream native Metamath input into analysis facts without executing builders."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Mapping, Sequence, Set
from dataclasses import dataclass, field
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from types import MappingProxyType

from skfd.core.proof_steps import named_steps
from skfd.interop.mm import Comment, IncludeGraph, iter_statements
from skfd.interop.store import Manifest, locate
from skfd.proof.slice import Contract, Formula, Hypothesis
from skfd.verifier.mmverify import MMError

from .facts import Declaration, Fact, Origin, References, Site, Words, requirements
from .snapshot import Snapshot

ALL = frozenset(Fact)


@dataclass
class _Scope:
    hypotheses: list[Hypothesis] = field(default_factory=list)
    groups: list[frozenset[str]] = field(default_factory=list)


class _Boxes:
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
        if op in ("$a", "$p", "$e"):
            self.labels[site.label] = Origin(self.owner, site)
        elif op == "$c":
            for name in body:
                self.constants[name] = Origin(
                    self.owner, Site(site.path, site.line, name)
                )


class _Frames:
    def __init__(self, ambient: Sequence[Hypothesis] = ()) -> None:
        self.scopes: list[_Scope] = [_Scope(list(ambient))]
        self.labels = {h.label for h in ambient}
        self._active: tuple[Hypothesis, ...] | None = None
        self._variables: frozenset[str] | None = None
        self._symbols: dict[str, str] = {}
        self._anonymous: dict[Formula, Hypothesis] = {}

    def formula(self, body: list[str]) -> Formula:
        # Entries contain millions of occurrences of a small vocabulary.
        # Keep the pool scoped to this analysis, including imported formulas.
        intern = self._symbols.setdefault
        return tuple(intern(word, word) for word in body)

    def update(self, label: str, op: str, body: list[str]) -> None:
        scope = self.scopes[-1]
        if op == "${":
            self.scopes.append(_Scope())
        elif op == "$}" and len(self.scopes) > 1:
            for h in self.scopes.pop().hypotheses:
                self.labels.discard(h.label)
                self._active = None
                if h.kind == "$f":
                    self._variables = None
        elif op == "$d":
            scope.groups.append(frozenset(body))
        elif op == "$e" or (op == "$f" and len(body) == 2):
            self.labels.add(label)
            self._active = None
            if op == "$f":
                self._variables = None
            scope.hypotheses.append(Hypothesis(op, label, self.formula(body)))

    def frame(self, expr: Formula) -> Contract:
        if self._active is None:
            self._active = tuple(h for s in self.scopes for h in s.hypotheses)
        if self._variables is None:
            self._variables = frozenset(
                h.formula[1] for h in self._active if h.kind == "$f"
            )
        return Contract.from_active(
            self._active,
            expr,
            self._variables,
            frozenset(),
            groups=(group for scope in self.scopes for group in scope.groups),
        )

    def _anonymous_hyp(self, h: Hypothesis) -> Hypothesis:
        if h.kind == "$e":
            return Hypothesis(h.kind, "", h.formula)
        if h.formula not in self._anonymous:
            self._anonymous[h.formula] = Hypothesis(h.kind, "", h.formula)
        return self._anonymous[h.formula]

    def literal(self, frame: Contract) -> Contract:
        # Erase local hypothesis names only on the comparison key.
        return Contract(
            tuple(self._anonymous_hyp(h) for h in frame.hypotheses),
            frame.conclusion,
            frame.disjoint,
        )


@dataclass(frozen=True)
class Library:
    """Direct provider summary. Full proof bodies never enter the import cache."""

    manifest: Manifest
    assertions: frozenset[str] = frozenset()
    ambient: tuple[Hypothesis, ...] = ()
    constants: frozenset[str] = frozenset()
    labels: Mapping[str, Origin] = field(default_factory=dict)
    symbols: Mapping[str, Origin] = field(default_factory=dict)
    first: Mapping[Contract, Site] = field(default_factory=dict)

    @property
    def comparable(self) -> bool:
        return self.manifest.language == "mm" and not self.manifest.dependencies


def read_library(directory: Path, manifest: Manifest, requested: Set[Fact]) -> Library:
    """The caller has checked the selected payload and dependency pin."""
    if manifest.language != "mm":
        return Library(manifest)
    root = directory / "files"
    labels: set[str] = set()
    constants: set[str] = set()
    boxes = _Boxes()
    ownership = Fact.OWNERS in requested
    frames = _Frames()
    compare = Fact.MATCHES in requested and not manifest.dependencies
    first: dict[Contract, Site] = {}
    for src, line, label, op, body in iter_statements(
        root / manifest.entry,
        IncludeGraph(root),
        on_comment=boxes.comment if ownership else None,
    ):
        if op in ("$a", "$p"):
            labels.add(label)
        elif ownership and op == "$c":
            constants.update(body)
        if boxes.owner:
            boxes.declare(Site(str(src), line, label), op, body)
        if compare or manifest.foundation:
            frames.update(label, op, body)
        if compare and op == "$p" and "$=" in body:
            frame = frames.frame(frames.formula(body[: body.index("$=")]))
            first.setdefault(frames.literal(frame), Site(str(src), line, label))
    ambient = tuple(
        h for h in frames.scopes[0].hypotheses if h.kind == "$f" and manifest.foundation
    )
    return Library(
        manifest,
        frozenset(labels),
        ambient,
        frozenset(constants),
        MappingProxyType(boxes.labels),
        MappingProxyType(boxes.constants),
        MappingProxyType(first),
    )


class Source:
    """Single-use collector. A static checker can consume the same statement stream."""

    def __init__(
        self, entry: Path, providers: Mapping[str, Library], requested: Set[Fact] = ALL
    ):
        self.entry = entry
        self.imports = {n: p.manifest.sha256 for n, p in providers.items()}
        self.missing = {
            f: "Not requested" for f in Fact if f not in requirements(requested)
        }
        if any(p.manifest.language == "py" for p in providers.values()):
            for f in (Fact.NAMES, Fact.FRAMES, Fact.MATCHES, Fact.OWNERS, Fact.CALLS):
                self.missing.setdefault(f, "Python exports unknown")
        if any(p.manifest.foundation and not p.comparable for p in providers.values()):
            for f in (Fact.FRAMES, Fact.MATCHES, Fact.OWNERS, Fact.CALLS):
                self.missing.setdefault(f, "Foundation has its own imports")

        self.exports: dict[str, str | None] = {}
        self.boxes = _Boxes()
        self.indexes: dict[str, Mapping[Contract, Site]] = {}
        ambient: list[Hypothesis] = []
        if Fact.NAMES not in self.missing or Fact.OWNERS not in self.missing:
            for name, p in providers.items():
                for label in p.assertions:
                    self.exports[label] = None if label in self.exports else name
                    self.exports[f"{name}::{label}"] = name
        symbols = Counter(k for p in providers.values() for k in p.constants)
        for name, p in providers.items():
            if Fact.OWNERS not in self.missing:
                for key, origin in p.labels.items():
                    self.boxes.labels[f"{name}::{key}"] = origin
                    if self.exports.get(key) == name:
                        self.boxes.labels[key] = origin
                for key, origin in p.symbols.items():
                    if symbols[key] == 1:
                        self.boxes.constants[key] = origin
            if p.comparable and Fact.MATCHES not in self.missing:
                self.indexes[name] = p.first
            ambient.extend(p.ambient)
        self.frames = _Frames(ambient)
        self.imported_f = {
            f"{name}::{hyp.label}" for name, p in providers.items() for hyp in p.ambient
        }
        self.declarations: dict[str, Declaration] = {}
        self.notes: dict[str, Words] = {}
        self.first: dict[Contract, Site] = {}
        self.earlier: dict[str, Site] = {}
        self.contracts: dict[str, Contract] = {}
        self.references: dict[str, References] = {}
        self.calls: dict[str, Mapping[str, int]] = {}
        self._import_names: dict[str, str] = {}
        self._started = False
        self._complete = False

    def _note(self, path: Path, line: int, label: str, op: str, words: Comment) -> None:
        # Keep one record per non-empty line, reconstruct token positions on demand.
        self.notes[label] = tuple(
            (number, " ".join(w for _, w in group))
            for number, group in groupby(words, key=itemgetter(0))
        )

    def statements(
        self, graph: IncludeGraph
    ) -> Iterator[tuple[Path, int, str, str, list[str]]]:
        if self._started:
            raise RuntimeError("A source collector can be consumed only once")
        self._started = True
        for path, line, label, op, body in iter_statements(
            self.entry,
            graph,
            describe=self._note if Fact.DESCRIPTIONS not in self.missing else None,
            on_comment=self.boxes.comment if Fact.OWNERS not in self.missing else None,
        ):
            if Fact.FRAMES not in self.missing:
                self.frames.update(label, op, body)
            if op in ("$c", "$e", "$a", "$p"):
                site = Site(str(path), line, label)
                self.boxes.declare(site, op, body)
                if op != "$c":
                    self._declare(site, op, body)
            yield path, line, label, op, body
        self.first.clear()
        self._import_names.clear()
        self._complete = True

    def _declare(self, site: Site, op: str, body: list[str]) -> None:
        label = site.label
        split = body.index("$=") if op == "$p" and "$=" in body else len(body)
        expr = self.frames.formula(body[:split])
        self.declarations[label] = Declaration(site, op, expr)
        if op == "$e":
            return
        if Fact.FRAMES not in self.missing:
            self.contracts[label] = self.frames.frame(expr)
        if op != "$p":
            return
        if Fact.MATCHES not in self.missing:
            key = self.frames.literal(self.contracts[label])
            for index in self.indexes.values():
                if key in index:
                    self.earlier[label] = index[key]
                    break
            if key in self.first:
                self.earlier.setdefault(label, self.first[key])
            else:
                self.first[key] = site
        if Fact.REFERENCES in self.missing and Fact.CALLS in self.missing:
            return
        proof = body[split + 1 :]
        packed = proof[:1] == ["("]
        if packed and ")" not in proof:
            why = f"{label}: missing compressed header terminator"
            self.missing.setdefault(Fact.REFERENCES, why)
            self.missing.setdefault(Fact.CALLS, why)
            return
        end = proof.index(")") if packed else len(proof)
        refs = proof[1:end] if packed else proof
        if Fact.REFERENCES not in self.missing:
            self.references[label] = References(packed, tuple(refs))
        if Fact.CALLS in self.missing:
            return
        try:
            if not proof or "?" in proof or (packed and end + 1 == len(proof)):
                raise MMError("unfinished proof")
            # Resolve each compressed slot once. A hypothesis still occupies
            # its slot, but contributes no assertion call.
            slots: list[str | None] = (
                [None] * len(self.contracts[label].hypotheses) if packed else []
            )
            for ref in refs:
                local = self.declarations.get(ref)
                if local and local.kind != "$e" and ref != label:
                    slots.append(local.site.label)
                elif ref in self.exports:
                    slots.append(self._import_names.setdefault(ref, ref))
                elif ref in self.frames.labels or ref in self.imported_f:
                    slots.append(None)
                else:
                    raise MMError(f"unknown or inactive proof label {ref!r}")
            if packed:
                counts = Counter(named_steps(slots, proof[end + 1 :]))
            else:
                counts = Counter(name for name in slots if name is not None)
            self.calls[label] = MappingProxyType(dict(counts))
        except MMError as exc:
            self.missing[Fact.CALLS] = f"{label}: {exc}"

    def snapshot(self) -> Snapshot:
        if not self._complete:
            raise RuntimeError("Incomplete entry")
        return Snapshot(
            str(self.entry),
            MappingProxyType(self.imports),
            tuple(self.indexes),
            MappingProxyType(self.declarations),
            MappingProxyType(self.missing),
            MappingProxyType(self.notes),
            MappingProxyType(self.exports),
            MappingProxyType(self.contracts),
            MappingProxyType(self.earlier),
            MappingProxyType(self.boxes.labels),
            MappingProxyType(self.boxes.constants),
            MappingProxyType(self.references),
            MappingProxyType(self.calls),
        )


def analyze(
    entry: Path,
    *,
    root: Path | None = None,
    imports: Sequence[str] = (),
    pins: Mapping[str, str] | None = None,
    requested: Set[Fact] = ALL,
) -> Snapshot:
    """Analyze an explicit .mm entry with optional installed direct imports.

    The root bounds includes and supplies the local store. For project discovery
    and ordinary static diagnostics use skfd lint. No proof execution here.
    """
    if entry.is_symlink():
        raise ValueError("Expected a regular source file")
    path = entry.resolve()
    base = (root or path.parent).resolve()
    if not path.is_relative_to(base):
        raise ValueError("Entry outside source root")
    providers: dict[str, Library] = {}
    for name in dict.fromkeys(imports):
        directory = locate(base, name)
        if directory is None:
            raise ValueError(f"Missing proof import {name!r} on SKFD_PATH")
        manifest = Manifest.read(directory)
        if pins and name in pins and pins[name] != manifest.sha256:
            raise ValueError(f"Wrong payload SHA-256 for {name}")
        providers[name] = read_library(directory, manifest, requested)
    stream = Source(path, providers, requested)
    for _ in stream.statements(IncludeGraph(base)):
        pass
    return stream.snapshot()
