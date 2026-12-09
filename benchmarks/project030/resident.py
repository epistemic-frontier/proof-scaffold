"""Resident target replay against the Step 1 full-monolith control."""

from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

from skfd.proof.session import ProofSession
from skfd.proof.slice import TheoremSlice


def compare(
    data: bytes, digest: str, target: str, knife: Path, directory: Path
) -> dict[str, object]:
    started = perf_counter()
    env = TheoremSlice.from_verified(data, target, verified_sha256=digest)
    metrics: dict[str, object] = {"snapshot_seconds": perf_counter() - started}
    end = len(env.proof)
    stub = directory / f"{target}.dev.mm"
    for proof, expected in [(env.proof[:-1], False), (env.proof, True)]:
        stub.write_text(env.dev_text(proof))
        for command in (
            [str(knife), "--verify"],
            [sys.executable, "-m", "skfd.verifier.mmverify"],
        ):
            run = subprocess.run(
                [*command, str(stub)], capture_output=True, text=True, timeout=120
            )
            if (
                run.returncode < 0
                or (run.returncode == 0) != expected
                or (not expected and target not in run.stdout + run.stderr)
            ):
                raise RuntimeError(
                    f"slice verifier disagreement: {command}: {run.stdout} {run.stderr}"
                )

    for mode in ("B", "C"):
        session = ProofSession(env)
        attempt = session.start_attempt(reuse_prefix=mode == "C")
        if attempt.check().status != "accepted_locally":
            raise ValueError("initial local proof failed")
        rev = 0
        samples: dict[str, list[float]] = {"remove": [], "restore": []}
        counts: dict[str, list[int]] = {"remove": [], "restore": []}
        for _ in range(25):
            for edit in samples:
                start = perf_counter()
                if edit == "remove":
                    rev = attempt.replace_steps(end - 1, end, (), revision=rev)
                else:
                    rev = attempt.replace_steps(
                        end - 1, end - 1, env.proof[-1:], revision=rev
                    )
                result = attempt.check()
                samples[edit].append(1000 * (perf_counter() - start))
                if edit == "remove":
                    if (
                        result.diagnostic is None
                        or result.diagnostic.code != "final_stack_size"
                    ):
                        raise ValueError("damaged proof should fail at end of stack")
                elif result.status != "accepted_locally":
                    raise ValueError("repaired proof should pass")
                counts[edit].append(result.checked_steps)
        attempt.commit(revision=rev)
        if session.proof_tokens != env.proof:
            raise ValueError("committed repair differs from the dual-verified original")
        metrics[mode] = {
            edit: {
                "n": len(values),
                "p50_ms": median(values),
                "p95_ms": sorted(values)[math.ceil(0.95 * len(values)) - 1],
                "first_checked_steps": counts[edit][0],
                "median_checked_steps": median(counts[edit]),
            }
            for edit, values in samples.items()
        }
    return metrics
