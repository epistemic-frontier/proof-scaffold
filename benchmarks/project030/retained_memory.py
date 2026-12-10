"""Sample memory at bounded windows of suspended candidate checks."""

from __future__ import annotations

import argparse
import gc
import json
import tracemalloc
from collections.abc import Callable, Sequence
from pathlib import Path

from budget_recovery import Trial, edited_child, run
from candidates import Edit
from queue_latency import load_trace
from scheduled import memory_kib
from skfd.proof.session import Attempt, Diagnostic, ProofStepLimit


def measure(
    parent: Attempt,
    edits: Sequence[Edit],
    budget: int,
    window: int,
    sample: Callable[[], int],
) -> tuple[Trial, int, int]:
    if window < 1 or budget < 0:
        raise ValueError("expected a positive window and nonnegative step budget")
    pending: list[tuple[int, Attempt]] = []
    outcomes: dict[int, tuple[str, str, Diagnostic | None]] = {}
    exhausted = initial = recovery = peak_live = 0
    baseline = peak = sample()
    for index, edit in enumerate(edits):
        child = edited_child(parent, edit)
        try:
            result = child.check(max_checked_steps=budget)
        except ProofStepLimit as error:
            initial += error.checked_steps
            exhausted += 1
            pending.append((index, child))
        else:
            initial += result.checked_steps
            outcomes[index] = edit.name, result.status, result.diagnostic
            child.rollback()
        del child
        if len(pending) == window or index + 1 == len(edits):
            peak_live = max(peak_live, len(pending))
            peak = max(peak, sample())
            while pending:
                slot, saved = pending.pop()
                try:
                    result = saved.check()
                    recovery += result.checked_steps
                    outcomes[slot] = edits[slot].name, result.status, result.diagnostic
                finally:
                    saved.rollback()
                del saved
    trial = Trial(
        exhausted, initial, recovery, [outcomes[i] for i in range(len(edits))]
    )
    return trial, peak_live, peak - baseline


def pss_bytes() -> int:
    reading = memory_kib()
    if reading is None:
        raise RuntimeError("PSS sampling requires Linux smaps_rollup")
    return reading["pss"] * 1024


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("digest")
    parser.add_argument("target")
    parser.add_argument("--window", type=int, required=True)
    parser.add_argument("--budget", type=int, default=256)
    parser.add_argument("--metric", choices=("traced", "pss"), required=True)
    args = parser.parse_args()
    parent, edits = load_trace(args.artifact, args.digest, args.target)
    gc.collect()
    if args.metric == "traced":
        tracemalloc.start()
    try:
        trial, live, delta = measure(
            parent,
            edits,
            args.budget,
            args.window,
            (lambda: tracemalloc.get_traced_memory()[0])
            if args.metric == "traced"
            else pss_bytes,
        )
    finally:
        if args.metric == "traced":
            tracemalloc.stop()
    control = run(parent, edits, "unlimited", args.budget)
    steps = trial.initial_steps + trial.recovery_steps
    if trial.feedback != control.feedback or steps != control.initial_steps:
        raise ValueError("window changed proof feedback or total RPN work")
    print(
        json.dumps(
            {
                "artifact_sha256": args.digest,
                "target": args.target,
                "window": args.window,
                "budget": args.budget,
                "candidates": len(edits),
                "exhausted": trial.exhausted,
                "peak_retained_attempts": live,
                "checked_steps": steps,
                "metric": args.metric,
                "max_sampled_increase_bytes": delta,
            }
        )
    )


if __name__ == "__main__":
    main()
