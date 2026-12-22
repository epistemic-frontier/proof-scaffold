"""Single-entry, single-writer ceiling experiment. No CLI option or cache format."""

from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from time import perf_counter
from types import MappingProxyType
from unittest.mock import patch

from skfd.analysis import Fact, Snapshot
from skfd.analysis.blocks import BlockReader, _pieces
from skfd.analysis.cache import CacheStats, _Session
from skfd.analysis.descriptions import MarkupIndex, scan, words
from skfd.analysis.source import Source
from skfd.interop.mm import has_includes
from skfd.interop.style import Analysis
from skfd.lint import Plan, Report
from skfd.verifier.mmverify import MMError


@dataclass(frozen=True, kw_only=True)
class View(Snapshot):
    syntax: MarkupIndex

    def description_markup(self) -> MarkupIndex:
        return self.syntax


def reader(path: Path, plan: Plan) -> BlockReader:
    return BlockReader(
        Source(path, {}, plan.requires, retain=plan.reads), _Session(None, CacheStats())
    )


@dataclass(frozen=True)
class Anchor:
    path: Path
    reads: frozenset[Fact]
    parts: tuple[bytes, ...]
    facts: View

    @classmethod
    def promote(
        cls, path: Path, plan: Plan, facts: Snapshot, data: bytes
    ) -> Anchor | None:
        required = {Fact.DESCRIPTIONS, Fact.OWNERS}
        if (
            not required <= plan.reads
            or facts.imports
            or facts.entry != str(path)
            or not facts._name_revision
            or has_includes(data)
        ):
            return None
        # Tie retained bytes to the exact complete traversal accepted by R16.
        blocks = reader(path, plan)
        parts = tuple(_pieces(BytesIO(data)))
        for part in parts:
            if not part:
                return None
            blocks.revision.update(sha256(blocks.salt + part).digest())
        if blocks.revision.hexdigest() != facts._name_revision:
            return None
        # replace() drops cached properties. Keep syntax but no session or verdict.
        detached = replace(facts, _cache=None, _name_revision=None)
        view = View(**vars(detached), syntax=facts.description_markup())
        return cls(path, plan.reads, parts, view)

    def lookup(self, path: Path, plan: Plan, data: bytes) -> View | None:
        if path != self.path or plan.reads != self.reads:
            return None
        offset = 0
        difference: tuple[int, int] | None = None
        for i, part in enumerate(self.parts):
            if not data.startswith(part, offset):
                if difference is not None:
                    return None
                difference = (i, offset)
            offset += len(part)
        if offset != len(data):
            return None
        if difference is None:
            return self.facts
        index, offset = difference
        old = self.parts[index]
        new = data[offset : offset + len(old)]
        # Allow only alphanumeric substitutions, never delimiters or line breaks.
        if any(
            not (
                chr(a).isascii()
                and chr(b).isascii()
                and chr(a).isalnum()
                and chr(b).isalnum()
            )
            for a, b in zip(old, new, strict=True)
            if a != b
        ):
            return None
        blocks = reader(path, plan)
        try:
            before, _ = blocks._parse(path, old)
            after, _ = blocks._parse(path, new)
        except (MMError, ValueError):
            return None
        if len(before) != len(after):
            return None
        update: tuple[str, int, str] | None = None
        for a0, a1 in zip(before, after, strict=True):
            if a0 == a1:
                continue
            # Includes section markers, complete token bodies and statement lines.
            if a0[:5] != a1[:5] or a1[2] not in ("$a", "$p") or update:
                return None
            label = a0[1]
            start, note = self.facts._description_lines[label]
            if not start or note != a0[5]:
                return None
            update = label, start, a1[5]
        if not update:
            return None
        label, start, text = update
        notes = dict(self.facts._description_lines)
        syntax = dict(self.facts.syntax)
        notes[label] = (start, text)
        syntax[label] = (start, scan(words(text)))
        return replace(
            self.facts,
            _description_lines=MappingProxyType(notes),
            syntax=MappingProxyType(syntax),
        )


_native = Analysis.metamath


@dataclass
class Trial:
    """Keep the first certified revision. All misses go through the native walk."""

    anchor: Anchor | None = None
    route: str = ""
    guard_s: float = 0.0
    review_s: float = 0.0
    promote_s: float = 0.0

    def dispatch(
        self,
        analysis: Analysis,
        path: Path,
        base: Path,
        imports: list[str],
        pins: dict[str, str],
        lint: bool,
        ignored: tuple[str, ...] = (),
    ) -> None:
        start = perf_counter()
        self.route = "native"
        self.guard_s = self.review_s = self.promote_s = 0.0
        if (
            imports
            or pins
            or ignored
            or analysis.ignore_inherited
            or analysis.providers
            or not lint
            or not analysis.review
            or not analysis.cache
            or analysis.files
            or path.parent != base
            or base != analysis.root
            or path.is_symlink()
        ):
            _native(analysis, path, base, imports, pins, lint, ignored)
            return
        data = path.read_bytes()
        if self.anchor:
            selection = analysis.review_plan()
            view = self.anchor.lookup(path, selection, data)
            self.guard_s = perf_counter() - start
            if view is None:
                del data
                _native(analysis, path, base, imports, pins, lint, ignored)
                return
            self.route = "exact" if view is self.anchor.facts else "note"
            start = perf_counter()
            analysis.files.add(path)
            analysis.reports.append(selection.run(view))
            self.review_s = perf_counter() - start
            return

        def capture(plan: Plan, source: Source) -> Report:
            snapshot = source.snapshot()
            # Equivalent to Plan.consume, retaining its initial immutable input.
            result = plan._run(snapshot, source)
            begin = perf_counter()
            self.anchor = Anchor.promote(path, plan, snapshot, data)
            self.promote_s = perf_counter() - begin
            if self.anchor is not None:
                self.route = "fill"
            return result

        with patch.object(Plan, "consume", capture):
            _native(analysis, path, base, imports, pins, lint, ignored)
