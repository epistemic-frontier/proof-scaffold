"""Time repeated bounded resumes with the shared RPN cache enabled."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from budget_recovery import run
from candidates import Edit
from queue_latency import load_trace
from skfd.proof.scheduler import CandidateQueue, CandidateStepLimit
from skfd.proof.session import Attempt, Diagnostic, LocalProofCache


def batch(
    parent: Attempt, edits: list[Edit], budget: int
) -> tuple[list[tuple[str, str, Diagnostic | None]], int, int]:
    queue = CandidateQueue(
        parent,
        revision=0,
        max_pending=1,
        max_suspended=1,
        cache_size=0,
        shared_cache=LocalProofCache(len(edits)),
    )
    feedback: list[tuple[str, str, Diagnostic | None]] = []
    checked = resumes = 0
    for edit in edits:
        ticket = queue.submit(
            edit.start, edit.stop, edit.replacement, max_checked_steps=budget
        )
        resume = False
        while True:
            try:
                item = (
                    queue.resume(ticket, max_checked_steps=budget)
                    if resume
                    else queue.run_next()
                )
                if item is None or item.ticket != ticket:
                    raise RuntimeError("missing candidate")
            except CandidateStepLimit as limit:
                if not limit.resumable or limit.ticket != ticket:
                    raise
                checked += limit.checked_steps
                resumes += 1
                resume = True
            else:
                checked += item.result.checked_steps
                feedback.append((edit.name, item.result.status, item.result.diagnostic))
                break
    return feedback, checked, resumes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("digest")
    parser.add_argument("target")
    parser.add_argument("--budget", type=int, default=64)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if min(args.budget, args.rounds) < 1:
        parser.error("budget and rounds must be positive")
    parent, edits = load_trace(args.artifact, args.digest, args.target)
    control = run(parent, edits, "unlimited", args.budget)
    times = []
    for i in range(args.rounds + 1):
        start = perf_counter_ns()
        feedback, checked, resumes = batch(parent, edits, args.budget)
        elapsed = (perf_counter_ns() - start) / 1e6
        if feedback != control.feedback or checked != control.initial_steps:
            raise ValueError("bounded recovery differs from unlimited control")
        if i:
            times.append(elapsed)
    print(
        json.dumps(
            {
                "budget": args.budget,
                "rounds": args.rounds,
                "checked_steps": checked,
                "resumes": resumes,
                "median_batch_ms": median(times),
            }
        )
    )


if __name__ == "__main__":
    main()
