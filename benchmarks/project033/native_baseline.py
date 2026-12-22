"""R18 fresh-process comparisons. Use an installed Python package and native wheel."""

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

from lint_cost import fixture, run, validate

BRIDGE = Path(__file__).resolve().parent / "native/bridge.py"
MODES = ("python", "cached", "rust", "pyo3", "adapter")
TARGETS = ("f1resrcmplf1d", "idi")


def process(
    command: list[str], cwd: Path
) -> tuple[bytes, bytes, int, dict[str, float]]:
    env = dict(os.environ, PYTHONHASHSEED="7", PYTHONDONTWRITEBYTECODE="1")
    for key in ("SKFD_PATH", "PYTHONPATH"):
        env.pop(key, None)
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = perf_counter()
        with subprocess.Popen(
            command, cwd=cwd, env=env, stdout=out, stderr=err
        ) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        wall = perf_counter() - start
        out.seek(0)
        err.seek(0)
        return (
            out.read(),
            err.read(),
            child.returncode,
            dict(
                wall_s=wall,
                cpu_s=usage.ru_utime + usage.ru_stime,
                user_s=usage.ru_utime,
                system_s=usage.ru_stime,
                peak_kib=usage.ru_maxrss,
            ),
        )


def command(exe: Path, mode: str, entry: Path, targets: tuple[str, ...]) -> list[str]:
    flags = [item for t in targets for item in ("--review-target", t)]
    if mode in ("rust", "sections"):
        return [str(exe), str(entry), "--timing", *flags]
    if mode == "bulk":
        return [sys.executable, str(BRIDGE.with_name("bulk.py")), str(entry), *targets]
    if mode in ("pyo3", "adapter"):
        return [sys.executable, str(BRIDGE), mode, str(entry), *targets]
    if mode == "cached":
        flags += ["--review-cache", str(entry.parent / "work"), "--review-cache-stats"]
    return [
        sys.executable,
        "-m",
        "skfd.cli",
        "lint",
        "--review",
        "--json",
        *flags,
        str(entry),
    ]


def compare(
    exe: Path, entry: Path, case: str, modes: list[str], index: int, digest: str
) -> None:
    targets = TARGETS if case == "targets" else ()
    expected = None
    for mode in modes:
        if mode == "cached":
            work = entry.parent / "work"
            if work.exists():
                shutil.rmtree(work)
            shutil.copytree(entry.parent / ("seed" if case == "edit" else "cold"), work)
        stdout, stderr, status, metrics = process(
            command(exe, mode, entry, targets), entry.parent
        )
        if status != int(case == "invalid"):
            raise ValueError(f"{mode} {case} status {status}: {stderr[-1024:]!r}")
        if expected is None:
            expected = stdout
        if stdout != expected:
            raise ValueError(f"{mode} {case} differs from {modes[0]}")
        if targets:
            if "python" not in modes:
                raise ValueError("Targets require an uncached Python control")
            r = json.loads(stdout)["review"][0]
            if [t["label"] for t in r["usage"]["targets"]] != list(targets):
                raise ValueError("Missing target closure")
            receipt: dict[str, int | str] = dict(
                status=status,
                output_bytes=len(stdout),
                findings=len(r["findings"]),
                diagnostics=0,
                normalized_stdout_sha256=sha256(
                    stdout.replace(json.dumps(str(entry)).encode(), b'"set.mm"')
                ).hexdigest(),
            )
            del r
        else:
            receipt = validate(entry, case, status, stdout)
        row: dict[str, object] = dict(
            case=case,
            mode=mode,
            run=index,
            input_sha256=digest,
            stdout_sha256=sha256(stdout).hexdigest(),
            **receipt,
            **metrics,
        )
        if mode == "cached":
            row["cache"] = json.loads(stderr)
        elif mode == "sections":
            first, second = stderr.splitlines()
            sections = json.loads(first)
            stages = json.loads(second)
            other = stages[1] - sum(sections)
            if other < 0 or len(sections) != 6:
                raise ValueError("Invalid nested section clocks")
            row["stages_s"] = stages
            row["sections_s"] = dict(
                zip(
                    (
                        "lexer",
                        "formulas",
                        "frames",
                        "resolve",
                        "calls",
                        "matches",
                        "other",
                    ),
                    [*sections, other],
                    strict=True,
                )
            )
        elif mode == "rust":
            row["stages_s"] = json.loads(stderr)
        elif mode in ("pyo3", "adapter", "bulk"):
            row.update(json.loads(stderr))
        elif stderr:
            raise ValueError(stderr)
        print(json.dumps(row), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument(
        "--cases",
        nargs="+",
        choices=["warm", "edit", "targets", "invalid"],
        default=["warm", "edit"],
    )
    parser.add_argument(
        "--modes", nargs="+", choices=(*MODES, "bulk", "sections"), default=MODES
    )
    args = parser.parse_args()
    if "bulk" in args.modes and "invalid" in args.cases:
        parser.error("Cannot publish a snapshot with static errors")
    if args.rounds < 1:
        parser.error("Need at least one round")
    exe = args.exe.resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        entry = root / "set.mm"
        if "cached" in args.modes:
            for seed in sorted({"seed" if c == "edit" else "cold" for c in args.cases}):
                entry.write_bytes(fixture(args.corpus, seed))
                run(entry, seed, "control", 0, root / seed)
        modes = list(args.modes)
        for i in range(1, args.rounds + 1):
            for case in args.cases:
                data = fixture(args.corpus, case)
                entry.write_bytes(data)
                digest = sha256(data).hexdigest()
                del data
                compare(exe, entry, case, modes, i, digest)
            modes = modes[2:] + modes[:2]


if __name__ == "__main__":
    main()
