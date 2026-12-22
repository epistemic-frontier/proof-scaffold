"""Entry conditions for reusing clean static body checks in native lint."""

from __future__ import annotations

import json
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
        self._reads: list[set[str]] = []
        self._db: _Session | None = None
        self._proofs: dict[int, set[bytes]] = {}
        self._pending: list[bytes] = []
        self._added: dict[int, set[bytes]] = {}

    def proof(self, label: str, body: list[str]) -> bool:
        """On a block miss reuse syntax only. The entire header is rebound."""
        if self._db is None:
            return False
        digest = sha256((label + "\n" + " ".join(body)).encode()).digest()
        prefix = digest[0]
        if prefix not in self._proofs:
            raw = self._db.read_block(_bucket_key(prefix), table="static_v1") or b""
            self._proofs[prefix] = {raw[i : i + 32] for i in range(0, len(raw), 32)}
        if digest in self._proofs[prefix]:
            return True
        self._pending.append(digest)
        return False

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
        if self._reads:
            # All explicit header names matter, including unused slots.
            self._reads[-1].update(names)

    def popped(self) -> None:
        if self._reads and len(self.scopes) < self._depth:
            self._depth -= 1
            self._reads.append(set())

    def _valid(self, local: set[str], groups: list[list[str]]) -> bool:
        # Replay only if declarations in this block are still fresh.
        if not self.declared.isdisjoint(local) or not self.known.isdisjoint(local):
            return False
        if len(groups) > len(self.scopes):
            return False
        expired: set[str] = set()
        for i, names in enumerate(groups):
            if i:
                expired.update(self.scopes[-i][2])
            if self.active.issuperset(names) and expired.isdisjoint(names):
                continue
            if any(
                n not in self.known and (n not in self.active or n in expired)
                for n in names
            ):
                return False
        return True

    @contextmanager
    def observe(self, db: _Session, events: Sequence[Event]) -> Iterator[None]:
        key = _key(events)
        local = {row[1] for row in events if row[1]}
        raw = db.read_block(key, table="static_v1")
        before = len(self.issues)
        if raw is not None:
            self.reuse = self._valid(local, json.loads(raw))
            if self.reuse:
                db.stats.static_blocks_reused += 1
            else:
                db.stats.static_guard_misses += 1
        if not self.reuse:
            self._db = db
            self._depth = len(self.scopes)
            self._reads = [set()]
        try:
            yield
            if len(self.issues) == before:
                for digest in self._pending:
                    self._added.setdefault(digest[0], set()).add(digest)
            if raw is None and len(self.issues) == before:
                # In a clean block no local name was imported or declared on
                # entry. Its uses after declaration and before expiration are
                # fixed by the text. Group other reads by incoming pops.
                groups = [sorted(names - local) for names in self._reads]
                db.write_block(
                    key,
                    json.dumps(groups, separators=(",", ":")).encode(),
                    table="static_v1",
                )
        finally:
            self._pending.clear()
            self._db = None
            self.reuse = False
            self._reads = []
