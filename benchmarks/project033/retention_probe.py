"""Counterfactual FIFO order on disposable copies of the same R12 #5436 seed."""

from __future__ import annotations

import argparse
import io
import json
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from shutil import copyfile, copytree, rmtree
from tempfile import TemporaryDirectory
from time import process_time_ns
from unittest.mock import patch

from aging_probe import age
from reclaim_probe import inventory
from replay import measure
from static_probe import _BEFORE, _DECLARATIONS

from skfd.analysis import cache
from skfd.analysis.blocks import Event, _pieces
from skfd.interop.mm import stream_statements
from skfd.interop.static_blocks import _key, _reader_key
from skfd.interop.static_index import (
    _PAGE,
    _column_key,
    _digest_key,
    _locator_key,
    _prefix,
)


def classify(entry: Path) -> tuple[dict[bytes, str], dict[bytes, int]]:
    assert sha256(entry.read_bytes()).hexdigest() == _BEFORE
    classes: dict[bytes, str] = {}
    digests: list[bytes] = []
    names: Counter[str] = Counter()
    with entry.open("rb") as stream:
        for raw in _pieces(stream):
            with io.StringIO(raw.decode(), newline=None) as text:
                events: list[Event] = []
                proofs = []
                for _, line, label, op, body in stream_statements(entry, text):
                    joined = " ".join(body)
                    events.append((line, label, op, joined, 0, ""))
                    if op == "$p":
                        proofs.append((label, joined))
                        d = sha256((label + "\n" + joined).encode()).digest()
                        digests.append(d)
                        classes[_locator_key(_prefix(d))] = "point"
                        i = body.index("$=") + 1
                        assert body[i] == "("
                        names.update(set(body[i + 1 : body.index(")", i + 1)]))
                classes[_key(events)] = "guard"
                classes[_reader_key(proofs)] = "view"
    segment = sha256(b"skfd.static.segment.1\0" + b"".join(digests)).digest()
    for i in range(0, len(digests), _PAGE):
        classes[_digest_key(segment, i // _PAGE)] = "digest"
    for name in names:
        classes[_column_key(segment, name)] = "column"
    assert len(digests) == 47673 and len(classes) == 49451
    return classes, {_column_key(segment, name): n for name, n in names.items()}


def prepare(
    directory: Path, policy: str, classes: dict[bytes, str], readers: dict[bytes, int]
) -> None:
    # Stable partitions of identical records. No index values are changed.
    # Reordering is an experimental intervention outside timed commands.
    priorities = {
        "fifo": {},
        "fanout": {"guard": 65536, "point": 65536, "view": 65536},
        "guards": {"guard": 1},
        "queries": {"point": 1, "column": 2, "view": 2, "guard": 2},
    }[policy]

    def rank(key: bytes) -> int:
        if policy == "fanout" and key in readers:
            return readers[key]
        return priorities.get(classes[key], 0)

    with closing(sqlite3.connect(next(directory.glob("*.sqlite3")))) as db:
        rows = db.execute("SELECT key,rowid FROM static_v1 ORDER BY rowid").fetchall()
        assert {k for k, _ in rows} == classes.keys()
        step = rows[-1][1] + 1
        db.executemany(
            "UPDATE static_v1 SET rowid=? WHERE key=?",
            [(rowid + step * rank(key), key) for key, rowid in rows if rank(key)],
        )
        # UPDATE charges the entire value. Restore the same accounting seed.
        db.execute(
            "UPDATE static_budget_v1 SET charged=(SELECT sum(length(value)) FROM static_v1)"
        )
        db.commit()
    assert inventory(directory)[:2] == (49451, 8759482)


def reorder(
    directory: Path, policy: str, classes: dict[bytes, str], readers: dict[bytes, int]
) -> None:
    prepare(directory, policy, classes, readers)
    trim = cache._trim_static
    elapsed = 0

    def timed(db: sqlite3.Connection, stats: cache.CacheStats) -> tuple[int, int]:
        nonlocal elapsed
        start = process_time_ns()
        result = trim(db, stats)
        elapsed += process_time_ns() - start
        return result

    with patch.object(cache, "_trim_static", timed):
        age(directory, False)
    with closing(sqlite3.connect(next(directory.glob("*.sqlite3")))) as db:
        left = Counter(
            classes.get(k, "padding")
            for (k,) in db.execute("SELECT key FROM static_v1")
        )
    print(
        json.dumps(
            dict(policy=policy, remaining=left, trim_cpu_ms=round(elapsed / 1e6, 3))
        ),
        flush=True,
    )


def run(corpus: Path, seed: Path, policy: str, root: Path) -> None:
    before = corpus / "before.mm"
    classes, readers = classify(before)
    base = copytree(seed, root / "aged")
    reorder(base, policy, classes, readers)
    trials(corpus, base, policy, root)


def trials(corpus: Path, base: Path, policy: str, root: Path) -> None:
    """Run each query on an independent copy of the same aged snapshot."""
    python = Path(sys.executable)
    entry = root / "set.mm"
    for case in ("revisit", "edit", "wcel", "df-topgen"):
        trial = copytree(base, root / "cache")
        copyfile(corpus / ("after.mm" if case == "edit" else "before.mm"), entry)
        digest = None
        if case in _DECLARATIONS:
            raw = entry.read_bytes()
            declaration = _DECLARATIONS[case]
            assert raw.count(declaration) == 1
            entry.write_bytes(raw.replace(declaration, b""))
            del raw
            check = subprocess.run(
                [python, "-m", "skfd.cli", "lint", "--review", "--json", str(entry)],
                capture_output=True,
                cwd=root,
            )
            assert check.returncode == 1 and not check.stderr
            digest = sha256(
                check.stdout.replace(json.dumps(str(entry)).encode(), b'"set.mm"')
            ).hexdigest()
        result = measure(
            python, entry, f"{policy}-{case}", 1, True, error_digest=digest
        )
        if case in _DECLARATIONS:
            assert result == check.stdout
        rmtree(trial)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("r12_seed", type=Path)
    parser.add_argument("policy", choices=["fifo", "guards", "queries", "fanout"])
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        run(args.corpus, args.r12_seed, args.policy, Path(tmp))
