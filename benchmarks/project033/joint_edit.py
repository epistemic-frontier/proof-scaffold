"""R16. Edit neighboring declarations in the full database, in fresh CLI processes."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from replay import measure
from static_probe import _BASE

_NAMES = ("df-funpart", "df-fullfun", "df-image", "df-succf", "df-apply")
_STEPS = (
    ("pair", "01"),
    ("retry", "01"),
    ("extend", "0123"),
    ("replace", "0134"),
    ("narrow", "34"),
    ("undo", ""),
    ("redo", "01"),
)


def revise(data: bytes, selected: str) -> bytes:
    for index in selected:
        old = _NAMES[int(index)].encode() + b" $a "
        new = b"zz" + old[2:]
        assert data.count(old) == 1 and new.split()[0] not in data
        data = data.replace(old, new)
    return data


def reference(python: Path, path: Path) -> str:
    result = subprocess.run(
        [python, "-m", "skfd.cli", "lint", "--review", "--json", str(path)],
        cwd=path.parent,
        capture_output=True,
    )
    assert result.returncode == 1 and not result.stderr
    findings = json.loads(result.stdout)["diagnostics"]
    assert findings and all(d["code"] == "MM005" for d in findings)
    return sha256(
        result.stdout.replace(json.dumps(str(path)).encode(), b'"set.mm"')
    ).hexdigest()


def run(
    original: Path, seed: Path, root: Path, old: Path, control_only: bool, reverse: bool
) -> None:
    data = original.read_bytes()
    assert sha256(data).hexdigest() == _BASE
    path = root / "set.mm"
    candidates = {"r15": old}
    if not control_only:
        candidates["r16"] = Path(sys.executable)
    expected: dict[str, str] = {}
    for name in candidates:
        shutil.copytree(seed, root / name)
    for step, (phase, change) in enumerate(_STEPS):
        path.write_bytes(revise(data, change))
        if change and change not in expected:
            expected[change] = reference(old, path)
        outputs: list[bytes] = []
        versions = list(candidates)
        if bool(step % 2) != reverse:
            versions.reverse()
        for name in versions:
            result = measure(
                candidates[name],
                path,
                name + "-" + phase,
                step,
                True,
                cache_name=name,
                error_digest=expected.get(change),
            )
            outputs.append(result)
        assert outputs[0] == outputs[-1]
    if not control_only:
        # Cross-read the other version's writes. This last step is outside the trace.
        path.write_bytes(revise(data, "0134"))
        for version, directory in (("r15", "r16"), ("r16", "r15")):
            measure(
                candidates[version],
                path,
                version + "-cross",
                len(_STEPS),
                True,
                cache_name=directory,
                error_digest=expected["0134"],
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entry", type=Path)
    parser.add_argument("seed", type=Path)
    parser.add_argument("--r15-python", type=Path, required=True)
    parser.add_argument("--control-only", action="store_true")
    parser.add_argument(
        "--reverse", action="store_true", help="Run the candidate first at even steps"
    )
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        run(
            args.entry,
            args.seed,
            Path(temp),
            args.r15_python.absolute(),
            args.control_only,
            args.reverse,
        )
