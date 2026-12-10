"""Compare restarting and resuming a candidate after one bounded check."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from typing import Literal

from candidates import Edit
from queue_latency import load_trace
from skfd.proof.session import Attempt, Diagnostic, ProofStepLimit

Mode = Literal["unlimited", "restart", "resume"]


@dataclass(frozen=True)
class Trial:
    exhausted: int
    initial_steps: int
    recovery_steps: int
    feedback: list[tuple[str, str, Diagnostic | None]]


def edited_child(parent: Attempt, edit: Edit) -> Attempt:
    child = parent.fork(revision=0)
    child.replace_steps(edit.start, edit.stop, edit.replacement, revision=0)
    return child


def run(parent: Attempt, edits: Sequence[Edit], mode: Mode, budget: int) -> Trial:
    exhausted = initial = recovery = 0
    feedback: list[tuple[str, str, Diagnostic | None]] = []
    for edit in edits:
        child = edited_child(parent, edit)
        try:
            try:
                result = child.check(
                    max_checked_steps=None if mode == "unlimited" else budget
                )
                initial += result.checked_steps
            except ProofStepLimit as limit:
                initial += limit.checked_steps
                exhausted += 1
                if mode == "restart":
                    child.rollback()
                    child = edited_child(parent, edit)
                result = child.check()
                recovery += result.checked_steps
            if result.status != ("accepted_locally" if edit.accepted else "rejected"):
                raise ValueError(f"unexpected verdict for {edit.name}")
            feedback.append((edit.name, result.status, result.diagnostic))
        finally:
            child.rollback()
    return Trial(exhausted, initial, recovery, feedback)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("digest")
    parser.add_argument("target")
    parser.add_argument("--budget", type=int, default=256)
    parser.add_argument("--rounds", type=int, default=6)
    args = parser.parse_args()
    if args.budget < 0 or args.rounds < 1:
        parser.error("expected nonnegative budget and positive rounds")
    parent, edits = load_trace(args.artifact, args.digest, args.target)
    modes: tuple[Mode, ...] = ("unlimited", "restart", "resume")
    times: dict[Mode, list[float]] = {mode: [] for mode in modes}
    trials: dict[Mode, Trial] = {}
    for i in range(args.rounds):
        offset = i % len(modes)
        for mode in modes[offset:] + modes[:offset]:
            start = perf_counter_ns()
            trial = run(parent, edits, mode, args.budget)
            times[mode].append((perf_counter_ns() - start) / 1e6)
            if trial.feedback != trials.get("unlimited", trial).feedback:
                raise ValueError(f"{mode} changed ordered verdicts or diagnostics")
            if trials.setdefault(mode, trial) != trial:
                raise ValueError(f"{mode} produced inconsistent step counts")
    encoded = json.dumps(
        asdict(trials["unlimited"])["feedback"], sort_keys=True, separators=(",", ":")
    ).encode()
    print(
        json.dumps(
            {
                "artifact_sha256": args.digest,
                "target": args.target,
                "budget": args.budget,
                "candidates": len(edits),
                "rounds": args.rounds,
                "feedback_sha256": hashlib.sha256(encoded).hexdigest(),
                "modes": {
                    mode: {
                        "exhausted": t.exhausted,
                        "initial_steps": t.initial_steps,
                        "recovery_steps": t.recovery_steps,
                        "total_steps": t.initial_steps + t.recovery_steps,
                        "median_batch_ms": median(times[mode]),
                    }
                    for mode, t in trials.items()
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
