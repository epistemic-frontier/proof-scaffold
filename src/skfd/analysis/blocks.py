"""Private block reuse for native review. The MM reader owns every boundary."""

from __future__ import annotations

import io
import json
import re
import zlib
from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, nullcontext
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO, Protocol

from skfd.interop.mm import Comment, Statement, read_statements, stream_statements
from skfd.proof.slice import Hypothesis, Pair
from skfd.verifier.mmverify import MMError

from .cache import _Session
from .facts import Fact
from .snapshot import Note

if TYPE_CHECKING:
    from .source import Source

# Anchor selection only affects reuse. An apparent terminator in a comment
# cannot commit an incomplete block. Keep the lookahead and record bounded.
_MIN = 16 * 1024
_WINDOW = 512 * 1024
_END = re.compile(rb"\$[.}][ \t]*\r?\n")
Event = tuple[int, str, str, str, int, str]


class BlockObserver(Protocol):
    """A consumer sharing the same statement stream and transaction."""

    def observe(
        self, db: _Session, events: Sequence[Event]
    ) -> AbstractContextManager[None]: ...
    def finish(self, db: _Session) -> None: ...


Projection = tuple[list[int], list[tuple[str, str]]]


def compact_note(words: Comment) -> Note:
    if not words:
        return (0, "")
    start, first = words[0]
    text = [first]
    previous = start
    for number, word in words[1:]:
        text.append(" " if number == previous else "\n" * (number - previous))
        text.append(word)
        previous = number
    return start, "".join(text)


def _pieces(stream: BinaryIO) -> Iterator[bytes]:
    pending = b""
    while True:
        data = pending + stream.read(_WINDOW - len(pending))
        if not data:
            return
        start = 0
        for match in _END.finditer(data):
            end = match.end()
            if end - start < _MIN:
                continue
            if (
                end - start < _WINDOW // 2
                and zlib.crc32(data[max(start, end - 64) : end]) & 127
            ):
                continue
            # Avoid likely cuts in commented-out MM (including set.mm WIP).
            # The lexer still certifies each selected cut before publication.
            if data.rfind(b"$(", start, end) > data.rfind(b"$)", start, end):
                continue
            yield data[start:end]
            start = end
        if len(data) < _WINDOW:
            if start < len(data):
                yield data[start:]
            return
        if not start:
            # No candidate boundary within the lookahead.
            yield b""
            return
        pending = data[start:]


class Projections:
    """Entry bindings use filtered ordinals. Locals count from the stack top."""

    def __init__(
        self, incoming: list[Hypothesis], rows: list[Projection] | None
    ) -> None:
        self.incoming = incoming
        # Hold incoming objects through any pop. Process-local identities
        # distinguish equal redeclarations and never appear on disk.
        self._index = {id(h): i for i, h in enumerate(incoming)} if rows is None else {}
        self.rows: list[Projection] = rows if rows is not None else []
        self.previous = iter(rows) if rows is not None else None

    def record(
        self,
        candidates: list[tuple[int, Hypothesis]],
        size: int,
        disjoint: frozenset[Pair],
    ) -> None:
        positions = [self._index.get(id(h), i - size) for i, h in candidates]
        self.rows.append((positions, sorted(disjoint)))


class BlockReader:
    def __init__(self, source: Source, session: _Session) -> None:
        self.source = source
        self.session = session
        self.describe = Fact.DESCRIPTIONS not in source.missing
        # Only a complete traversal can certify unchanged local names.
        self.revision = sha256()
        self.complete = True
        self.project_frames = Fact.FRAMES not in source.missing
        self.owners = Fact.OWNERS not in source.missing
        self.directives = Fact.DIRECTIVES not in source.missing
        # Populate independent per-assertion evidence even on an R5 upgrade.
        self.salt = b"skfd.mm.block.3" + bytes((self.describe, self.owners))
        if self.directives:
            self.salt += b".directives.1"
        if not self.project_frames:
            self.salt += b".lex"
        self.projections: Projections | None = None

    def _parse(self, path: Path, raw: bytes) -> tuple[list[Event], list[str]]:
        # Stage all callbacks. On a speculative EOF nothing has been published.
        events: list[Event] = []
        reads: set[str] = set()
        note: Note = (0, "")

        def description(
            p: Path, line: int, label: str, op: str, words: Comment
        ) -> None:
            nonlocal note
            note = compact_note(words)

        def marker(words: Comment) -> None:
            if self.directives and words and words[0][1] == "$j":
                line, text = compact_note(words)
                events.append((line, "", "$(", text, 0, ""))
            elif self.owners and self.source.boxes.is_marker(words):
                events.append((0, "", "$(", " ".join(w for _, w in words), 0, ""))

        with io.StringIO(raw.decode("utf-8"), newline=None) as stream:
            for _, line, label, op, body in stream_statements(
                path,
                stream,
                describe=description if self.describe else None,
                on_comment=marker if self.owners or self.directives else None,
            ):
                # Keep negative lookups too. A currently unbound symbol
                # might acquire a floating hypothesis on a later run.
                if self.project_frames and op in ("$a", "$p"):
                    reads.update(body[: body.index("$=")] if "$=" in body else body)
                elif self.project_frames and op == "$e":
                    reads.update(body)
                events.append((line, label, op, " ".join(body), *note))
                note = (0, "")
        return events, sorted(reads)

    def _block(self, path: Path, raw: bytes, offset: int) -> Iterator[Statement]:
        key = sha256(self.salt + raw).digest()
        self.revision.update(key)
        stats = self.session.stats
        packed = self.session.read_block(key)
        events: list[Event]
        scope: str | None = None
        saved: list[Projection] | None = None
        if packed is None:
            stats.block_misses += 1
            try:
                events, reads = self._parse(path, raw)
            except (MMError, ValueError) as exc:
                raise _Retry from exc
        else:
            stats.block_hits += 1
            events, reads, scope, saved = json.loads(packed)

        # An include can change the environment in the middle of a block.
        # Expand it live and resume projection reuse at the next boundary.
        observer = self.source.block_observer
        has_include = any(e[2] == "$[" for e in events)
        current = None
        projections = None
        if (
            self.project_frames
            and any(e[2] in ("$a", "$p") for e in events)
            and not has_include
        ):
            current, incoming = self.source.frames.entry(reads)
            if packed is not None and current != scope:
                stats.scope_misses += 1
            projections = Projections(incoming, saved if current == scope else None)
        self.projections = projections
        try:
            with observer.observe(
                self.session, events
            ) if observer and not has_include else nullcontext():
                for line, label, op, text, start, note in events:
                    if op == "$(":
                        if line:  # A $j directive carries its relative start line.
                            self.source._directive(path, line + offset, text)
                        else:
                            self.source.boxes.comment(
                                [(0, word) for word in text.split()]
                            )
                        continue
                    if self.describe and op in ("$a", "$p"):
                        self.source.notes[label] = (
                            start + offset if start else 0,
                            note,
                        )
                    yield path, line + offset, label, op, text.split()
        finally:
            self.projections = None
        if packed is None or current != scope:
            self.session.write_block(
                key,
                json.dumps(
                    [events, reads, current, projections.rows if projections else None],
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode(),
            )

    def __call__(self, path: Path) -> Iterator[Statement]:
        describe = self.source._note if self.describe else None
        comment = self.source._comment_handler(path)
        actual = self.source.overlay.get(path, path)
        if actual.stat().st_size < _MIN or self.session.db is None:
            self.complete = False
            yield from read_statements(
                path, physical=actual, describe=describe, on_comment=comment
            )
            return
        with actual.open("rb") as stream:
            position = offset = 0
            for raw in _pieces(stream):
                if raw:
                    try:
                        yield from self._block(path, raw, offset)
                    except _Retry:
                        pass
                    else:
                        position += len(raw)
                        offset += (
                            raw.count(b"\n") + raw.count(b"\r") - raw.count(b"\r\n")
                        )
                        continue
                self.complete = False
                self.session.stats.block_fallbacks += 1
                stream.seek(position)
                with io.TextIOWrapper(stream, encoding="utf-8") as rest:
                    yield from stream_statements(
                        path,
                        rest,
                        describe=describe,
                        on_comment=comment,
                        line_offset=offset,
                    )
                return


class _Retry(Exception):
    """The tentative cut could not be certified by the original reader."""
