"""Profile or time serial prefix replay on the pinned distinct-candidate trace."""

from __future__ import annotations

import argparse
import cProfile
import hashlib
import json
import pstats
from dataclasses import asdict
from pathlib import Path
from statistics import median
from time import perf_counter

from baseline import DIGEST, TARGET
from candidates import Edit, workload
from skfd.proof.session import Attempt, LocalResult, ProofSession
from skfd.proof.slice import TheoremSlice


def batch(parent: Attempt, edits: list[Edit]) -> list[LocalResult]:
    feedback = []
    for edit in edits:
        child = parent.fork(revision=0)
        try:
            child.replace_steps(edit.start, edit.stop, edit.replacement, revision=0)
            feedback.append(child.check())
        finally:
            child.rollback()
    return feedback


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument(
        "--profile",
        action="store_true",
        help="collect Python function times for one warm batch",
    )
    args = parser.parse_args()
    data = args.artifact.read_bytes()
    env = TheoremSlice.from_verified(data, TARGET, verified_sha256=DIGEST)
    edits = workload(env, data)
    parent = ProofSession(env).start_attempt()
    if parent.check().status != "accepted_locally":
        raise ValueError("failed to seed original")
    control = batch(parent, edits)
    for edit, r in zip(edits, control, strict=True):
        if r.status != ("accepted_locally" if edit.accepted else "rejected"):
            raise ValueError(f"unexpected verdict for {edit.name}")
    encoded = json.dumps(
        [asdict(r) for r in control], sort_keys=True, separators=(",", ":")
    ).encode()
    receipt = hashlib.sha256(encoded).hexdigest()
    # Pin the complete serial feedback from the pre-optimization control.
    if receipt != "2c038d0a31dd3c518db5de03e715a3478f5a92663a781c15139dbffa3fbc1e9a":
        raise ValueError("feedback differs from the pinned serial control")
    if args.profile:
        profiler = cProfile.Profile()
        result = profiler.runcall(batch, parent, edits)
        if result != control:
            raise ValueError("profiled replay differs")
        pstats.Stats(profiler).strip_dirs().sort_stats("cumulative").print_stats(20)
        return
    timings = []
    for _ in range(8):
        start = perf_counter()
        result = batch(parent, edits)
        timings.append(1000 * (perf_counter() - start))
        if result != control:
            raise ValueError("timed replay differs")
    print(
        json.dumps(
            {
                "batch_ms": timings,
                "median_batch_ms": median(timings),
                "candidates_per_second": 1000
                * len(edits)
                * len(timings)
                / sum(timings),
                "receipt_sha256": receipt,
                "checked_steps": sum(r.checked_steps for r in control),
            }
        )
    )


if __name__ == "__main__":
    main()
