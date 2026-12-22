"""Fill the R14 projection allowance with actual readers, then repeat R13 pressure."""

from __future__ import annotations

import argparse
import io
import json
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from priority_probe import _RETAIN, compete, keys, payloads
from static_probe import _BEFORE

from skfd.analysis import AnalysisCache, cache
from skfd.analysis.blocks import _pieces
from skfd.interop.mm import stream_statements
from skfd.interop.static_blocks import _names, _reader_key, _select
from skfd.interop.static_index import ReaderIndex, View


def populate(entry: Path, directory: Path) -> None:
    assert sha256(entry.read_bytes()).hexdigest() == _BEFORE
    with entry.open("rb") as chunks:
        blocks = _pieces(chunks)
        for _ in range(8):
            handle = AnalysisCache(directory)
            with handle.session() as db:
                index = ReaderIndex(db)
                for raw in blocks:
                    with io.StringIO(raw.decode(), newline=None) as source:
                        proofs = [
                            (label, " ".join(body))
                            for _, _, label, op, body in stream_statements(
                                entry, source
                            )
                            if op == "$p"
                        ]
                    if len(proofs) < 32:
                        continue
                    key = _reader_key(proofs)
                    data = db.read_block(key, table="static_v1")
                    assert data is not None
                    view = View.load(data)
                    rows = [set(_names(body.split())) for _, body in proofs]
                    names = sorted({n for row in rows for n in row})
                    for name in names:
                        count = handle.stats.static_projection_writes
                        result = _select(index, view, key, proofs, {name})
                        assert result == {
                            name: [i for i, row in enumerate(rows) if name in row]
                        }
                        if handle.stats.static_projection_writes > count:
                            break
                    if handle.stats.static_projection_writes == 16:
                        break
            assert (
                not handle.stats.errors and handle.stats.static_projection_writes == 16
            )


def compare(entry: Path, seed: Path, root: Path) -> None:
    reference = copytree(seed, root / "reference")
    compete(reference, "matched")
    directory = copytree(seed, root / "populated")
    before = keys(directory)
    populate(entry, directory)
    extra = keys(directory).keys() - before.keys()
    assert len(extra) == 128 and all(
        k.startswith(cache._PROJECTION_PREFIX) for k in extra
    )
    handle = AnalysisCache(directory)
    deletes: list[str] = []
    with handle.session() as db:
        for key, data in payloads(38, _RETAIN):
            db.write_block(key, data, table="static_v1")
        assert db.db is not None
        db.db.set_trace_callback(
            lambda sql: deletes.append(sql)
            if sql.startswith("DELETE FROM static_v1")
            else None
        )
    after = keys(directory)
    assert after == keys(reference)
    s = handle.stats
    assert not s.errors and s.static_projection_evictions == 128
    assert s.static_evictions == 384 and s.static_pack_evictions == 256
    assert len(deletes) == s.static_eviction_batches == 3
    lost = before.keys() - after.keys()
    print(
        json.dumps(
            dict(
                case="populated",
                lost_sha256=sha256(b"".join(sorted(lost))).hexdigest(),
                projections=s.static_projection_evictions,
                packs=s.static_pack_evictions,
                deletes=len(deletes),
                retained=sum(before[k] for k in before.keys() & after.keys()),
            )
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entry", type=Path)
    parser.add_argument("seed", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        compare(args.entry, args.seed, Path(tmp))
