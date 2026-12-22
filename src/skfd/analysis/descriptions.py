"""Shared description syntax and entry-local assertion membership reads."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping
from hashlib import sha256
from types import MappingProxyType
from typing import NamedTuple, Protocol, runtime_checkable

from .cache import AnalysisCache, _Session
from .facts import Queries, Words as Words

Note = tuple[int, str]


class Markup(NamedTuple):
    """First word, unmatched opening and raw tilde occurrences, relative to start."""

    first: str
    opening: int | None
    links: tuple[tuple[int, str], ...]


MarkupIndex = Mapping[str, tuple[int, Markup]]


@runtime_checkable
class _MarkupSource(Protocol):
    def description_markup(self) -> MarkupIndex: ...


@runtime_checkable
class _NameSource(Protocol):
    def absent_names(self, targets: frozenset[str]) -> frozenset[str]: ...


def markup(q: Queries) -> MarkupIndex:
    """Preserve R3 backends whose description lines are already absolute."""
    if isinstance(q, _MarkupSource):
        return q.description_markup()
    return MappingProxyType(
        {
            name: (0, scan(q.description(name)))
            for name, d in q.declarations.items()
            if d.kind in ("$a", "$p")
        }
    )


def absent_names(q: Queries, targets: frozenset[str]) -> frozenset[str]:
    if isinstance(q, _NameSource):
        return q.absent_names(targets)
    return frozenset(t for t in targets if not q.has_assertion(t))


def words(text: str, start: int = 0) -> Words:
    return tuple(
        (number, word)
        for number, line in enumerate(text.split("\n"), start)
        if line
        for word in line.split(" ")
    )


def scan(tokens: Words) -> Markup:
    opening = None
    links: list[tuple[int, str]] = []
    for i, (line, word) in enumerate(tokens):
        if word.count("`") % 2:
            opening = line if opening is None else None
        if opening is not None or not word.startswith("~") or word.startswith("~~"):
            continue
        target = word[1:]
        if not target and i + 1 < len(tokens):
            target = tokens[i + 1][1]
        links.append((line, target))
    return Markup(tokens[0][1] if tokens else "", opening, tuple(links))


def _bucket(
    db: _Session, prefix: str, texts: dict[str, str], result: dict[str, Markup]
) -> None:
    # Batch short values by digest prefix to avoid one database seek per text.
    key = sha256(b"skfd.markup.1\0" + prefix.encode()).digest()
    raw = db.read_block(key, table="docs_v1")
    saved = json.loads(raw) if raw else {}
    dirty = False
    for digest, text in texts.items():
        if digest in saved:
            first, opening, links = saved[digest]
            row = Markup(first, opening, tuple((i, t) for i, t in links))
            db.stats.texts_reused += 1
        else:
            row = scan(words(text))
            db.stats.texts_scanned += 1
            saved[digest] = row
            dirty = True
        result[text] = row
    if dirty:
        if len(saved) > 512:
            saved = {digest: saved[digest] for digest in texts}
        db.write_block(
            key, json.dumps(saved, separators=(",", ":")).encode(), table="docs_v1"
        )


def project(notes: Mapping[str, Note], cache: AnalysisCache | None) -> MarkupIndex:
    distinct = dict.fromkeys(text for _, text in notes.values())
    parsed: dict[str, Markup] = {}
    if cache is None:
        parsed = {text: scan(words(text)) for text in distinct}
    else:
        cache.stats.descriptions_shared += len(notes) - len(distinct)
        groups: dict[str, dict[str, str]] = {}
        for text in distinct:
            digest = sha256(text.encode()).hexdigest()
            groups.setdefault(digest[:2], {})[digest] = text
        with cache.session() as db:
            for prefix, group in groups.items():
                _bucket(db, prefix, group, parsed)
    return MappingProxyType(
        {label: (start, parsed[text]) for label, (start, text) in notes.items()}
    )


def resolve(
    q: Queries,
    revision: str | None,
    labels: Iterable[str],
    exports: Mapping[str, str | None],
    targets: frozenset[str],
    cache: AnalysisCache,
) -> frozenset[str]:
    """Compare complete assertion domains, including unresolved reads.

    Only membership matters here. A change of owner or of proof order
    cannot invalidate a spelling still visible in the final domain.
    """
    # MM labels are individual tokens. Keep local labels in one string
    # until a domain actually changes. Export keys need not be in file order.
    key = sha256(b"skfd.note-names.3\0" + os.fsencode(q.entry)).digest()
    with cache.session() as db:
        raw = db.read_block(key, table="docs_v1")
        stamp, previous, imported, positive, negative = (
            json.loads(raw) if raw else (None, "", [], [], [])
        )
        # Matching block sequences certify only the local component.
        # Imports can change independently even on a complete local hit.
        local = (
            previous if revision is not None and stamp == revision else " ".join(labels)
        )
        prior = frozenset(negative)
        known = prior.union(positive)
        providers = list(exports)
        changed: set[str] = set()
        if raw and (previous != local or imported != providers):
            old = set(previous.split()).union(imported)
            changed = old.symmetric_difference(set(local.split()).union(providers))
        check = (targets - known) | (targets & changed)
        db.stats.targets_checked += len(check)
        db.stats.targets_reused += len(targets) - len(check)
        missing = ((prior & targets) - check).union(
            t for t in check if not q.has_assertion(t)
        )
        if changed or targets != known or stamp != revision:
            state = [
                revision,
                local,
                providers,
                sorted(targets - missing),
                sorted(missing),
            ]
            db.write_block(
                key, json.dumps(state, separators=(",", ":")).encode(), table="docs_v1"
            )
        return missing
