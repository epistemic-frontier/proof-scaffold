"""Entry conditions for reusing clean static body checks in native lint."""

from __future__ import annotations

import json
from bisect import bisect_left, bisect_right
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

from skfd.analysis.blocks import Event
from skfd.analysis.cache import _Session

Scope = tuple[Path, int, set[str]]


def _key(events: Sequence[Event]) -> bytes:
    # The reader already validated boundaries. Tokens contain no whitespace.
    # Preserve empty fields, scope instructions and all proof text. Bump the
    # namespace when any reusable body predicate or its inputs change.
    text = "\n".join(
        field
        for _, label, op, body, _, _ in events
        if op != "$("
        for field in (label, op, body)
    )
    return sha256(b"skfd.static.body.1\0" + text.encode()).digest()


def _bucket_key(prefix: int) -> bytes:
    return sha256(b"skfd.static.syntax.1\0" + bytes([prefix])).digest()


def _reader_key(proofs: list[tuple[str, str]]) -> bytes:
    # A clean proof sequence certifies syntax and written names only.
    # Declaration order, scope, path and imports are deliberately absent.
    text = "\n".join(field for proof in proofs for field in proof)
    return sha256(b"skfd.static.readers.2\0" + text.encode()).digest()


def _layout(events: Sequence[Event], positions: dict[str, list[int]]) -> bytes:
    """Project the statement order onto changes visible to this proof sequence."""
    # Preserve every proof site, including proofs whose labels are never read.
    # The reader key already covers their complete syntax. An unreferenced
    # declaration cannot affect visibility, but still undergoes ordinary lint.
    text = "\n".join(
        op + label
        for _, label, op, _, _, _ in events
        if op in ("${", "$}", "$p") or label in positions
    )
    return sha256(text.encode()).digest()


def _names(text: str) -> list[str]:
    """Only called for previously checked syntax when rebuilding a transpose."""
    parts = text.split()
    start = parts.index("$=") + 1
    if parts[start] == "(":
        return parts[start + 1 : parts.index(")", start + 1)]
    return parts[start:]


class _Readers:
    """Schedule the first use of each name after entry or loss of visibility."""

    def __init__(
        self,
        db: _Session,
        proofs: list[tuple[str, str]],
        fresh: dict[int, bytes],
        key: bytes | None,
        positions: dict[str, list[int]] | None,
        suspect: set[str] | None,
    ) -> None:
        self.db = db
        self.next = 0
        self.key = key
        self.suspect = suspect
        self.fresh = fresh
        self.cuts: list[int] = []
        self.new_rows: dict[int, list[str]] = {}
        self.positions: dict[str, list[int]] = {}
        if positions is not None:
            self.positions = positions
            db.stats.static_reader_hits += 1
        else:
            for i, (_, body) in enumerate(proofs):
                if i not in fresh:
                    self._add(i, _names(body))
        self.due: dict[int, set[str]] = {}
        # An identical, previously clean body has already certified every
        # other name. A structural change requires the full set instead.
        for name in self.positions if suspect is None else suspect:
            readers = self.positions[name]
            self.due.setdefault(readers[0], set()).add(name)

    def _add(self, i: int, names: list[str]) -> None:
        self.db.stats.static_proofs_indexed += 1
        for name in dict.fromkeys(names):
            self.positions.setdefault(name, []).append(i)

    def schedule(self, names: set[str]) -> None:
        for name in names:
            if self.suspect is not None and name not in self.suspect:
                continue
            positions = self.positions.get(name)
            if positions:
                j = bisect_left(positions, self.next)
                if j < len(positions):
                    self.due.setdefault(positions[j], set()).add(name)

    def advance(self, active: set[str], known: set[str]) -> tuple[bool, bool]:
        """Return (syntax reusable, run the ordered reference loop)."""
        i = self.next
        self.next += 1
        if i in self.fresh:
            return False, True
        due = self.due.pop(i, None)
        if not due:
            return True, False
        self.db.stats.static_name_checks += len(due)
        missing = due.difference(active, known)
        if missing:
            # A later declaration can repair a failed read. Never remember
            # failure as a verdict. The original loop reports the first issue.
            self.schedule(missing)
        return True, bool(missing)

    def publish(self, events: Sequence[Event], body_key: bytes) -> None:
        if self.key is None:
            return
        # Keep fresh rows out of the sorted lists until the walk succeeds.
        mixed = bool(self.positions and self.new_rows)
        for i, names in self.new_rows.items():
            self._add(i, names)
        if mixed:
            for positions in self.positions.values():
                positions.sort()
        # Two fixed-size digests followed by the transpose. The body key is
        # only a locator. Its guard must pass in the current environment.
        self.db.write_block(
            self.key,
            _layout(events, self.positions)
            + body_key
            + json.dumps(self.positions, separators=(",", ":")).encode(),
            table="static_v1",
        )

    def groups(self, local: set[str]) -> list[list[str]]:
        # The fast guard needs every stage, including later successful uses
        # that didn't require a new lookup in this run.
        if not self.cuts:
            return [sorted(self.positions.keys() - local)]
        groups: list[set[str]] = [set() for _ in range(len(self.cuts) + 1)]
        for name, positions in self.positions.items():
            if name not in local:
                for i in positions:
                    groups[bisect_right(self.cuts, i)].add(name)
        return [sorted(group) for group in groups]


class StaticBlocks:
    """Only for closed native imports. Live scope operations remain in style."""

    def __init__(
        self,
        issues: Sequence[object],
        scopes: list[Scope],
        known: set[str],
        declared: set[str],
        active: set[str],
    ) -> None:
        self.issues = issues
        self.scopes = scopes
        self.known = known
        self.declared = declared
        self.active = active
        self.reuse = False
        self._depth = 0
        self._readers: _Readers | None = None
        self._proofs: dict[int, set[bytes]] = {}
        self._added: dict[int, set[bytes]] = {}

    def _prepare(
        self,
        db: _Session,
        events: Sequence[Event],
        local: set[str],
        clean: bool,
        suspect: set[str] | None,
    ) -> _Readers:
        proofs = [(e[1], e[3]) for e in events if e[2] == "$p"]
        key = _reader_key(proofs) if proofs else None
        raw = db.read_block(key, table="static_v1") if key else None
        fresh: dict[int, bytes] = {}
        positions: dict[str, list[int]] | None = None
        if raw is not None:
            positions = json.loads(raw[64:])
            if not clean and _layout(events, positions) == raw[:32]:
                prior = db.read_block(raw[32:64], table="static_v1")
                if prior is not None:
                    suspect = self._missing(local, json.loads(prior))
                    if suspect is not None:
                        db.stats.static_layout_hits += 1
        elif not clean:
            for i, (label, body) in enumerate(proofs):
                digest = sha256((label + "\n" + body).encode()).digest()
                prefix = digest[0]
                if prefix not in self._proofs:
                    bucket = (
                        db.read_block(_bucket_key(prefix), table="static_v1") or b""
                    )
                    self._proofs[prefix] = {
                        bucket[j : j + 32] for j in range(0, len(bucket), 32)
                    }
                if digest not in self._proofs[prefix]:
                    fresh[i] = digest
        return _Readers(
            db, proofs, fresh, key if raw is None else None, positions, suspect
        )

    def proof(self) -> tuple[bool, bool]:
        if self._readers is None:
            return False, True
        return self._readers.advance(self.active, self.known)

    def finish(self, db: _Session) -> None:
        # Batch the fixed-size digests. Discard old entries from a full
        # bucket rather than evicting all block records for a long edit history.
        for prefix, added in self._added.items():
            rows = self._proofs[prefix] | added
            if len(rows) > 1024:
                rows = added
            db.write_block(
                _bucket_key(prefix), b"".join(sorted(rows)), table="static_v1"
            )
        self._proofs.clear()
        self._added.clear()

    def references(self, names: list[str]) -> None:
        readers = self._readers
        if readers and readers.next - 1 in readers.fresh:
            readers.new_rows[readers.next - 1] = names

    def popped(self, expired: set[str]) -> None:
        if self._readers:
            self._readers.schedule(expired)
            if len(self.scopes) < self._depth:
                self._depth -= 1
                self._readers.cuts.append(self._readers.next)

    def _missing(self, local: set[str], groups: list[list[str]]) -> set[str] | None:
        """Return failing external names, or None if local visibility can differ."""
        if not self.declared.isdisjoint(local) or not self.known.isdisjoint(local):
            return None
        if len(groups) > len(self.scopes):
            return None
        missing: set[str] = set()
        expired: set[str] = set()
        for i, names in enumerate(groups):
            if i:
                expired.update(self.scopes[-i][2])
            if self.active.issuperset(names) and expired.isdisjoint(names):
                continue
            missing.update(
                n
                for n in names
                if n not in self.known and (n not in self.active or n in expired)
            )
        return missing

    @contextmanager
    def observe(self, db: _Session, events: Sequence[Event]) -> Iterator[None]:
        key = _key(events)
        local = {row[1] for row in events if row[1]}
        raw = db.read_block(key, table="static_v1")
        before = len(self.issues)
        suspect = None
        if raw is not None:
            suspect = self._missing(local, json.loads(raw))
            self.reuse = suspect is not None and not suspect
            if self.reuse:
                db.stats.static_blocks_reused += 1
            else:
                db.stats.static_guard_misses += 1
        if not self.reuse:
            self._depth = len(self.scopes)
            self._readers = self._prepare(db, events, local, raw is not None, suspect)
        try:
            yield
            if self._readers and len(self.issues) == before:
                self._readers.publish(events, key)
                for digest in self._readers.fresh.values():
                    self._added.setdefault(digest[0], set()).add(digest)
                if raw is None:
                    db.write_block(
                        key,
                        json.dumps(
                            self._readers.groups(local), separators=(",", ":")
                        ).encode(),
                        table="static_v1",
                    )
        finally:
            self.reuse = False
            self._readers = None
