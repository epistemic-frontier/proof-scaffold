"""Measure submission-to-feedback latency for distinct candidates under bounded load."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from candidates import Edit, workload
from skfd.proof.scheduler import CandidateQueue
from skfd.proof.session import Attempt, LocalProofCache, ProofSession
from skfd.proof.slice import TheoremSlice


@dataclass(frozen=True)
class Sample:
    submitted_ns: int
    dispatch_ns: int
    delivered_ns: int
    shared_hit: bool
    checked_steps: int
    feedback: tuple[str, str, object]


def run_window(
    parent: Attempt,
    edits: Sequence[Edit],
    window: int,
    shared: LocalProofCache | None = None,
    *,
    clock: Callable[[], int] = perf_counter_ns,
) -> list[Sample]:
    if not 1 <= window <= len(edits):
        raise ValueError("window must be between one and the number of candidates")
    queue = CandidateQueue(
        parent, revision=0, max_pending=window, cache_size=0, shared_cache=shared
    )
    submitted: dict[int, tuple[Edit, int]] = {}
    samples: list[Sample] = []
    cursor = 0
    while len(samples) < len(edits):
        while cursor < len(edits) and len(submitted) < window:
            edit = edits[cursor]
            start = clock()
            ticket = queue.submit(edit.start, edit.stop, edit.replacement)
            submitted[ticket] = edit, start
            cursor += 1
        dispatch = clock()
        item = queue.run_next()
        delivered = clock()
        if item is None:
            raise RuntimeError("pending candidate was not delivered")
        edit, start = submitted.pop(item.ticket)
        result = item.result
        if result.status != ("accepted_locally" if edit.accepted else "rejected"):
            raise ValueError(f"unexpected verdict for {edit.name}")
        samples.append(
            Sample(
                start,
                dispatch,
                delivered,
                item.shared_cache_hit,
                result.checked_steps,
                (
                    edit.name,
                    result.status,
                    asdict(result.diagnostic) if result.diagnostic else None,
                ),
            )
        )
    return samples


def load_trace(path: Path, digest: str, target: str) -> tuple[Attempt, list[Edit]]:
    data = path.read_bytes()
    env = TheoremSlice.from_verified(data, target, verified_sha256=digest)
    parent = ProofSession(env).start_attempt()
    if parent.check().status != "accepted_locally":
        raise ValueError("original proof failed")
    return parent, workload(env, data)


def distribution(values_ns: list[int]) -> dict[str, float]:
    values = sorted(values_ns)
    return {
        "p50_ms": median(values) / 1e6,
        "p95_ms": values[math.ceil(len(values) * 0.95) - 1] / 1e6,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("digest")
    parser.add_argument("target")
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument(
        "--prime-from", nargs=2, metavar=("NORMAL_MM", "VERIFIED_SHA256")
    )
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    parent, edits = load_trace(args.artifact, args.digest, args.target)
    prime = (
        load_trace(Path(args.prime_from[0]), args.prime_from[1], args.target)
        if args.prime_from
        else None
    )
    windows = (1, len(edits))
    collected: dict[int, list[Sample]] = {w: [] for w in windows}
    reference = None
    for i in range(args.rounds):
        for window in windows if i % 2 == 0 else reversed(windows):
            shared = None
            if prime:
                shared = LocalProofCache(len(edits))
                run_window(*prime, 1, shared)
            samples = run_window(parent, edits, window, shared)
            feedback = [s.feedback for s in samples]
            if reference is not None and feedback != reference:
                raise ValueError("window or round changed ordered feedback")
            reference = feedback
            collected[window].extend(samples)
    reports = []
    for window, samples in collected.items():
        reports.append(
            {
                "window": window,
                "delivered": len(samples),
                "submission_to_feedback": distribution(
                    [s.delivered_ns - s.submitted_ns for s in samples]
                ),
                "submission_to_dispatch": distribution(
                    [s.dispatch_ns - s.submitted_ns for s in samples]
                ),
                "dispatch": distribution(
                    [s.delivered_ns - s.dispatch_ns for s in samples]
                ),
                "shared_hits": sum(s.shared_hit for s in samples),
                "checked_steps": sum(s.checked_steps for s in samples),
            }
        )
    encoded = json.dumps(reference, separators=(",", ":"), sort_keys=True).encode()
    print(
        json.dumps(
            {
                "artifact_sha256": args.digest,
                "target": args.target,
                "rounds": args.rounds,
                "priming_sha256": args.prime_from[1] if prime else None,
                "feedback_sha256": hashlib.sha256(encoded).hexdigest(),
                "windows": reports,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
