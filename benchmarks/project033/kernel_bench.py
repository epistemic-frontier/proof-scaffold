"""R26 Linux measurements with an installed platform wheel and the R3 oracle."""

from __future__ import annotations

import argparse
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
from hashlib import file_digest
from pathlib import Path
from time import perf_counter

from resident_bench import TARGETS, verify
from static_probe import _AFTER, _BASE, _BEFORE

FILES = {"set": _BASE, "before": _BEFORE, "after": _AFTER}
SOURCES = {
    "edit": "after",
    "undo": "before",
    "before": "before",
    "targets": "set",
    "set": "set",
}


def worker(entry: Path, mode: str) -> None:
    from skfd.kernel import negotiate

    choice = negotiate("resident", "review", "review-input", backend="native")
    if choice.source != "bundled":
        raise RuntimeError("Install the candidate platform wheel first")
    native = choice.require_native()
    lint = native.Resident().lint if mode == "resident" else native.lint
    for line in sys.stdin:
        step = line.strip()
        if mode in ("python", "default"):
            # Exactly one child per supervisor, so ru_maxrss is command-local.
            argv = [
                sys.executable,
                "-m",
                "skfd.cli",
                "lint",
                "--json",
                "--review",
                "--show-backend",
            ]
            if mode == "python":
                argv += ["--review-backend", "python"]
            if step == "targets":
                for label in TARGETS:
                    argv += ["--review-target", label]
            start = perf_counter()
            proc = subprocess.run(
                [*argv, str(entry)], cwd=entry.parent, capture_output=True
            )
            elapsed = perf_counter() - start
            peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
            expected = b"native" if mode == "default" else b"python"
            if b"review backend=" + expected not in proc.stderr:
                raise RuntimeError(proc.stderr[-1000:])
            status, payload = proc.returncode, proc.stdout
        else:
            start = perf_counter()
            status, payload, _ = lint(str(entry), [])
            elapsed = perf_counter() - start
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        result = verify(entry, step, FILES[SOURCES[step]], status, payload)
        print(
            json.dumps(
                dict(
                    mode=mode,
                    step=step,
                    status=status,
                    seconds=elapsed,
                    peak_kib=peak,
                    **result,
                )
            ),
            flush=True,
        )
        del payload


def run(corpus: Path, entry: Path, kind: str) -> None:
    for name, digest in FILES.items():
        with (corpus / f"{name}.mm").open("rb") as f:
            if file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError(f"Wrong {name}.mm")
    if kind in ("commands", "repeat"):
        cases = [
            (m, [s])
            for s in ("set", "targets", "before", "edit")
            for m in (
                ("default", "python")
                if kind == "commands"
                else ("python", "default", "default", "python")
            )
        ]
    else:
        cases = [(m, ["before"] + ["edit", "undo"] * 16) for m in ("full", "resident")]
    seen: dict[str, str] = {}
    for mode, steps in cases:
        with subprocess.Popen(
            [sys.executable, __file__, "--worker", mode, str(entry)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as proc:
            assert proc.stdin and proc.stdout
            try:
                for i, step in enumerate(steps):
                    source = SOURCES[step]
                    shutil.copyfile(corpus / f"{source}.mm", entry)
                    os.utime(entry, ns=(1700000000000000000,) * 2)
                    proc.stdin.write(step + "\n")
                    proc.stdin.flush()
                    row = json.loads(proc.stdout.readline())
                    key = step if step == "targets" else source
                    if (
                        row["step"] != step
                        or row["mode"] != mode
                        or seen.setdefault(key, row["stdout_sha256"])
                        != row["stdout_sha256"]
                    ):
                        raise ValueError("Different raw output at the same path")
                    print(json.dumps(dict(index=i, **row)), flush=True)
            finally:
                proc.stdin.close()
            if proc.wait():
                raise RuntimeError("Measurement worker failed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--worker", choices=("python", "default", "resident", "full"))
    parser.add_argument(
        "--case", choices=("commands", "repeat", "history"), default="history"
    )
    args = parser.parse_args()
    if args.worker:
        worker(args.path, args.worker)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            run(args.path.resolve(), Path(tmp).resolve() / "set.mm", args.case)


if __name__ == "__main__":
    main()
