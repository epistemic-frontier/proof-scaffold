"""Exercise the first, repeated and reverted df-topgen deletion on shared inputs."""

from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from shutil import copyfile, copytree, rmtree
from tempfile import TemporaryDirectory

from priority_probe import compete
from replay import measure
from static_probe import _DECLARATIONS


def compare(corpus: Path, seed: Path, case: str, old: Path, root: Path) -> None:
    base = copytree(seed, root / "base")
    aged = case == "matched"
    if aged:
        compete(base, case)
    original = corpus / ("before.mm" if aged else "set.mm")
    entry = root / "set.mm"
    raw = original.read_bytes()
    target = _DECLARATIONS["df-topgen"]
    assert raw.count(target) == 1
    changed = raw.replace(target, b"")
    del raw
    entry.write_bytes(changed)
    current = Path(sys.executable)
    check = subprocess.run(
        [current, "-m", "skfd.cli", "lint", "--review", "--json", str(entry)],
        capture_output=True,
        cwd=root,
    )
    assert check.returncode == 1 and not check.stderr
    digest = sha256(
        check.stdout.replace(json.dumps(str(entry)).encode(), b'"set.mm"')
    ).hexdigest()
    for version, python in (("r13", old), ("r14", current)):
        trial = copytree(base, root / "cache")
        entry.write_bytes(changed)
        for step in ("first", "repeat", "undo", "again", "legacy"):
            if step == "legacy" and version == "r13":
                continue
            if step == "undo":
                copyfile(original, entry)
            if step == "again":
                entry.write_bytes(changed)
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                result = measure(
                    old if step == "legacy" else python,
                    entry,
                    f"{case}-{version}-{step}",
                    1,
                    True,
                    error_digest=None if step == "undo" else digest,
                )
            print(buffer.getvalue(), end="", flush=True)
            stats = json.loads(buffer.getvalue())["cache"]
            assert not stats["errors"]
            if step == "undo":
                continue
            assert result == check.stdout
            if version == "r13" or step == "legacy":
                assert stats["static_pack_bytes"] == (4937 if aged else 4372)
                assert stats["static_replayed_rows"] == (243 if aged else 0)
            else:
                first = step == "first"
                assert stats["static_pack_bytes"] == stats["static_replayed_rows"] == 0
                assert stats["static_projection_rows"] == (243 if first else 0)
                for k in ("candidates", "pairs", "writes"):
                    assert stats["static_projection_" + k] == int(first)
                assert stats["static_projection_write_bytes"] == 42 * int(first)
                assert stats["static_projection_hits"] == int(not first)
                assert stats["static_projection_bytes"] == 42 * int(not first)
        rmtree(trial)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("seed", type=Path)
    parser.add_argument("case", choices=("main", "matched"))
    parser.add_argument("--r13-python", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        compare(
            args.corpus, args.seed, args.case, args.r13_python.absolute(), Path(tmp)
        )
