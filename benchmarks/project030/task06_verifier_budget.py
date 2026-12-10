"""Measure both release verifiers on the four archived Task 06 projected artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

from skfd.verifier import mmverify
from verifier_budget import NEGATIVE, PROJECT, measure

CASES = ("id-first", "id-first-compressed", "id0-first", "id0-first-compressed")


def run(artifacts: Path, receipts: Path, knife: Path) -> dict[str, object]:
    script = Path(mmverify.__file__).resolve()
    commands = {
        "mmverify": [sys.executable, str(script)],
        "knife": [str(knife.resolve()), "--verify"],
    }
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        digests: dict[str, str] = {}
        for case in CASES:
            data = (artifacts / f"{case}.mm").read_bytes()
            record = json.loads((receipts / f"{case}.json").read_bytes())
            digest = hashlib.sha256(data).hexdigest()
            if (
                digest != record["artifact_sha256"]
                or digest != record["cold_rebuild_sha256"]
            ):
                raise ValueError(f"artifact differs from release receipt: {case}")
            (root / f"{case}.mm").write_bytes(data)
            digests[case] = digest

        negative = root / "negative.mm"
        negative.write_bytes(NEGATIVE)
        control = {
            tool: measure(command, negative, PROJECT, expect_rejection=True)
            for tool, command in commands.items()
        }
        jobs = [(case, tool) for case in CASES for tool in commands]
        samples = []
        for trial in range(5):
            for case, tool in jobs if trial % 2 == 0 else reversed(jobs):
                result = measure(commands[tool], root / f"{case}.mm", PROJECT)
                samples.append(
                    {"trial": trial + 1, "artifact": case, "verifier": tool, **result}
                )

    return {
        "passed": all(
            row["outcome"] == "pass" for row in [*samples, *control.values()]
        ),
        "budget_per_process": asdict(PROJECT),
        "platform": platform.platform(),
        "available_cpus": len(os.sched_getaffinity(0)),
        "python": platform.python_version(),
        "tool_sha256": {
            "mmverify": hashlib.sha256(script.read_bytes()).hexdigest(),
            "knife": hashlib.sha256(knife.read_bytes()).hexdigest(),
        },
        "artifact_sha256": digests,
        "negative_control": control,
        "samples": samples,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("artifacts", "receipts", "knife"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    report = run(args.artifacts, args.receipts, args.knife)
    print(json.dumps(report, indent=2))
    sys.exit(0 if report["passed"] else 1)
