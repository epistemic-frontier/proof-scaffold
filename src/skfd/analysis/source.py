"""Stream native Metamath input into analysis facts without executing builders."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping, Sequence, Set
from contextlib import nullcontext
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType

from skfd.core.proof_steps import named_steps
from skfd.interop.mm import (
    Comment,
    CommentHandler,
    IncludeGraph,
    Statement,
    iter_statements,
    read_statements,
)
from skfd.interop.store import Manifest, locate
from skfd.proof.slice import Contract, Formula, Hypothesis, Pair
from skfd.verifier.mmverify import MMError

from . import blocks, demand, usage
from ._calls import Batch
from .blocks import BlockReader, Projections, compact_note
from .cache import AnalysisCache, _Session
from .dependencies import Dependencies, bindings, frame_key
from .facts import (
    Declaration,
    Demand,
    Directive,
    Distinct,
    Fact,
    Origin,
    References,
    Site,
    requirements,
)
from .providers import Library as Library
from .providers import ProviderCache
from .snapshot import CallRow, Note, Snapshot

ALL = frozenset(Fact)


@dataclass
class _Scope:
    hypotheses: list[Hypothesis] = field(default_factory=list)
    groups: list[frozenset[str]] = field(default_factory=list)
    # Positions into the optional source ledger. Only active groups participate.
    positions: list[int] = field(default_factory=list)
    anchored: int = 0
    variables: list[str] = field(default_factory=list)


class _Boxes:
    """Only explicit set.mm section markers establish a mathbox owner."""

    def __init__(self) -> None:
        self.owner = ""
        self.labels: dict[str, Origin] = {}
        self.constants: dict[str, Origin] = {}

    @staticmethod
    def is_marker(words: Comment) -> bool:
        return bool(words) and (words[0][1].startswith("#*#*") or words[0][1] == "(End")

    def comment(self, words: Comment) -> None:
        if not self.is_marker(words):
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
        self._floating: dict[str, list[tuple[int, Hypothesis]]] = defaultdict(list)
        self._essential: list[tuple[int, Hypothesis]] = []
        self._active: list[Hypothesis] = []
        for hyp in ambient:
            self._index(hyp)
        self._symbols: dict[str, str] = {}
        self._disjoint: dict[frozenset[Pair], frozenset[Pair]] = {}
        self._group_stamp: bytes | None = None

    def _index(self, hyp: Hypothesis) -> None:
        rows = self._essential if hyp.kind == "$e" else self._floating[hyp.formula[1]]
        rows.append((len(self._active), hyp))
        self._active.append(hyp)

    def entry(self, reads: list[str]) -> tuple[str, list[Hypothesis]]:
        """Restrict the entry stack to the block's possible frame inputs."""
        symbols = set(reads)
        for _, h in self._essential:
            symbols.update(h.formula)
        incoming: list[Hypothesis] = []
        scopes = []
        for scope in self.scopes:
            selected = [
                h for h in scope.hypotheses if h.kind == "$e" or h.formula[1] in symbols
            ]
            incoming.extend(selected)
            groups = [
                sorted(part) for g in scope.groups if len(part := g & symbols) > 1
            ]
            # Boundaries, even empty ones, determine what a later $} removes.
            scopes.append(([(h.kind, h.label, h.formula) for h in selected], groups))
        encoded = json.dumps(scopes, separators=(",", ":")).encode()
        return sha256(encoded).hexdigest(), incoming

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
            closed = self.scopes.pop()
            if closed.groups:
                self._group_stamp = None
            for h in reversed(closed.hypotheses):
                self._active.pop()
                self.labels.discard(h.label)
                if h.kind == "$e":
                    self._essential.pop()
                else:
                    group = self._floating[h.formula[1]]
                    group.pop()
                    if not group:
                        del self._floating[h.formula[1]]
        elif op == "$d":
            scope.groups.append(frozenset(body))
            self._group_stamp = None
        elif op == "$e" or (op == "$f" and len(body) == 2):
            self.labels.add(label)
            hyp = Hypothesis(op, label, self.formula(body))
            scope.hypotheses.append(hyp)
            self._index(hyp)

    def observe_distinct(
        self, rows: list[Distinct], site: Site, body: list[str]
    ) -> None:
        # Called just before update. A single large $d need not expand into
        # O(n^2) stored pairs. A union of several subgroups can also suffice.
        variables = self.formula(body)
        types = tuple(
            self._floating[v][-1][1].formula[0] if v in self._floating else None
            for v in variables
        )
        active = [
            (group, i)
            for scope in self.scopes
            for group, i in zip(scope.groups, scope.positions, strict=True)
        ]
        wanted = frozenset(variables)
        cover: dict[int, None] = {}
        if len(wanted) >= 2 and len(wanted) == len(body):
            for group, i in active:
                if wanted <= group:
                    cover[i] = None
                    break
            else:
                # Cover all later neighbors of each variable. Never infer an
                # edge from appearance of both endpoints in separate groups.
                for j, v in enumerate(variables[:-1]):
                    left = set(variables[j + 1 :])
                    for group, i in active:
                        if v in group and not group.isdisjoint(left):
                            left.difference_update(group)
                            cover[i] = None
                            if not left:
                                break
                    if left:
                        cover.clear()
                        break
        self.scopes[-1].positions.append(len(rows))
        witnesses = tuple(
            Site(
                rows[i].site.path,
                rows[i].site.line,
                "$d " + " ".join(rows[i].variables),
            )
            for i in cover
        )
        rows.append(Distinct(site, variables, types, witnesses))

    def anchor_distinct(self, rows: list[Distinct], label: str) -> None:
        # The first assertion reached while the group is active is a useful
        # anchor across rewraps. The source coordinates stay on the $d.
        for scope in self.scopes:
            while scope.anchored < len(scope.positions):
                i = scope.positions[scope.anchored]
                scope.anchored += 1
                item = rows[i]
                rows[i] = Distinct(
                    Site(item.site.path, item.site.line, label),
                    item.variables,
                    item.types,
                    item.covered_by,
                )

    def _groups(self) -> Iterator[frozenset[str]]:
        return (group for scope in self.scopes for group in scope.groups)

    def _group_signature(self) -> bytes:
        if self._group_stamp is None:
            groups = (" ".join(sorted(g)) for g in self._groups())
            self._group_stamp = sha256("\n".join(groups).encode()).digest()
        return self._group_stamp

    def _candidates(self, variables: frozenset[str]) -> list[tuple[int, Hypothesis]]:
        candidates = self._essential.copy()
        for variable in variables:
            candidates.extend(self._floating[variable])
        candidates.sort()
        return candidates

    def _rebind(self, previous: Dependencies) -> list[tuple[int, Hypothesis]] | None:
        # Include negative reads. A new $f can affect a symbol previously
        # present only in an essential premise, even with no change to expr.
        if not previous.absent.isdisjoint(self._floating):
            return None
        if not all(v in self._floating for v in previous.bound):
            return None
        candidates = self._candidates(previous.bound)
        # All current essentials participate. If any changed, the previous
        # partition of symbols into bound and absent is no longer evidence.
        if bindings(h for _, h in candidates) != previous.ordered:
            return None
        if self._group_signature() != previous.groups and not previous.agrees(
            self._groups()
        ):
            return None
        return candidates

    def frame(
        self,
        expr: Formula,
        projections: Projections | None = None,
        *,
        session: _Session | None = None,
        label: str = "",
    ) -> Contract:
        if projections is not None and projections.previous is not None:
            positions, stored = next(projections.previous)
            hypotheses = tuple(
                projections.incoming[i] if i >= 0 else self._active[i]
                for i in positions
            )
            pairs = frozenset((x, y) for x, y in stored)
            if session:
                session.stats.frames_reused += 1
            return Contract(hypotheses, expr, self._disjoint.setdefault(pairs, pairs))
        key = None
        if session and session.db is not None:
            key = frame_key(label, expr)
            raw = session.read_frame(key)
            if raw is not None:
                session.stats.frame_checks += 1
                previous = Dependencies.decode(raw)
                rebound = self._rebind(previous)
                if rebound is not None:
                    session.stats.frames_rebound += 1
                    session.stats.frames_reused += 1
                    pairs = previous.disjoint
                    if projections:
                        projections.record(rebound, len(self._active), pairs)
                    return Contract(
                        tuple(h for _, h in rebound),
                        expr,
                        self._disjoint.setdefault(pairs, pairs),
                    )
        # Ignore only $f rows whose variables occur nowhere in the assertion
        # or its $e premises. Preserve interleaving and repeated declarations.
        symbols = set(expr)
        for _, h in self._essential:
            symbols.update(h.formula)
        variables = frozenset(symbols & self._floating.keys())
        candidates = self._candidates(variables)
        frame = Contract.from_active(
            tuple(h for _, h in candidates),
            expr,
            variables,
            frozenset(),
            groups=self._groups(),
        )
        if session:
            session.stats.frames_built += 1
        if session and key is not None and session.db is not None:
            record = Dependencies(
                variables,
                frozenset(symbols - variables),
                bindings(frame.hypotheses),
                self._group_signature(),
                frame.disjoint,
            )
            session.write_frame(key, record.encode())
        if projections is not None:
            projections.record(candidates, len(self._active), frame.disjoint)
        pairs = self._disjoint.setdefault(frame.disjoint, frame.disjoint)
        if pairs is frame.disjoint:
            return frame
        return Contract(frame.hypotheses, expr, pairs)

    @staticmethod
    def literal(frame: Contract) -> str:
        # split() tokens cannot contain whitespace. Different separators make
        # this a lossless key, including kind, order and mandatory DV pairs.
        hypotheses = "\n".join(
            h.kind + " " + " ".join(h.formula) for h in frame.hypotheses
        )
        pairs = " ".join(x + " " + y for x, y in sorted(frame.disjoint))
        return "\t".join((" ".join(frame.conclusion), hypotheses, pairs))


def read_library(
    directory: Path,
    manifest: Manifest,
    requested: Set[Fact],
    cache: AnalysisCache | None = None,
) -> Library:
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
    store = None
    # The store digest deliberately excludes __pycache__. Never use that
    # digest to cache an MM include graph that could reach an excluded file.
    if cache is not None and not any(root.rglob("__pycache__")):
        store = ProviderCache(cache, root, manifest, ownership, compare)
        cached = store.load()
        if cached is not None:
            return cached
    first: dict[str, Site] = {}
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
    library = Library(
        manifest,
        frozenset(labels),
        ambient,
        frozenset(constants),
        MappingProxyType(boxes.labels),
        MappingProxyType(boxes.constants),
        MappingProxyType(first),
    )
    if store is not None:
        store.save(library)
    return library


class Source:
    """Single-use collector. A static checker can consume the same statement stream."""

    def __init__(
        self,
        entry: Path,
        providers: Mapping[str, Library],
        requested: Set[Fact] = ALL,
        *,
        cache: AnalysisCache | None = None,
        retain: Set[Fact] | None = None,
        probe: Sequence[str] = (),
    ) -> None:
        self.entry = entry
        self.cache = cache
        self._blocks: BlockReader | None = None
        # Optional consumer of uninterrupted physical statement blocks.
        self.block_observer: blocks.BlockObserver | None = None
        self._graph: usage.CallGraph | None = None
        self._postings: tuple[usage.Postings, ...] = ()
        self.retain = requirements(requested) if retain is None else frozenset(retain)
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

        if Fact.FRAMES in self.missing:
            self.missing.setdefault(Fact.DISTINCT, self.missing[Fact.FRAMES])
        self.probe = frozenset(probe)
        self.demands: dict[str, Demand | str] = {}
        self.distinct: list[Distinct] = []
        self.directives: list[Directive] = []
        self._preceding: Site | None = None
        self.digests: dict[str, bytes] = {}
        self.exports: dict[str, str | None] = {}
        self.boxes = _Boxes()
        self.indexes: dict[str, Mapping[str, Site]] = {}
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
        self.compared = tuple(self.indexes)
        self.imported_f = {
            f"{name}::{hyp.label}" for name, p in providers.items() for hyp in p.ambient
        }
        self.declarations: dict[str, Declaration] = {}
        self.notes: dict[str, Note] = {}
        self._notes_cover_names = True
        self._name_revision: str | None = None
        self.first: dict[str, Site] = {}
        self.earlier: dict[str, Site] = {}
        self.contracts: dict[str, Contract] = {}
        self.references: dict[str, References] = {}
        self.calls: dict[str, CallRow] = {}
        self._batch = Batch.current() if cache is None else None
        self._import_names: dict[str, str] = {}
        self.overlay: Mapping[Path, Path] = {}
        self._started = False
        self._complete = False

    def _note(self, path: Path, line: int, label: str, op: str, words: Comment) -> None:
        self.notes[label] = compact_note(words)

    def _comment_handler(self, path: Path) -> CommentHandler | None:
        boxes = Fact.OWNERS not in self.missing
        if Fact.DIRECTIVES in self.missing:
            return self.boxes.comment if boxes else None

        def comment(words: Comment) -> None:
            if boxes:
                self.boxes.comment(words)
            if words and words[0][1] == "$j":
                self._directive(path, *compact_note(words))

        return comment

    def _directive(self, path: Path, line: int, text: str) -> None:
        self.directives.append(Directive(str(path), line, text, self._preceding))

    def _with_directives(self, path: Path) -> Iterator[Statement]:
        # Only physical neighbours qualify. Even an empty or reused include
        # breaks adjacency on both sides. A block boundary never does.
        self._preceding = None
        rows = (
            self._blocks(path)
            if self._blocks
            else read_statements(
                path,
                physical=self.overlay.get(path),
                describe=self._note if Fact.DESCRIPTIONS not in self.missing else None,
                on_comment=self._comment_handler(path),
            )
        )
        for row in rows:
            yield row
            _, _, label, op, _ = row
            self._preceding = (
                self.declarations[label].site if op in ("$p", "$a") else None
            )

    def statements(
        self, graph: IncludeGraph
    ) -> Iterator[tuple[Path, int, str, str, list[str]]]:
        if self._started:
            raise RuntimeError("A source collector can be consumed only once")
        self._started = True
        self.overlay = graph.overlay
        cache = self.cache
        if (
            cache
            and self.block_observer is None
            and Fact.FRAMES in self.missing
            and (
                Fact.DESCRIPTIONS in self.missing
                or self.overlay.get(self.entry, self.entry).stat().st_size < blocks._MIN
            )
        ):
            cache = None
        with cache.session() if cache else nullcontext() as decoder:
            self._blocks = BlockReader(self, decoder) if decoder else None
            try:
                yield from self._collect(graph, decoder)
                if self._blocks and self._blocks.complete and len(graph.seen) == 1:
                    self._name_revision = self._blocks.revision.hexdigest()
                if self._graph and Fact.CALLS not in self.missing:
                    self._postings = self._graph.finish()
                if self.block_observer and decoder:
                    self.block_observer.finish(decoder)
            finally:
                self._blocks = None
                self._graph = None
        self._flush_calls()
        self.first.clear()
        self.indexes.clear()
        self._import_names.clear()
        self.imported_f.clear()
        self.frames = _Frames()
        if Fact.REFERENCES in self.missing:
            self.references.clear()
        if Fact.CALLS in self.missing:
            self.calls.clear()
        self._complete = True
        self.release(ALL - self.retain)

    def _collect(
        self, graph: IncludeGraph, decoder: _Session | None
    ) -> Iterator[tuple[Path, int, str, str, list[str]]]:
        for path, line, label, op, body in iter_statements(
            self.entry,
            graph,
            describe=self._note if Fact.DESCRIPTIONS not in self.missing else None,
            on_comment=self.boxes.comment if Fact.OWNERS not in self.missing else None,
            reader=self._with_directives
            if Fact.DIRECTIVES not in self.missing
            else self._blocks,
        ):
            if Fact.FRAMES not in self.missing:
                if Fact.DISTINCT not in self.missing:
                    if op == "$d":
                        self.frames.observe_distinct(
                            self.distinct, Site(str(path), line, "$d"), body
                        )
                    elif op in ("$a", "$p"):
                        self.frames.anchor_distinct(self.distinct, label)
                if self.probe and op == "$v":
                    self.frames.scopes[-1].variables.extend(body)
                self.frames.update(label, op, body)
            if op in ("$c", "$e", "$a", "$p"):
                site = Site(str(path), line, label)
                self.boxes.declare(site, op, body)
                if op != "$c":
                    if (
                        op == "$p"
                        and not self.calls
                        and decoder
                        and decoder.db is not None
                        and Fact.CALLS not in self.missing
                        and (
                            len(graph.seen) > 1
                            or self.overlay.get(self.entry, self.entry).stat().st_size
                            >= usage._MIN_BYTES
                        )
                    ):
                        self._graph = usage.CallGraph(
                            decoder, self.entry, self.exports, self.imported_f
                        )
                        self._graph.assertions.update(
                            k for k, d in self.declarations.items() if d.kind == "$a"
                        )
                    # Mirror the resolver's precedence. A proof cannot supply
                    # its own label. Imported assertions remain visible.
                    if self._graph:
                        if op == "$p" and label in self.calls:
                            # Raw analysis accepts duplicate callers. Use its
                            # ordinary last-value semantics and scan in reverse queries.
                            self._graph = None
                        elif label not in self.exports:
                            self._graph.assertions.discard(label)
                    self._declare(site, op, body, decoder)
                    if self._graph and op in ("$a", "$p"):
                        self._graph.assertions.add(label)
            yield path, line, label, op, body

    def _declare(
        self, site: Site, op: str, body: list[str], decoder: _Session | None
    ) -> None:
        label = site.label
        split = body.index("$=") if op == "$p" and "$=" in body else len(body)
        expr = self.frames.formula(body[:split])
        self.declarations[label] = Declaration(site, op, expr)
        if op == "$e":
            # Raw analysis accepts repeated labels. A later essential can
            # hide an assertion without removing the original comment.
            if label in self.notes:
                self._notes_cover_names = False
            return
        frame = None
        if Fact.FRAMES not in self.missing:
            projections = self._blocks.projections if self._blocks else None
            frame = self.frames.frame(expr, projections, session=decoder, label=label)
        if op == "$p" and label in self.probe and frame is not None:
            if self.imports:
                self.demands[label] = "Local replay requires a linked database"
            elif Fact.FRAMES in self.retain:
                self.demands[label] = demand.replay(
                    label,
                    frame,
                    body[split + 1 :],
                    frozenset(v for s in self.frames.scopes for v in s.variables),
                    (h for s in self.frames.scopes for h in s.hypotheses),
                    (g for s in self.frames.scopes for g in s.groups),
                    self.contracts,
                )
        if frame is not None and Fact.FRAMES in self.retain:
            self.contracts[label] = frame
        if op != "$p":
            return
        if Fact.PROOFS not in self.missing:
            # Domain separation between uncompressed tokens and compressed
            # header/code. Line-wrapping in the encoded letters is immaterial.
            proof_tokens = body[split + 1 :]
            if proof_tokens[:1] == ["("] and ")" in proof_tokens:
                boundary = proof_tokens.index(")") + 1
                text = (
                    " ".join(proof_tokens[:boundary])
                    + " "
                    + "".join(proof_tokens[boundary:])
                )
            else:
                text = " ".join(proof_tokens)
            self.digests[label] = sha256(text.encode()).digest()
        if Fact.MATCHES not in self.missing and frame is not None:
            key = self.frames.literal(frame)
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
            self._flush_calls()
            why = f"{label}: missing compressed header terminator"
            self.missing.setdefault(Fact.REFERENCES, why)
            self.missing.setdefault(Fact.CALLS, why)
            return
        end = proof.index(")") if packed else len(proof)
        refs = proof[1:end] if packed else proof
        if Fact.REFERENCES not in self.missing:
            self.references[label] = References(packed, tuple(refs))
        if Fact.CALLS in self.missing or frame is None:
            return
        if self._graph:
            restored = self._graph.restore(
                label, proof, len(frame.hypotheses) if packed else 0, self.frames.labels
            )
            if restored is not None:
                self.calls[label] = restored
                return
        try:
            if not proof or "?" in proof or (packed and end + 1 == len(proof)):
                raise MMError("unfinished proof")
            # Resolve each compressed slot once. A hypothesis still occupies
            # its slot, but contributes no assertion call.
            slots: list[str | None] = [None] * len(frame.hypotheses) if packed else []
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
            if self._batch is not None:
                if self._batch.append(
                    label, slots, proof[end + 1 :] if packed else None
                ):
                    self._flush_calls()
                return
            counts: dict[str, int]
            if packed and decoder:
                counts = decoder.counts(slots, proof[end + 1 :])
            elif packed:
                counts = Counter(named_steps(slots, proof[end + 1 :]))
            else:
                counts = Counter(name for name in slots if name is not None)
            self.calls[label] = tuple(counts), tuple(counts.values())
            if decoder:
                decoder.stats.calls_built += 1
            if self._graph:
                self._graph.record(label, refs, self.calls[label])
        except MMError as exc:
            self._flush_calls()
            self.missing.setdefault(Fact.CALLS, f"{label}: {exc}")

    def _flush_calls(self) -> None:
        if self._batch is not None:
            failure = self._batch.flush(self.calls)
            if failure:
                self.missing.setdefault(Fact.CALLS, failure)

    def release(self, facts: Set[Fact]) -> None:
        """Relinquish our references. Already issued snapshots keep their data."""
        if not self._complete:
            raise RuntimeError("Incomplete entry")
        retired = facts - self.missing.keys()
        if not retired:
            return
        self.missing = {**self.missing, **dict.fromkeys(retired, "Released")}
        if Fact.DISTINCT in retired:
            self.distinct = []
        if Fact.DIRECTIVES in retired:
            self.directives = []
            self._preceding = None
        if Fact.PROOFS in retired:
            self.digests = {}
        if Fact.DESCRIPTIONS in retired:
            self.notes = {}
        if Fact.FRAMES in retired:
            self.contracts = {}
            self.demands = {}
        if Fact.MATCHES in retired:
            self.earlier = {}
        if Fact.NAMES in retired:
            self.exports = {}
        if Fact.OWNERS in retired:
            self.boxes = _Boxes()
        if Fact.REFERENCES in retired:
            self.references = {}
        if Fact.CALLS in retired:
            self.calls = {}
            self._postings = ()

    def snapshot(self) -> Snapshot:
        if not self._complete:
            raise RuntimeError("Incomplete entry")
        return Snapshot(
            str(self.entry),
            MappingProxyType(self.imports),
            self.compared,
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
            self._postings,
            self.cache,
            self._notes_cover_names and Fact.DESCRIPTIONS not in self.missing,
            self._name_revision,
            tuple(self.distinct),
            MappingProxyType(self.digests),
            MappingProxyType(self.demands),
            tuple(self.directives),
        )


def analyze(
    entry: Path,
    *,
    root: Path | None = None,
    imports: Sequence[str] = (),
    pins: Mapping[str, str] | None = None,
    requested: Set[Fact] = ALL,
    cache: AnalysisCache | None = None,
    probe: Sequence[str] = (),
) -> Snapshot:
    """Analyze an explicit .mm entry with optional installed direct imports.

    The root bounds includes and supplies the local store. For project discovery
    and ordinary static diagnostics use skfd lint. Only the named probes
    run a local proof replay. No proof verdict is issued.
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
        providers[name] = read_library(directory, manifest, requested, cache)
    stream = Source(path, providers, requested, cache=cache, probe=probe)
    for _ in stream.statements(IncludeGraph(base)):
        pass
    return stream.snapshot()
