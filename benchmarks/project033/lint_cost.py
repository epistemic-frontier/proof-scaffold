"""Time whole Linux CLI processes, isolating each cache history from the next."""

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

from repeat_edit import _ERRORS
from replay import R3
from static_probe import _AFTER, _BASE, _BEFORE, _DECLARATIONS

STATIC = "85459a3eb5c9957c561b16e14c0751a4a5f6021bace69d0749dd25ff63487b1c"
CASES = ("static", "plain", "cold", "warm", "edit", "invalid")
MODES = ("control", "clock", "sample", "defer")
PROBE = Path(__file__).with_name("lint_profile.py").absolute()


def fixture(corpus: Path, case: str) -> bytes:
    name, digest = {
        "edit": ("after", _AFTER),
        "seed": ("before", _BEFORE),
    }.get(case, ("set", _BASE))
    data = (corpus / f"{name}.mm").read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Wrong {name}.mm")
    if case == "invalid":
        line = _DECLARATIONS["df-topgen"]
        if data.count(line) != 1:
            raise ValueError("Expected one df-topgen")
        return data.replace(line, b"")
    return data


def validate(
    entry: Path, case: str, status: int, stdout: bytes
) -> dict[str, str | int]:
    normalized = stdout.replace(json.dumps(str(entry)).encode(), b'"set.mm"')
    digest = sha256(normalized).hexdigest()
    expected = {
        "static": STATIC,
        "seed": R3[_BEFORE],
        "edit": R3[_AFTER],
        "invalid": _ERRORS["df-topgen"],
    }.get(case, R3[_BASE])
    if digest != expected or status != int(case == "invalid"):
        raise ValueError(f"{case} exited {status}, normalized stdout {digest}")
    result = json.loads(stdout)
    reports = result.get("review", [])
    return dict(
        status=status,
        normalized_stdout_sha256=digest,
        diagnostics=len(result["diagnostics"]),
        findings=sum(len(r["findings"]) for r in reports),
        output_bytes=len(stdout),
    )


def run(entry: Path, case: str, mode: str, index: int, cache: Path) -> None:
    args = ["lint", "--json"]
    if case != "static":
        args.append("--review")
    if case not in ("static", "plain"):
        args += ["--review-cache", str(cache), "--review-cache-stats"]
    args.append(str(entry))
    trace = entry.with_suffix(".trace")
    trace.unlink(missing_ok=True)
    command = (
        ["-m", "skfd.cli"] if mode == "control" else [str(PROBE), mode, str(trace)]
    )
    env = dict(os.environ, PYTHONHASHSEED="7", PYTHONDONTWRITEBYTECODE="1")
    for key in ("SKFD_PATH", "PYTHONPATH"):
        env.pop(key, None)
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = perf_counter()
        with subprocess.Popen(
            [sys.executable, *command, *args],
            env=env,
            cwd=entry.parent,
            stdout=out,
            stderr=err,
        ) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        wall = perf_counter() - start
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(), err.read()
    if child.returncode != int(case == "invalid"):
        raise RuntimeError(f"{case}/{mode}: {stderr[-2048:]!r}")
    cpu = usage.ru_utime + usage.ru_stime
    row: dict[str, object] = dict(
        case=case,
        mode=mode,
        run=index,
        wall_s=wall,
        cpu_s=cpu,
        user_s=usage.ru_utime,
        system_s=usage.ru_stime,
        peak_kib=usage.ru_maxrss,
        input_sha256=sha256(entry.read_bytes()).hexdigest(),
        **validate(entry, case, child.returncode, stdout),
    )
    if case not in ("static", "plain"):
        row["cache"] = json.loads(stderr)
    elif stderr:
        raise ValueError(stderr)
    if mode != "control":
        details = json.loads(trace.read_text())
        phases = details["phases"]
        phases["exit"] = cpu - sum(phases.values())
        if min(phases.values()) < 0:
            raise ValueError("Inconsistent phase clocks")
        row.update(details)
    print(json.dumps(row), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--cases", nargs="+", choices=CASES, default=CASES)
    parser.add_argument("--modes", nargs="+", choices=MODES, default=MODES[:3])
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("Positive round count required")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        entry = root / "set.mm"
        seeds = {"warm": "cold", "invalid": "cold", "edit": "seed"}
        for seed in sorted({seeds[c] for c in args.cases if c in seeds}):
            entry.write_bytes(fixture(args.corpus, seed))
            run(entry, seed, "control", 0, root / seed)
        work = root / "work"
        modes = list(args.modes)
        for index in range(1, args.rounds + 1):
            for case in args.cases:
                entry.write_bytes(fixture(args.corpus, case))
                for mode in modes:
                    if work.exists():
                        shutil.rmtree(work)
                    if case in seeds:
                        shutil.copytree(root / seeds[case], work)
                    run(entry, case, mode, index, work)
            modes = modes[1:] + modes[:1]


if __name__ == "__main__":
    main()
