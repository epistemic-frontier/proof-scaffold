"""Linux resource checks for Project 030's pinned dual-verifier workloads."""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from skfd.verifier import mmverify


@dataclass(frozen=True)
class Budget:
    seconds: float
    rss_kib: int
    address_space_bytes: int


PROJECT = Budget(10, 96 * 1024, 512 * 1024**2)
LARGE = Budget(90, 256 * 1024, 1024**3)
PACKED_SHA256 = "1202c0dbcc1faacfa5fed6be125e1f81f9f274feb590a954bec15ac1e750872d"
ISET_SHA256 = "791c961a01633a996cb0d5c177f052768166ed244465d56e0a293ce6aa12f6b4"
NEGATIVE = b"$c t $. a $a t $. budget-invalid $p t $= ( a ) AA $.\n"


def measure(
    command: list[str],
    artifact: Path,
    budget: Budget,
    *,
    expect_rejection: bool = False,
) -> dict[str, object]:
    # GNU time accounts for one invocation. timeout owns the process group,
    # while prlimit execs the verifier with a hard virtual-address-space limit.
    with tempfile.TemporaryDirectory() as tmp:
        metrics = Path(tmp) / "metrics"
        with (Path(tmp) / "output").open("w+b") as output:
            proc = subprocess.run(
                [
                    "/usr/bin/time",
                    "-o",
                    str(metrics),
                    "-f",
                    "%e %M",
                    "timeout",
                    "--kill-after=1",
                    str(budget.seconds),
                    "prlimit",
                    f"--as={budget.address_space_bytes}:{budget.address_space_bytes}",
                    "--",
                    *command,
                    str(artifact),
                ],
                stdout=output,
                stderr=subprocess.STDOUT,
                check=False,
                env={**os.environ, "LC_ALL": "C"},
            )
            if expect_rejection:
                output.seek(0)
                diagnostic = output.read()
                target_reported = b"budget-invalid" in diagnostic and any(
                    marker in diagnostic
                    for marker in (
                        b"stack has >1 entry at end",
                        b"Proof does not end with a single statement",
                    )
                )
            else:
                target_reported = False
        elapsed, rss = metrics.read_text().splitlines()[-1].split()
    seconds, rss_kib = float(elapsed), int(rss)
    if proc.returncode == 124 or seconds > budget.seconds:
        outcome = "time_limit"
    elif rss_kib <= 0 or rss_kib > budget.rss_kib:
        outcome = "rss_out_of_bounds"
    elif expect_rejection:
        outcome = (
            "pass" if proc.returncode == 1 and target_reported else "missing_rejection"
        )
    else:
        outcome = "pass" if proc.returncode == 0 else "verifier_failed"
    return {
        "outcome": outcome,
        "returncode": proc.returncode,
        "seconds": seconds,
        "peak_rss_kib": rss_kib,
    }


def check_budgets(
    normal: Path, normal_sha256: str, packed: Path, iset: Path, knife: Path
) -> dict[str, object]:
    """Measure private, digest-checked copies. Every positive and negative run must pass."""
    if sys.platform != "linux":
        raise RuntimeError("the verifier budget benchmark requires Linux")
    workloads: list[dict[str, object]] = []
    passed = True
    verifier = Path(mmverify.__file__)
    commands = {
        "mmverify": [sys.executable, str(verifier)],
        "knife": [str(knife), "--verify"],
    }
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        negative = root / "negative-input.mm"
        negative.write_bytes(NEGATIVE)
        for name, source, digest, budget in [
            ("negative", negative, hashlib.sha256(NEGATIVE).hexdigest(), PROJECT),
            ("project-normal", normal, normal_sha256, PROJECT),
            ("project-compressed", packed, PACKED_SHA256, PROJECT),
            ("iset", iset, ISET_SHA256, LARGE),
        ]:
            artifact = root / f"{name}.mm"
            shutil.copyfile(source, artifact)
            if hashlib.sha256(artifact.read_bytes()).hexdigest() != digest:
                raise ValueError(f"unexpected {name} workload digest")
            runs = {
                tool: measure(
                    cmd, artifact, budget, expect_rejection=name == "negative"
                )
                for tool, cmd in commands.items()
            }
            passed = passed and all(run["outcome"] == "pass" for run in runs.values())
            workloads.append(
                {
                    "name": name,
                    "sha256": digest,
                    "bytes": artifact.stat().st_size,
                    "budget": asdict(budget),
                    "runs": runs,
                }
            )
    return {
        "passed": passed,
        "workloads": workloads,
        "platform": platform.platform(),
        "available_cpus": len(os.sched_getaffinity(0)),
        "python": platform.python_version(),
        "mmverify_sha256": hashlib.sha256(verifier.read_bytes()).hexdigest(),
        "knife_sha256": hashlib.sha256(knife.read_bytes()).hexdigest(),
    }
