"""Check every R13 route and column. Compare packing orders at a fixed byte limit."""

from __future__ import annotations

import argparse
import io
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from static_probe import _BASE, _BEFORE

from skfd.analysis import AnalysisCache, cache
from skfd.analysis.blocks import _pieces
from skfd.interop import static_storage as store
from skfd.interop.mm import stream_statements
from skfd.interop.static_index import ReaderIndex

Postings = dict[str, list[int]]


def source(entry: Path) -> tuple[list[bytes], Postings, Counter[str]]:
    assert sha256(entry.read_bytes()).hexdigest() in (_BEFORE, _BASE)
    digests: list[bytes] = []
    posts: Postings = {}
    work: Counter[str] = Counter()
    with entry.open("rb") as stream:
        for raw in _pieces(stream):
            seen = set()
            start = len(digests)
            with io.StringIO(raw.decode(), newline=None) as text:
                for _, _, label, op, body in stream_statements(entry, text):
                    if op != "$p":
                        continue
                    i = body.index("$=") + 1
                    assert body[i] == "("
                    for name in dict.fromkeys(body[i + 1 : body.index(")", i + 1)]):
                        posts.setdefault(name, []).append(len(digests))
                        seen.add(name)
                    digests.append(
                        sha256((label + "\n" + " ".join(body)).encode()).digest()
                    )
            for name in seen:
                work[name] += len(digests) - start
    return digests, posts, work


def banded(
    s: dict[str, int], posts: Postings, segment: bytes
) -> tuple[dict[bytes, list[str]], dict[bytes, int]]:
    pages: dict[bytes, list[str]] = defaultdict(list)
    for name, values in posts.items():
        band = store._band(len(values), s[name])
        if band is not None:
            key = store._pack_key(store._pack_suffix(segment, name.encode()), band)
            pages[key].append(name)
    with TemporaryDirectory() as folder:
        handle = AnalysisCache(Path(folder))
        with handle.session() as db:
            store.write_columns(db, segment, posts, s)
        assert not handle.stats.errors and not handle.stats.static_evictions
        with closing(sqlite3.connect(handle.directory / cache._DATABASE)) as conn:
            sizes = dict(
                conn.execute("SELECT key,length(value) FROM static_v1 ORDER BY rowid")
            )
        assert sum(map(len, pages.values())) == handle.stats.static_columns_packed
    return pages, sizes


def compare(entry: Path, directory: Path) -> None:
    digests, posts, work = source(entry)
    segment = sha256(b"skfd.static.segment.1\0" + b"".join(digests)).digest()
    handle = AnalysisCache(directory)
    with handle.session() as db:
        idx = ReaderIndex(db)
        # Use point queries for every position, independent of successor prediction.
        for i, digest in enumerate(digests):
            assert idx.locate(digest) == (segment, i)
        for name, expected in posts.items():
            assert idx._column(segment.hex(), name) == tuple(expected)
    stats = handle.stats
    assert not stats.errors and stats.static_route_hits == len(digests)
    assert stats.static_column_reads == len(posts)
    assert stats.static_column_pairs == sum(map(len, posts.values()))
    with closing(sqlite3.connect(directory / cache._DATABASE)) as conn:
        actual = dict(conn.execute("SELECT key,length(value) FROM static_v1"))
    print(
        json.dumps(
            dict(
                entry=entry.name,
                verified_routes=stats.static_route_hits,
                verified_columns=stats.static_column_reads,
                verified_pairs=stats.static_column_pairs,
                pack_hits=stats.static_pack_hits,
                pack_reads=stats.static_pack_reads,
                work=sum(work.values()),
                sample={
                    n: [len(posts[n]), work[n]]
                    for n in ["wcel", "wi", "ax-1", "df-topgen"]
                },
            )
        ),
        flush=True,
    )
    # Keep the same high-cost direct columns. Permute the band assignments
    # only among packed names, preserving all four name counts. Re-encode
    # with the real writer so different compression ratios are charged.
    packed = [n for n, v in posts.items() if store._band(len(v), work[n]) is not None]
    by_reader = sorted(packed, key=lambda n: (len(posts[n]), n))
    shuffled = sorted(packed)
    Random(3313).shuffle(shuffled)
    scores = sorted(work[n] for n in packed)
    limit = 0
    for method, order in (
        ("recovery", None),
        ("readers", by_reader),
        ("shuffle", shuffled),
    ):
        proxy = dict(work)
        if order is not None:
            proxy.update(zip(order, scores, strict=True))
        pages, sizes = banded(proxy, posts, segment)
        offset = len(cache._PACK_PREFIX)
        if order is None:
            assert all(actual.get(key) == size for key, size in sizes.items())
            # Precisely the two higher bands surviving the #5436 matched trial.
            limit = sum(sizes[key] for key in pages if key[offset] >= 2)
        kept = 0
        lost: set[str] = set()
        selected = 0
        for key in sorted(reversed(list(pages)), key=lambda k: -k[offset]):
            if kept + sizes[key] <= limit:
                kept += sizes[key]
                selected += 1
            else:
                lost.update(pages[key])
        assert lost
        print(
            json.dumps(
                dict(
                    entry=entry.name,
                    method=method,
                    limit=limit,
                    packed_bytes_kept=kept,
                    pages_kept=selected,
                    columns_lost=len(lost),
                    missing_headers=sum(work[n] for n in lost),
                    worst=max(work[n] for n in lost),
                    reader_weighted=sum(work[n] * len(posts[n]) for n in lost),
                    missing_pairs=sum(len(posts[n]) for n in lost),
                    bands=[
                        dict(
                            names=sum(
                                len(v) for k, v in pages.items() if k[offset] == i
                            ),
                            value_bytes=sum(sizes[k] for k in pages if k[offset] == i),
                        )
                        for i in range(cache._PACK_BANDS)
                    ],
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entry", type=Path)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    compare(args.entry, args.cache)
