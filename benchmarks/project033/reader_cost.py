"""Measure publication of written name indexes independently of CLI timings."""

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


def run(entry: Path) -> None:
    digest = sha256(entry.read_bytes()).hexdigest()
    assert digest in R3
    original = _Readers.publish
    keys: list[bytes] = []
    pairs = columns = elapsed = 0

    def publish(owner: _Readers, events: Sequence[Event], body_key: bytes) -> None:
        nonlocal pairs, columns, elapsed
        start = process_time_ns()
        original(owner, events, body_key)
        elapsed += process_time_ns() - start
        if owner.key is not None:
            keys.append(owner.key)
            pairs += sum(map(len, owner.positions.values()))
            columns += len(owner.positions)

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
        ):
            start = process_time_ns()
            code = main(args)
            total = process_time_ns() - start
        stats = json.loads(stderr.getvalue())
        output = stdout.getvalue().replace(json.dumps(str(entry)), '"set.mm"')
        assert code == 0 and sha256(output.encode()).hexdigest() == R3[digest]
        assert not stats["errors"] and not stats["static_evictions"]
        assert stats["static_proofs_indexed"] == stats["static_proofs_checked"]
        with closing(sqlite3.connect(next(Path(folder).glob("*.sqlite3")))) as db:
            sizes = dict(db.execute("SELECT key,length(value) FROM static_v1"))
        assert len(keys) == len(set(keys)) and set(keys) <= sizes.keys()
        print(
            json.dumps(
                dict(
                    input_sha256=digest,
                    proof_rows=stats["static_proofs_indexed"],
                    index_records=len(keys),
                    block_name_pairs=columns,
                    proof_name_pairs=pairs,
                    value_bytes=sum(sizes[k] for k in keys),
                    static_table_value_bytes=sum(sizes.values()),
                    publication_cpu_s=round(elapsed / 1e9, 4),
                    cli_cpu_s=round(total / 1e9, 4),
                    share_percent=round(100 * elapsed / total, 2),
                )
            )
        )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    run(parser.parse_args().database.resolve())
