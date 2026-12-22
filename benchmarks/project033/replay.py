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

_BASE = "32a75a33dc781e89c03878a0965294b71a408a632d3dfc958e435f27deaa1767"
# R7 stdout for the three description rules on the original database only.
_DESCRIPTIONS = "836a1754256433a098e92e67a7aa45fa6e7c4db71491243a9db7e0338b962598"
_UNUSED = "f6c2f1c038622b8f1f7d000c7ac427d70be792653eb73a71ee116ebb3316fa2f"


def measure(
    python: Path,
    entry: Path,
    phase: str,
    sequence: int,
    cached: bool,
    cache_name: str = "cache",
    descriptions: bool = False,
    error_digest: str | None = None,
) -> bytes:
    cache = entry.parent / cache_name
    flags = ["--review-cache", str(cache), "--review-cache-stats"] if cached else []
    if descriptions:
        for code in ("RV001", "RV002", "RV003"):
            flags.extend(["--review-rule", code])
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
    if child.returncode != int(error_digest is not None):
        raise SystemExit(f"{phase} exited {child.returncode}: {stderr!r}")
    digest = sha256(entry.read_bytes()).hexdigest()
    normalized = stdout.replace(json.dumps(str(entry)).encode(), b'"set.mm"')
    result = sha256(normalized).hexdigest()
    # An unused float inserted on the original line preserves the R3 report.
    expected = error_digest or (
        _DESCRIPTIONS if descriptions else R3[_BASE if digest == _UNUSED else digest]
    )
    if result != expected:
        raise SystemExit(f"{phase} differs from pinned stdout: {result}")
    output = json.loads(stdout)
    review = output["review"][0] if output["review"] else None
    assert (review is None) == (error_digest is not None)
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
                "theorems": review["theorems"] if review else None,
                "findings": len(review["findings"]) if review else None,
                "diagnostics": len(output["diagnostics"]),
                "cache": json.loads(stderr) if cached else None,
                "cache_bytes": sum(
                    p.stat().st_size for p in cache.glob("*") if p.is_file()
                ),
            }
        ),
        flush=True,
    )
    return stdout


def paired(
    entry: Path,
    baseline: tuple[str, Path],
    pairs: int,
    after: Path | None,
    unused_root: bool,
    descriptions: bool,
) -> None:
    """Independent caches, same entry path, alternating warm process order."""
    versions = [baseline, ("r16", Path(sys.executable))]
    original: bytes | None = measure(
        Path(sys.executable), entry, "r16-uncached", 1, False, descriptions=descriptions
    )
    for i in range(pairs + 1 + int(after is not None or unused_root)):
        if i > pairs and unused_root:
            marker = b"wph $f wff ph $."
            replacement = marker + b" $v r5unusedph $. r5unusedwph $f wff r5unusedph $."
            data = entry.read_bytes().replace(marker, replacement)
            if sha256(data).hexdigest() != _UNUSED:
                raise SystemExit("Expected the pinned root edit")
            entry.write_bytes(data)
            phase = "unused-root"
        elif i > pairs:
            assert after is not None
            shutil.copyfile(after, entry)
            original = None
            phase = "edit"
        else:
            phase = "cold" if i == 0 else "warm"
        for name, python in versions:
            out = measure(
                python, entry, f"{name}-{phase}", i, True, f"cache-{name}", descriptions
            )
            if original is not None and out != original:
                raise SystemExit(f"{name}-{phase} differs at the same path")
            original = out
        versions.reverse()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    edits = parser.add_mutually_exclusive_group()
    edits.add_argument(
        "--after", type=Path, help="Replace the same entry after warming"
    )
    edits.add_argument(
        "--unused-root",
        action="store_true",
        help="Insert an unused root float after warming",
    )
    edits.add_argument(
        "--descriptions",
        action="store_true",
        help="Time RV001–RV003 on the pinned input against R7 through R15",
    )
    baselines = parser.add_mutually_exclusive_group()
    baselines.add_argument(
        "--r3-python", type=Path, help="Python with the baseline wheel installed"
    )
    baselines.add_argument(
        "--r4-python", type=Path, help="Pair cached R4 with R16 in separate directories"
    )
    baselines.add_argument(
        "--r5-python", type=Path, help="Pair cached R5 with R16 in separate directories"
    )
    baselines.add_argument(
        "--r6-python", type=Path, help="Pair cached R6 with R16 in separate directories"
    )
    baselines.add_argument(
        "--r7-python", type=Path, help="Pair cached R7 with R16 in separate directories"
    )
    baselines.add_argument(
        "--r8-python", type=Path, help="Pair cached R8 with R16 in separate directories"
    )
    baselines.add_argument(
        "--r9-python", type=Path, help="Pair cached R9 with R16 in separate directories"
    )
    baselines.add_argument(
        "--r10-python",
        type=Path,
        help="Pair cached R10 with R16 in separate directories",
    )
    baselines.add_argument(
        "--r11-python",
        type=Path,
        help="Pair cached R11 with R16 in separate directories",
    )
    baselines.add_argument(
        "--r12-python",
        type=Path,
        help="Pair cached R12 with R16 in separate directories",
    )
    baselines.add_argument(
        "--r13-python",
        type=Path,
        help="Pair cached R13 with R16 in separate directories",
    )
    baselines.add_argument(
        "--r14-python",
        type=Path,
        help="Pair cached R14 with R16 in separate directories",
    )
    baselines.add_argument(
        "--r15-python",
        type=Path,
        help="Pair cached R15 with R16 in separate directories",
    )
    parser.add_argument("--warm-pairs", type=int, default=1)
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()
    if not sys.platform.startswith("linux") or min(args.runs, args.warm_pairs) < 1:
        parser.error("Expected Linux and a positive run count")
    peer = (
        args.r15_python
        or args.r14_python
        or args.r13_python
        or args.r12_python
        or args.r11_python
        or args.r10_python
        or args.r9_python
        or args.r8_python
        or args.r7_python
        or args.r6_python
        or args.r5_python
        or args.r4_python
    )
    if peer and args.runs != 1:
        parser.error("Use --warm-pairs to repeat the cached comparison")
    if args.unused_root and (
        not peer or sha256(args.database.read_bytes()).hexdigest() != _BASE
    ):
        parser.error("--unused-root requires a cached baseline and the 4117c0ce input")
    if args.descriptions and (
        not (
            args.r7_python
            or args.r8_python
            or args.r9_python
            or args.r10_python
            or args.r11_python
            or args.r12_python
            or args.r13_python
            or args.r14_python
            or args.r15_python
        )
        or sha256(args.database.read_bytes()).hexdigest() != _BASE
    ):
        parser.error(
            "--descriptions requires --r7-python through --r15-python and the 4117c0ce input"
        )
    for path in (args.database, args.after):
        if path and sha256(path.read_bytes()).hexdigest() not in R3:
            parser.error(f"Unknown database digest for {path}")
    for seq in range(1, args.runs + 1):
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp).resolve() / "set.mm"
            if peer:
                shutil.copyfile(args.database, entry)
                name = next(
                    f"r{i}" for i in range(4, 16) if getattr(args, f"r{i}_python")
                )
                baseline = (name, peer.absolute())
                paired(
                    entry,
                    baseline,
                    args.warm_pairs,
                    args.after,
                    args.unused_root,
                    args.descriptions,
                )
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
