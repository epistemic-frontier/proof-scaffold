"""Pinned source truth and old segment work for R15 selection experiments."""

from __future__ import annotations

import io
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from random import Random

from static_probe import _BASE, _BEFORE

from skfd.analysis import cache
from skfd.analysis.blocks import _pieces
from skfd.interop.mm import stream_statements
from skfd.interop.static_blocks import _reader_key
from skfd.interop.static_index import View


@dataclass
class Input:
    view: View
    key: bytes
    proofs: list[tuple[str, str]]
    tokens: list[list[str]]


@dataclass
class Query:
    name: str
    blocks: list[Input]
    expected: list[list[int]]


@dataclass
class Corpus:
    segment: bytes
    work: dict[str, int]
    groups: dict[str, list[Query]]


def read(entry: Path, db: cache._Session, limit: int) -> Corpus:
    """Each pinned cold build forms one segment. Use source tokens for truth."""
    digest = sha256(entry.read_bytes()).hexdigest()
    assert digest in (_BASE, _BEFORE)
    rows: list[Input] = []
    counts: Counter[str] = Counter()
    work: dict[str, int] = {}
    posts: dict[str, dict[int, list[int]]] = defaultdict(dict)
    with entry.open("rb") as stream:
        for raw in _pieces(stream):
            proofs: list[tuple[str, str]] = []
            seen: set[str] = set()
            with io.StringIO(raw.decode(), newline=None) as source:
                for _, _, label, op, body in stream_statements(entry, source):
                    if op != "$p":
                        continue
                    start = body.index("$=") + 1
                    assert body[start] == "("
                    for n in dict.fromkeys(
                        body[start + 1 : body.index(")", start + 1)]
                    ):
                        seen.add(n)
                        counts[n] += 1
                        if counts[n] <= 16 or n in ("ax-1", "wcel", "wi"):
                            posts[n].setdefault(len(rows), []).append(len(proofs))
                        elif counts[n] == 17:
                            del posts[n]
                    proofs.append((label, " ".join(body)))
            for name in seen:
                work[name] = work.get(name, 0) + len(proofs)
            key = _reader_key(proofs)
            data = db.read_block(key, table="static_v1")
            assert data is not None
            view = View.load(data)
            rows.append(Input(view, key, proofs, [text.split() for _, text in proofs]))
    segments = {s for row in rows for s, _, _ in row.view.spans}
    assert len(segments) == 1 and len(counts) == (43594 if digest == _BASE else 42786)
    groups: dict[str, list[Query]] = defaultdict(list)
    for name, locations in posts.items():
        size = len(locations)
        group = (
            "hot"
            if counts[name] > 16
            else "one"
            if size == 1
            else "two"
            if size == 2
            else "3-5"
            if size <= 5
            else "6-16"
        )
        groups[group].append(
            Query(name, [rows[i] for i in locations], list(locations.values()))
        )
    rng = Random(3315)
    for band, queries in sorted(groups.items()):
        rng.shuffle(queries)
        if limit and band != "hot":
            del queries[limit:]
    return Corpus(bytes.fromhex(segments.pop()), work, dict(groups))
