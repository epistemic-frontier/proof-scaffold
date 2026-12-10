"""Check queued candidate feedback and sample process memory in independent workers."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from candidates import workload
from skfd.proof.scheduler import CandidateQueue
from skfd.proof.session import LocalProofCache, ProofSession
from skfd.proof.slice import TheoremSlice


def memory_kib(pid: int | None = None) -> dict[str, int] | None:
    rollup = Path("/proc") / (str(pid) if pid is not None else "self") / "smaps_rollup"
    if not rollup.is_file():
        return None
    fields = {}
    for line in rollup.read_text().splitlines():
        name, _, value = line.partition(":")
        if name in {"Pss", "Private_Clean", "Private_Dirty", "Private_Hugetlb"}:
            fields[name] = int(value.split()[0])
    return {
        "pss": fields["Pss"],
        "private": sum(v for k, v in fields.items() if k.startswith("Private_")),
    }


def worker(
    artifact: Path,
    digest: str,
    target: str,
    capacity: int,
    shared_cache: LocalProofCache | None = None,
) -> dict[str, object]:
    data = artifact.read_bytes()
    env = TheoremSlice.from_verified(data, target, verified_sha256=digest)
    edits = workload(env, data)
    parent = ProofSession(env).start_attempt()
    if parent.check().status != "accepted_locally":
        raise ValueError("failed to seed parent checkpoints")
    queue = CandidateQueue(
        parent,
        revision=0,
        max_pending=100,
        cache_size=capacity,
        shared_cache=shared_cache,
    )
    memory = {"seeded": memory_kib()}
    trace = [idx for i in range(len(edits)) for idx in (i, i)] + list(range(len(edits)))
    tickets = {}
    start = perf_counter()
    for i in trace:
        e = edits[i]
        tickets[queue.submit(e.start, e.stop, e.replacement)] = i
    cancelled = [queue.submit(j, j + 1, ("never-dispatch",)) for j in range(4)]
    if not all(queue.cancel(ticket) for ticket in cancelled):
        raise ValueError("missing cancellation")
    submit_seconds = perf_counter() - start
    memory["queued"] = memory_kib()
    feedback = []
    hits = 0
    shared_hits = 0
    steps = 0
    start = perf_counter()
    while (item := queue.run_next()) is not None:
        idx = tickets.pop(item.ticket)
        r = item.result
        expected = "accepted_locally" if edits[idx].accepted else "rejected"
        if item.parent_revision != 0 or r.status != expected:
            raise ValueError(f"wrong feedback for ticket {item.ticket}")
        feedback.append((idx, r.status, asdict(r.diagnostic) if r.diagnostic else None))
        hits += int(item.cache_hit)
        shared_hits += int(item.shared_cache_hit)
        steps += r.checked_steps
    elapsed = submit_seconds + perf_counter() - start
    memory["drained"] = memory_kib()
    if tickets or [row[0] for row in feedback] != trace:
        raise ValueError("dropped or reordered candidate")
    queue.submit(edits[-1].start, edits[-1].stop, edits[-1].replacement)
    parent.replace_steps(0, 1, (), revision=0)
    try:
        queue.run_next()
    except ValueError as error:
        if "stale" not in str(error):
            raise
    else:
        raise ValueError("stale revision produced feedback")
    # Send compact per-candidate verdicts for comparison with the full verifiers
    # and bind the complete ordered feedback for the no-cache comparison.
    verdicts = {edits[idx].name: status for idx, status, _ in feedback}
    encoded = json.dumps(feedback, sort_keys=True, separators=(",", ":")).encode()
    return {
        "capacity": capacity,
        "delivered": len(feedback),
        "cache_hits": hits,
        "shared_cache_hits": shared_hits,
        "checks": len(feedback) - hits - shared_hits,
        "checked_steps": steps,
        "cancelled": len(cancelled),
        "outcomes": dict(Counter(r[1] for r in feedback)),
        "stale_rejected": True,
        "feedback_per_second": len(feedback) / elapsed,
        "memory_kib": memory,
        "feedback_sha256": hashlib.sha256(encoded).hexdigest(),
        "verdicts": verdicts,
    }


def compare_scheduling(
    artifact: Path, digest: str, target: str, expected: dict[str, str]
) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for capacity, hits in [(0, 0), (8, 32), (32, 64)]:
        raw = subprocess.check_output(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                str(artifact),
                digest,
                target,
                str(capacity),
            ],
            text=True,
            timeout=120,
        )
        report = json.loads(raw)
        if report.pop("verdicts") != expected or report["cache_hits"] != hits:
            raise ValueError(f"scheduler/oracle disagreement at capacity {capacity}")
        if records and report["feedback_sha256"] != records[0]["feedback_sha256"]:
            raise ValueError("cache changed feedback")
        records.append(report)
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("digest")
    parser.add_argument("target")
    parser.add_argument("capacity", type=int)
    parser.add_argument(
        "--prime-from",
        nargs=2,
        metavar=("NORMAL_MM", "VERIFIED_SHA256"),
        help="Seed a 32-entry shared proof cache on another verified snapshot",
    )
    args = parser.parse_args()
    shared = None
    if args.prime_from:
        shared = LocalProofCache(32)
        source, digest = args.prime_from
        worker(Path(source), digest, args.target, 0, shared)

    print(
        json.dumps(
            worker(args.artifact, args.digest, args.target, args.capacity, shared)
        )
    )
