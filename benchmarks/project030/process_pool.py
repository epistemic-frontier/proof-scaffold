"""Spawned-worker experiment on verified artifacts; no worker can commit an edit."""

from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path
from statistics import median
from threading import Barrier
from time import perf_counter

from candidates import Edit, workload
from scheduled import memory_kib
from skfd.proof.session import Attempt, LocalResult, ProofSession
from skfd.proof.slice import TheoremSlice

_parent: Attempt | None = None
_gate: Barrier | None = None


def seed(artifact: Path, digest: str, target: str) -> Attempt:
    env = TheoremSlice.from_verified(
        artifact.read_bytes(), target, verified_sha256=digest
    )
    parent = ProofSession(env).start_attempt()
    if parent.check().status != "accepted_locally":
        raise ValueError("seed proof rejected")
    return parent


def initialize(artifact: Path, digest: str, target: str, gate: Barrier) -> None:
    global _parent, _gate
    _parent = seed(artifact, digest, target)
    _gate = gate


def ready() -> int:
    # Each task occupies a worker until every worker has a seeded environment.
    if _gate is None:
        raise RuntimeError("missing startup barrier")
    _gate.wait(timeout=45)
    return os.getpid()


def check(
    parent: Attempt, start: int, stop: int, replacement: tuple[str, ...]
) -> LocalResult:
    child = parent.fork(revision=0)
    try:
        child.replace_steps(start, stop, replacement, revision=0)
        return child.check()
    finally:
        child.rollback()


def dispatch(start: int, stop: int, replacement: tuple[str, ...]) -> LocalResult:
    if _parent is None:
        raise RuntimeError("unseeded worker")
    return check(_parent, start, stop, replacement)


def profile(
    artifact: Path,
    digest: str,
    target: str,
    edits: list[Edit],
    workers: int,
    batches: int = 6,
) -> dict[str, object]:
    if not edits or workers < 0 or batches < 1:
        raise ValueError(
            "expected a nonempty workload, nonnegative workers and positive batches"
        )
    order = list(range(len(edits)))
    elapsed = []
    first_feedback = []
    full_receipt = ""
    out_of_order = 0
    verdicts = {}
    with ExitStack() as stack:
        start = perf_counter()
        pool = None
        parent = None
        pids = {os.getpid()}
        if workers:
            ctx = mp.get_context("spawn")
            pool = stack.enter_context(
                ProcessPoolExecutor(
                    workers,
                    mp_context=ctx,
                    initializer=initialize,
                    initargs=(artifact, digest, target, ctx.Barrier(workers)),
                )
            )
            startup = [pool.submit(ready) for _ in range(workers)]
            pids.update(task.result(timeout=60) for task in startup)
            if len(pids) != workers + 1:
                raise RuntimeError("incomplete worker startup")
        else:
            parent = seed(artifact, digest, target)
        startup_seconds = perf_counter() - start

        for _ in range(batches):
            start = perf_counter()
            received = {}
            if pool is not None:
                pending = {
                    pool.submit(
                        dispatch, edits[i].start, edits[i].stop, edits[i].replacement
                    ): i
                    for i in order
                }
                for future in as_completed(pending, timeout=90):
                    received[pending[future]] = future.result()
                    if len(received) == 1:
                        first_feedback.append(perf_counter() - start)
            else:
                assert parent is not None
                for i in order:
                    e = edits[i]
                    received[i] = check(parent, e.start, e.stop, e.replacement)
                    if len(received) == 1:
                        first_feedback.append(perf_counter() - start)
            ordered = [received[i] for i in range(len(edits))]
            elapsed.append(perf_counter() - start)
            out_of_order += list(received) != order
            verdicts = {
                edit.name: result.status
                for edit, result in zip(edits, ordered, strict=True)
            }
            encoded = json.dumps(
                [asdict(r) for r in ordered], sort_keys=True, separators=(",", ":")
            )
            receipt = hashlib.sha256(encoded.encode()).hexdigest()
            if full_receipt and receipt != full_receipt:
                raise ValueError("local receipt changed with submission order")
            full_receipt = receipt
            order.reverse()
        # Sample simultaneous live roles while the pool is quiescent.
        samples = [memory_kib(pid) for pid in pids]
        total = None
        if all(sample is not None for sample in samples):
            total = {
                key: sum(s[key] for s in samples if s is not None)
                for key in ("pss", "private")
            }
        return {
            "workers": workers,
            "start_method": "spawn" if workers else "inline",
            "startup_ms": 1000 * startup_seconds,
            "first_batch_with_startup_ms": 1000 * (startup_seconds + elapsed[0]),
            "median_first_feedback_ms": 1000 * median(first_feedback),
            "batch_ms": [1000 * t for t in elapsed],
            "median_batch_ms": 1000 * median(elapsed),
            "candidates_per_second": len(edits) * len(elapsed) / sum(elapsed),
            "completion_reordered_batches": out_of_order,
            "resident_kib": total,
            "receipt_sha256": full_receipt,
            "verdicts": verdicts,
        }


def compare_pool(
    artifact: Path, digest: str, target: str, expected: dict[str, str]
) -> list[dict[str, object]]:
    reports: list[dict[str, object]] = []
    for workers in (0, 1, 2, 4):
        raw = subprocess.check_output(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                str(artifact),
                digest,
                target,
                str(workers),
            ],
            text=True,
            timeout=150,
        )
        report = json.loads(raw)
        if report.pop("verdicts") != expected or (
            reports and report["receipt_sha256"] != reports[0]["receipt_sha256"]
        ):
            raise ValueError(f"differential disagreement with {workers} workers")
        reports.append(report)
    return reports


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("digest")
    parser.add_argument("target")
    parser.add_argument("workers", type=int)
    args = parser.parse_args()
    data = args.artifact.read_bytes()
    edits = workload(
        TheoremSlice.from_verified(data, args.target, verified_sha256=args.digest), data
    )
    del data
    print(
        json.dumps(
            profile(args.artifact, args.digest, args.target, edits, args.workers)
        )
    )
