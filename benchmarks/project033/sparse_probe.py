"""Check every rare written label under intact and exhausted pack budgets."""

from __future__ import annotations

import argparse
import io
import json
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from static_probe import _BASE

from skfd.analysis import AnalysisCache, cache
from skfd.analysis.blocks import _pieces
from skfd.interop.mm import stream_statements
from skfd.interop.static_blocks import _select, _reader_key
from skfd.interop.static_index import ReaderIndex, View


@dataclass
class Block:
    view: View
    key: bytes
    proofs: list[tuple[str, str]]


Locations = dict[int, list[int]]


def load(entry: Path, db: cache._Session) -> tuple[list[Block], dict[str, Locations]]:
    assert sha256(entry.read_bytes()).hexdigest() == _BASE
    blocks: list[Block] = []
    posts: dict[str, Locations] = defaultdict(dict)
    counts: Counter[str] = Counter()
    with entry.open("rb") as stream:
        for raw in _pieces(stream):
            proofs: list[tuple[str, str]] = []
            with io.StringIO(raw.decode(), newline=None) as source:
                for _, _, label, op, body in stream_statements(entry, source):
                    if op != "$p":
                        continue
                    start = body.index("$=") + 1
                    assert body[start] == "("
                    header = body[start + 1 : body.index(")", start + 1)]
                    for name in dict.fromkeys(header):
                        counts[name] += 1
                        if counts[name] <= 16:
                            posts[name].setdefault(len(blocks), []).append(len(proofs))
                        elif counts[name] == 17:
                            del posts[name]
                    proofs.append((label, " ".join(body)))
            key = _reader_key(proofs)
            data = db.read_block(key, table="static_v1")
            assert data is not None
            blocks.append(Block(View.load(data), key, proofs))
    assert (
        len(blocks) == 943 and len(counts) == 43594 and sum(counts.values()) == 1577272
    )
    return blocks, posts


def trial(
    conn: sqlite3.Connection,
    blocks: list[Block],
    name: str,
    locations: Locations,
    method: str,
    totals: Counter[str],
) -> None:
    stats = cache.CacheStats()
    index = ReaderIndex(cache._Session(conn, stats))
    for i, expected in locations.items():
        block = blocks[i]
        if method == "columns":
            positions = index.select(block.view, {name})
            if positions is None:
                # Count the full R13 replay demand independently of the
                # recorded reader positions. This probe does not time replay.
                totals["replayed"] += len(block.proofs)
                continue
        else:
            positions = _select(index, block.view, block.key, block.proofs, {name})
        assert positions == {name: expected}
    assert not stats.errors
    totals.update(
        read=stats.static_read_bytes,
        written=stats.static_write_bytes,
        packs=stats.static_pack_reads,
        screened=stats.static_projection_rows,
        candidates=stats.static_projection_candidates,
        hits=stats.static_projection_hits,
        positions=stats.static_projection_pairs,
    )


def run(entry: Path, directory: Path) -> None:
    with AnalysisCache(directory).session() as db:
        conn = db.db
        assert conn is not None
        blocks, posts = load(entry, db)
        groups: dict[str, list[str]] = defaultdict(list)
        for name, locations in posts.items():
            count = sum(len(v) for v in locations.values())
            band = "1" if count == 1 else "2-4" if count <= 4 else "5-16"
            groups[band + ("-local" if len(locations) == 1 else "-cross")].append(name)
        for state in ("intact", "absent"):
            if state == "absent":
                prefix = cache._PACK_PREFIX
                result = conn.execute(
                    "DELETE FROM static_v1 WHERE key>=? AND key<?",
                    (prefix, prefix[:-1] + b"\1"),
                )
                assert result.rowcount == 512
            for band, names in sorted(groups.items()):
                totals: dict[str, Counter[str]] = defaultdict(Counter)
                for name in names:
                    locations = posts[name]
                    conn.execute("SAVEPOINT one_label")
                    for method in ("columns", "first", "repeat"):
                        trial(conn, blocks, name, locations, method, totals[method])
                    conn.execute("ROLLBACK TO one_label")
                    conn.execute("RELEASE one_label")
                print(
                    json.dumps(
                        dict(
                            state=state,
                            band=band,
                            names=len(names),
                            views=sum(len(posts[n]) for n in names),
                            pairs=sum(len(v) for n in names for v in posts[n].values()),
                            counts=totals,
                        )
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entry", type=Path)
    parser.add_argument("seed", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        run(args.entry, copytree(args.seed, Path(tmp) / "trial"))
