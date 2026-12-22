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

from .static_index import ReaderIndex, Ref, View

Scope = tuple[Path, int, set[str]]

# Limit one joint lookup to half the 16-write allowance for the walk.
_LOCAL_LIMIT = 8
# Keep short sequences out of the persistent projection budget.
_MIN_PROJECTION = 32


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


def _reader_key(proofs: list[tuple[str, str]]) -> bytes:
    # A clean proof sequence certifies syntax and written names only.
    # Declaration order, scope, path and imports are deliberately absent.
    text = "\n".join(field for proof in proofs for field in proof)
    return sha256(b"skfd.static.readers.3\0" + text.encode()).digest()


def _layout(events: Sequence[Event]) -> tuple[str, dict[str, str]]:
    """Count only proof sites and scope instructions when placing declarations."""
    order: list[str] = []
    sites: dict[str, str] = {}
    for _, label, op, _, _, _ in events:
        if op in ("${", "$}", "$p"):
            order.append(op[1])
        elif label:
            sites[label] = f"{len(order)}{op}"
    return "".join(order), sites


def _names(parts: list[str]) -> list[str]:
    """Read written names from a proof with previously checked syntax."""
    start = parts.index("$=") + 1
    if parts[start] == "(":
        return parts[start + 1 : parts.index(")", start + 1)]
    return parts[start:]


def _lookup(
    index: ReaderIndex, view: View, key: bytes, size: int, name: str
) -> list[int] | None:
    """Prefer a resident or direct column, then an exact fragment, then a pack."""
    positions = index.select(view, {name}, packed=False)
    if positions is not None:
        return positions[name]
    if size >= _MIN_PROJECTION:
        saved = index.projection(key, name, size)
        if saved is not None:
            return saved
    shared = index.shared(view, name, size)
    return shared[name] if shared is not None else None


def _select(
    index: ReaderIndex,
    view: View,
    key: bytes,
    proofs: list[tuple[str, str]],
    suspect: set[str],
) -> dict[str, list[int]] | None:
    """Resolve each suspect for this exact, previously clean proof sequence."""
    result: dict[str, list[int]] = {}
    for name in sorted(suspect):
        positions = _lookup(index, view, key, len(proofs), name)
        if positions is not None:
            result[name] = positions
            continue
        # A partial answer from any old segment has been discarded.
        # Every reference follows a space in the canonical statement.
        # Only the exact proof tokens can establish a positive match.
        stats = index.db.stats
        stats.static_projection_rows += len(proofs)
        prefix = " " + name
        found = []
        for i, (_, body) in enumerate(proofs):
            if prefix in body:
                stats.static_projection_candidates += 1
                if name in _names(body.split()):
                    found.append(i)
        if not found:
            # A suspect should be present. Inconsistent evidence is a miss.
            return None
        stats.static_projection_pairs += len(found)
        result[name] = found
        if len(proofs) >= _MIN_PROJECTION:
            index.remember(key, name, found)
    return result


class _Readers:
    """Use selected columns or replay written names from the live token stream."""

    def __init__(
        self,
        index: ReaderIndex,
        key: bytes | None,
        positions: dict[str, list[int]] | None,
        prior: list[list[str]] | None,
    ) -> None:
        self.index = index
        self.db = index.db
        self.key = key
        self.next = 0
        self.candidates: set[str] | None = None
        self.visible: set[str] = set()
        self.prior = prior
        self.positions = positions
        self.digests: list[bytes] = []
        self.refs: dict[int, Ref] = {}
        self.syntax: set[int] = set()
        self.rows: dict[int, list[str]] = {}
        self.cuts: list[int] = []
        self.due: dict[int, set[str]] = {}
        if positions is not None:
            for name, readers in positions.items():
                self.due.setdefault(readers[0], set()).add(name)

    def restore(
        self, proofs: list[tuple[str, str]], clean: bool, view: View | None
    ) -> None:
        # A view already certifies every proof, including its syntax. Only
        # compute individual digests when publishing a new proof sequence.
        if view is not None:
            self.refs = dict(enumerate(view.rows()))
            return
        self.digests = [
            sha256((label + "\n" + body).encode()).digest() for label, body in proofs
        ]
        for i, ref in enumerate(self.index.locations(self.digests)):
            if ref is not None:
                self.refs[i] = ref
            elif clean or self.index.legacy(self.digests[i]):
                self.syntax.add(i)

    def schedule(self, names: set[str]) -> None:
        if self.positions is None:
            self.visible.difference_update(names)
            return
        for name in names:
            positions = self.positions.get(name)
            if positions:
                j = bisect_left(positions, self.next)
                if j < len(positions):
                    self.due.setdefault(positions[j], set()).add(name)

    def advance(
        self, active: set[str], known: set[str], body: list[str]
    ) -> tuple[bool, bool]:
        """Return (syntax reusable, run the ordered reference loop)."""
        i = self.next
        self.next += 1
        if self.positions is None:
            if i not in self.refs and i not in self.syntax:
                return False, True
            # BlockReader has already split this exact proof. Reuse those
            # tokens instead of decoding names from a second copy on disk.
            row = self.rows[i] = list(dict.fromkeys(_names(body)))
            stats = self.db.stats
            stats.static_replayed_rows += 1
            if i in self.refs:
                stats.static_rows_reused += 1
                stats.static_row_pairs += len(row)
            # Share a successful check until a live pop removes the name.
            # A failure must be checked again after a possible declaration.
            required = (
                set(row)
                if self.candidates is None
                else self.candidates.intersection(row)
            )
            required.difference_update(self.visible)
            self.db.stats.static_name_checks += len(required)
            missing = required.difference(active, known)
            self.visible.update(required - missing)
            return True, bool(missing)
        return True, bool(self.due) and self._scheduled(i, active, known)

    def _scheduled(self, i: int, active: set[str], known: set[str]) -> bool:
        due = self.due.pop(i, None)
        if not due:
            return False
        self.db.stats.static_name_checks += len(due)
        missing = due.difference(active, known)
        if missing:
            # A later declaration can repair a failed read. Never remember
            # failure as a verdict. The original loop reports the first issue.
            self.schedule(missing)
        return bool(missing)

    def publish(self, events: Sequence[Event], body_key: bytes) -> None:
        if self.key is None:
            return
        shape, sites = _layout(events)
        names: set[str] = set().union(*self.rows.values())
        local = {n: site for n, site in sites.items() if n in names}
        self.index.record(
            self.key, body_key, shape, local, self.digests, self.refs, self.rows
        )

    def groups(self, local: set[str]) -> list[list[str]]:
        if self.prior is not None:
            # Matching scope/proof order preserves all previous external
            # stages. Remove names that became local and add former locals
            # from the selected columns at their exact proof positions.
            assert self.positions is not None
            groups = [set(group) for group in self.prior]
            for name, positions in self.positions.items():
                if name not in local:
                    for i in positions:
                        groups[bisect_right(self.cuts, i)].add(name)
        else:
            groups = [set() for _ in range(len(self.cuts) + 1)]
            for i, names in self.rows.items():
                groups[bisect_right(self.cuts, i)].update(names)
        return [sorted(group - local) for group in groups]


class _JointReaders(_Readers):
    """Combine scheduled hits with one pass over the unresolved names."""

    def __init__(
        self,
        index: ReaderIndex,
        names: set[str],
        saved: dict[str, list[int]],
        prior: list[list[str]] | None,
        key: bytes | None,
        size: int,
    ) -> None:
        # Schedule completed columns before adding the empty fragments.
        # The latter stay strictly behind self.next during the walk.
        super().__init__(index, None, saved, prior)
        self.unresolved = names.difference(saved)
        self.targets: dict[str, list[int]] = {name: [] for name in self.unresolved}
        self.fragment = key
        self.size = size
        self.pair = len(names) == 2
        stats = self.db.stats
        stats.static_joint_streams += 1
        stats.static_joint_names += len(self.targets)
        stats.static_joint_mixed += bool(saved)
        stats.static_pair_streams += self.pair
        stats.static_dense_scans += not self.pair
        saved.update(self.targets)

    def schedule(self, names: set[str]) -> None:
        self.visible.difference_update(names)
        super().schedule(names)

    def advance(
        self, active: set[str], known: set[str], body: list[str]
    ) -> tuple[bool, bool]:
        i = self.next
        self.next += 1
        # Even a failed scheduled check must not hide a contribution to
        # another column. The caller still diagnoses in original token order.
        missing = bool(self.due) and self._scheduled(i, active, known)
        stats = self.db.stats
        stats.static_joint_rows += 1
        stats.static_pair_rows += self.pair
        hits = self.unresolved.intersection(_names(body))
        stats.static_joint_pairs += len(hits)
        for name in hits:
            self.targets[name].append(i)
            if name not in self.visible:
                stats.static_name_checks += 1
                if name in active or name in known:
                    self.visible.add(name)
                else:
                    missing = True
        if self.fragment is not None and self.next == self.size:
            # Only the exact, fully consumed view certifies these positions.
            # A binding failure does not change written names.
            for name in sorted(self.targets):
                self.index.remember(self.fragment, name, self.targets[name])
        return True, missing


def _keep_joint(size: int, width: int) -> bool:
    """Amortize each local lookup over at least half the pair threshold."""
    return width <= _LOCAL_LIMIT and 2 * size >= _MIN_PROJECTION * width


def _joint(
    index: ReaderIndex,
    view: View,
    key: bytes,
    size: int,
    names: set[str],
    prior: list[list[str]] | None,
) -> _Readers:
    saved: dict[str, list[int]] = {}
    persist = _keep_joint(size, len(names))
    # First pairs need no shared lookup. Remember both lengths so a later
    # request in the walk can still promote a hot column.
    if len(names) == 2 and not index.first_pair(names, size):
        for name in sorted(names):
            values = _lookup(index, view, key, size, name)
            if values is not None:
                saved[name] = values
    elif persist:
        for name in sorted(names):
            values = index.projection(key, name, size)
            if values is not None:
                saved[name] = values
    if len(saved) == len(names):
        return _Readers(index, None, saved, prior)
    return _JointReaders(index, names, saved, prior, key if persist else None, size)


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
        self._index: ReaderIndex | None = None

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
        if self._index is None:
            self._index = ReaderIndex(db)
        raw = db.read_block(key, table="static_v1") if key else None
        view = View.load(raw) if raw is not None else None
        if view is not None:
            db.stats.static_reader_hits += 1
            groups = None
            if not clean:
                shape, sites = _layout(events)
                if shape == view.layout and len(local) == sum(
                    bool(e[1]) for e in events
                ):
                    prior = db.read_block(bytes.fromhex(view.body), table="static_v1")
                    if prior is not None:
                        groups = json.loads(prior)
                        suspect = self._missing(local, groups)
                        if suspect is not None:
                            db.stats.static_layout_hits += 1
                            suspect.update(
                                n
                                for n, place in view.declarations.items()
                                if sites.get(n) != place
                            )
            if suspect is not None:
                assert key is not None
                if len(suspect) >= 2:
                    return _joint(self._index, view, key, len(proofs), suspect, groups)
                positions = _select(self._index, view, key, proofs, suspect)
                if positions is not None:
                    return _Readers(self._index, None, positions, groups)
        readers = _Readers(self._index, None if view is not None else key, None, None)
        readers.candidates = suspect
        readers.restore(proofs, clean, view)
        return readers

    def proof(self, body: list[str]) -> tuple[bool, bool]:
        if self._readers is None:
            return False, True
        return self._readers.advance(self.active, self.known, body)

    def finish(self, db: _Session) -> None:
        if self._index is not None:
            self._index.finish()
            self._index = None

    def references(self, names: list[str]) -> None:
        readers = self._readers
        if readers and readers.positions is None:
            i = readers.next - 1
            if i not in readers.rows:
                readers.rows[i] = list(dict.fromkeys(names))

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
            if isinstance(self._readers, _JointReaders) and (
                self._readers.next != self._readers.size
            ):
                # A prefix cannot replace a guard for the complete block.
                return
            if self._readers and len(self.issues) == before:
                self._readers.publish(events, key)
                if raw is None:
                    self._readers.index.guard(
                        key,
                        json.dumps(
                            self._readers.groups(local), separators=(",", ":")
                        ).encode(),
                    )
        finally:
            self.reuse = False
            self._readers = None
