"""Measure publication and stored value sizes on a pinned cold static index."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import tempfile
from argparse import ArgumentParser
from collections.abc import Sequence
from contextlib import closing, redirect_stderr, redirect_stdout
from hashlib import sha256
from pathlib import Path
from time import process_time_ns
from unittest.mock import patch

from replay import R3

from skfd.analysis.blocks import Event
from skfd.cli import main
from skfd.interop.static_blocks import _Readers
from skfd.interop.static_storage import _route_key
from skfd.analysis.cache import _PACK_PREFIX
from skfd.interop.static_index import (
    _PAGE,
    ReaderIndex,
    _column_key,
    _digest_key,
)


def run(entry: Path) -> None:
    digest = sha256(entry.read_bytes()).hexdigest()
    assert digest in R3
    original = _Readers.publish
    drain = ReaderIndex.finish
    views: set[bytes] = set()
    guards: set[bytes] = set()
    names: set[str] = set()
    digests: list[bytes] = []
    elapsed = batches = 0

    def publish(owner: _Readers, events: Sequence[Event], body_key: bytes) -> None:
        nonlocal elapsed
        start = process_time_ns()
        original(owner, events, body_key)
        elapsed += process_time_ns() - start
        guards.add(body_key)
        if owner.key is not None:
            views.add(owner.key)
            digests.extend(owner.digests)
            for row in owner.rows.values():
                names.update(row)

    def finish(index: ReaderIndex) -> None:
        nonlocal batches
        start = process_time_ns()
        drain(index)
        batches += process_time_ns() - start

    with tempfile.TemporaryDirectory() as folder:
        stdout, stderr = io.StringIO(), io.StringIO()
        os.environ.pop("SKFD_PATH", None)
        args = [
            "lint",
            "--review-cache",
            folder,
            "--review-cache-stats",
            "--json",
            str(entry),
        ]
        with redirect_stdout(stdout), redirect_stderr(stderr), patch.object(
            _Readers, "publish", publish
        ), patch.object(ReaderIndex, "finish", finish):
            start = process_time_ns()
            code = main(args)
            total = process_time_ns() - start
        stats = json.loads(stderr.getvalue())
        output = stdout.getvalue().replace(json.dumps(str(entry)), '"set.mm"')
        assert code == 0 and sha256(output.encode()).hexdigest() == R3[digest]
        assert not stats["errors"] and not stats["static_evictions"]
        assert stats["static_segments_written"] == 1
        assert (
            stats["static_proofs_indexed"]
            == len(digests)
            == stats["static_proofs_checked"]
        )
        assert stats["static_columns_written"] == len(names)
        segment = sha256(b"skfd.static.segment.1\0" + b"".join(digests)).digest()
        with closing(sqlite3.connect(next(Path(folder).glob("*.sqlite3")))) as db:
            sizes = dict(db.execute("SELECT key,length(value) FROM static_v1"))
        records = {
            "views": views,
            "guards": guards,
            "digest_pages": {
                _digest_key(segment, i // _PAGE) for i in range(0, len(digests), _PAGE)
            },
            "direct": {_column_key(segment, name) for name in names}.intersection(
                sizes
            ),
            "packs": {key for key in sizes if key.startswith(_PACK_PREFIX)},
            "routes": {_route_key(d) for d in digests},
        }
        assert len(records["packs"]) == stats["static_packs_written"]
        assert len(records["direct"]) + stats["static_columns_packed"] == len(names)
        assert len(records["routes"]) == stats["static_routes_written"]
        stored = {k: sum(sizes[key] for key in keys) for k, keys in records.items()}
        assert (
            sum(stored.values()) == sum(sizes.values()) == stats["static_write_bytes"]
        )
        assert sum(map(len, records.values())) == len(sizes)
        print(
            json.dumps(
                dict(
                    input_sha256=digest,
                    proof_rows=len(digests),
                    proof_name_pairs=stats["static_pairs_indexed"],
                    records={k: len(keys) for k, keys in records.items()},
                    value_bytes=stored,
                    static_table_value_bytes=sum(sizes.values()),
                    staging_cpu_s=round(elapsed / 1e9, 4),
                    batch_cpu_s=round(batches / 1e9, 4),
                    cli_cpu_s=round(total / 1e9, 4),
                    share_percent=round(100 * (elapsed + batches) / total, 2),
                )
            )
        )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    run(parser.parse_args().database.resolve())
