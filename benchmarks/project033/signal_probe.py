"""Validate the experimental forecast input against real R13 writer costs."""

from __future__ import annotations

import argparse
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from choice_cases import read
from replay import R3

from skfd.analysis import AnalysisCache
from skfd.cli import main
from skfd.interop.static_index import ReaderIndex


def run(entry: Path, directory: Path) -> None:
    digest = sha256(entry.read_bytes()).hexdigest()
    actual: dict[str, int] = {}
    flush = ReaderIndex._flush

    def capture(index: ReaderIndex) -> None:
        if index._digests:
            assert not actual
            actual.update(index._costs)
        flush(index)

    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr), patch.object(
        ReaderIndex, "_flush", capture
    ):
        status = main(
            [
                "lint",
                "--review",
                "--review-cache",
                str(directory),
                "--review-cache-stats",
                "--json",
                str(entry),
            ]
        )
    result = stdout.getvalue().replace(json.dumps(str(entry)), '"set.mm"')
    stats = json.loads(stderr.getvalue())
    assert status == 0 and sha256(result.encode()).hexdigest() == R3[digest]
    assert not stats["errors"] and stats["static_segments_written"] == 1
    with AnalysisCache(directory).session() as db:
        corpus = read(entry, db, 0)
    # Every advisory bit can be decided at publication. The selector never
    # gets the test workload, the number of future requests or their sites.
    assert corpus.work == actual and len(actual) == stats["static_columns_written"]
    scores = {}
    for group, queries in corpus.groups.items():
        scores[group] = {
            "total": len(queries),
            "marked": sum(actual[q.name] >= 128 for q in queries),
            "work": sum(actual[q.name] for q in queries),
        }
    print(
        json.dumps(
            dict(
                input_sha256=digest,
                verified=len(actual),
                value_bytes=stats["static_write_bytes"],
                forecast=scores,
            )
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entry", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        run(args.entry.absolute(), Path(tmp))
