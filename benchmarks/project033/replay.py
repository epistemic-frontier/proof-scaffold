"""Linux, CPython, fresh processes. Pinned complete set.mm files supplied locally."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from hashlib import sha256
from pathlib import Path
from time import perf_counter

# R3 stdout with only the JSON string containing the absolute entry path replaced.
R3 = {
    "32a75a33dc781e89c03878a0965294b71a408a632d3dfc958e435f27deaa1767": "6af11c939fc138b05057e64049dab498ffa3914fba5acf5e7228eda59ccd01dc",
    "9f58d416e0b8b30423cf9d82b505a8d5bd0bab8844975612bc64ae26a3a27668": "d588e82ffdfb19d1f6c89da668304cffc6ecc484a49452d09bf0191e578c33da",
    "3852ac99616ec9c8222211eabd339f51eb87a4fc1e8cc6b73f3aff0d2676d002": "15911fb535baa2df7f906340c1181665e7b715801a42f93c3b8553397e817693",
}


def measure(
    python: Path,
    entry: Path,
    phase: str,
    sequence: int,
    cached: bool,
    cache_name: str = "cache",
) -> bytes:
    cache = entry.parent / cache_name
    flags = ["--review-cache", str(cache), "--review-cache-stats"] if cached else []
    cmd = [
        str(python),
        "-m",
        "skfd.cli",
        "lint",
        "--review",
        "--json",
        *flags,
        str(entry),
    ]
    env = dict(os.environ, PYTHONHASHSEED="7")
    for name in ("SKFD_PATH", "PYTHONPATH"):
        env.pop(name, None)
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = perf_counter()
        with subprocess.Popen(
            cmd, cwd=entry.parent, env=env, stdout=out, stderr=err
        ) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = perf_counter() - start
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(), err.read()
    if child.returncode:
        raise SystemExit(f"{phase} exited {child.returncode}: {stderr!r}")
    digest = sha256(entry.read_bytes()).hexdigest()
    normalized = stdout.replace(json.dumps(str(entry)).encode(), b'"set.mm"')
    result = sha256(normalized).hexdigest()
    if result != R3[digest]:
        raise SystemExit(f"{phase} differs from pinned R3 stdout: {result}")
    review = json.loads(stdout)["review"][0]
    print(
        json.dumps(
            {
                "run": sequence,
                "phase": phase,
                "input_sha256": digest,
                "normalized_stdout_sha256": result,
                "wall_s": round(elapsed, 3),
                "user_s": round(usage.ru_utime, 3),
                "system_s": round(usage.ru_stime, 3),
                "peak_kib": usage.ru_maxrss,
                "theorems": review["theorems"],
                "findings": len(review["findings"]),
                "cache": json.loads(stderr) if cached else None,
                "cache_bytes": sum(
                    p.stat().st_size for p in cache.glob("*") if p.is_file()
                ),
            }
        ),
        flush=True,
    )
    return stdout


def paired(entry: Path, r4: Path, pairs: int, after: Path | None) -> None:
    """Independent caches, same entry path, alternating warm process order."""
    versions = [("r4", r4.absolute()), ("r5", Path(sys.executable))]
    original: bytes | None = measure(
        Path(sys.executable), entry, "r5-uncached", 1, False
    )
    for i in range(pairs + 1 + int(after is not None)):
        if i > pairs:
            assert after is not None
            shutil.copyfile(after, entry)
            original = None
            phase = "edit"
        else:
            phase = "cold" if i == 0 else "warm"
        for name, python in versions:
            out = measure(python, entry, f"{name}-{phase}", i, True, f"cache-{name}")
            if original is not None and out != original:
                raise SystemExit(f"{name}-{phase} differs at the same path")
            original = out
        versions.reverse()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument(
        "--after", type=Path, help="Replace the same entry after warming"
    )
    baselines = parser.add_mutually_exclusive_group()
    baselines.add_argument(
        "--r3-python", type=Path, help="Python with the baseline wheel installed"
    )
    baselines.add_argument(
        "--r4-python", type=Path, help="Pair cached R4 with R5 in separate directories"
    )
    parser.add_argument("--warm-pairs", type=int, default=1)
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()
    if not sys.platform.startswith("linux") or min(args.runs, args.warm_pairs) < 1:
        parser.error("Expected Linux and a positive run count")
    if args.r4_python and args.runs != 1:
        parser.error("Use --warm-pairs to repeat the R4 comparison")
    for path in (args.database, args.after):
        if path and sha256(path.read_bytes()).hexdigest() not in R3:
            parser.error(f"Unknown database digest for {path}")
    for seq in range(1, args.runs + 1):
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp).resolve() / "set.mm"
            if args.r4_python:
                shutil.copyfile(args.database, entry)
                paired(entry, args.r4_python, args.warm_pairs, args.after)
                return
            for phase, path in (("initial", args.database), ("edit", args.after)):
                if not path:
                    continue
                shutil.copyfile(path, entry)
                original = None
                if args.r3_python:
                    original = measure(
                        args.r3_python.absolute(), entry, f"r3-{phase}", seq, False
                    )
                modes = (
                    ("uncached", "cold", "warm") if phase == "initial" else ("edit",)
                )
                for mode in modes:
                    out = measure(
                        Path(sys.executable), entry, mode, seq, mode != "uncached"
                    )
                    if original is not None and out != original:
                        raise SystemExit(f"{mode} differs from R3 at the same path")
                    original = out


if __name__ == "__main__":
    main()
