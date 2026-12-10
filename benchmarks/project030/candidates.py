"""Distinct, reproducible edits of the Project 030 long-proof control."""

from __future__ import annotations

import hashlib
import math
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from typing import TypedDict

from skfd.proof.session import ProofSession
from skfd.proof.slice import TheoremSlice


@dataclass(frozen=True)
class Edit:
    name: str
    start: int
    stop: int
    replacement: tuple[str, ...]
    accepted: bool


def changed_span(old: tuple[str, ...], new: tuple[str, ...]) -> tuple[int, int]:
    """Return common prefix length and the larger trimmed replacement width."""
    limit = min(len(old), len(new))
    prefix = 0
    while prefix < limit and old[prefix] == new[prefix]:
        prefix += 1
    suffix = 0
    while suffix < limit - prefix and old[-1 - suffix] == new[-1 - suffix]:
        suffix += 1
    return prefix, max(len(old), len(new)) - prefix - suffix


def replay_work(first_difference: int, reused: int, checked: int) -> tuple[int, int]:
    """Split executed instructions at the first changed RPN offset."""
    prefix = first_difference - reused
    if not 0 <= prefix <= checked:
        raise ValueError("first difference outside checked RPN interval")
    return prefix, checked - prefix


def workload(env: TheoremSlice, data: bytes) -> list[Edit]:
    proof = env.proof
    edits = []
    # Perturb an operand near the center of each equal-width bin.
    for bin_id in range(25):
        midpoint = (2 * bin_id + 1) * len(proof) // 50
        pos = proof.index("wph", midpoint)
        edits.append(Edit(f"operand-{pos}", pos, pos + 1, ("wps",), False))

    # Expand a real helper by substituting its caller's argument subproofs
    # for the helper's mandatory hypotheses, preserving its result.
    bodies = {
        label: TheoremSlice.from_verified(data, label, verified_sha256=env.digest).proof
        for label in ("mp2", "mp2b")
    }
    starts: list[int] = []
    for i, label in enumerate(proof):
        contract = env.imports.get(label)
        arity = len(contract.hypotheses) if contract else 0
        args = starts[len(starts) - arity :]
        if label in bodies and contract is not None:
            ends = [*args[1:], i]
            arguments = {
                hyp.label: proof[a:b]
                for hyp, a, b in zip(contract.hypotheses, args, ends, strict=True)
            }
            expanded = tuple(
                t for op in bodies[label] for t in arguments.get(op, (op,))
            )
            edits.append(Edit(f"expand-{label}-{i}", args[0], i + 1, expanded, True))
        if arity:
            del starts[-arity:]
        starts.append(args[0] if arity else i)

    if len(edits) != 32 or len(starts) != 1:
        raise ValueError("control workload changed")
    return edits


class CandidateReport(TypedDict):
    corpus_sha256: str
    modes: dict[str, object]
    cases: list[dict[str, object]]
    verdicts: dict[str, str]


def compare_candidates(
    data: bytes,
    digest: str,
    target: str,
    proof_span: tuple[int, int],
    knife: Path,
    directory: Path,
) -> CandidateReport:
    env = TheoremSlice.from_verified(data, target, verified_sha256=digest)
    edits = workload(env, data)
    a, b = proof_span  # The pinned control is ASCII.
    if tuple(data[a:b].decode("ascii").split()) != env.proof:
        raise ValueError("wrong full-artifact replacement span")
    fingerprints: set[str] = set()
    records: list[dict[str, object]] = []
    artifact = directory / "candidate.mm"
    spans = []
    for edit in edits:
        proof = env.proof[: edit.start] + edit.replacement + env.proof[edit.stop :]
        encoded = " ".join(proof).encode("ascii")
        key = hashlib.sha256(encoded).hexdigest()
        if key in fingerprints or proof == env.proof:
            raise ValueError(f"duplicate candidate: {edit.name}")
        fingerprints.add(key)
        artifact.write_bytes(data[:a] + encoded + data[b:])
        for command in (
            [str(knife), "--verify"],
            [sys.executable, "-m", "skfd.verifier.mmverify"],
        ):
            r = subprocess.run(
                [*command, str(artifact)], capture_output=True, text=True, timeout=120
            )
            if (
                r.returncode < 0
                or (r.returncode == 0) != edit.accepted
                or (not edit.accepted and target not in r.stdout + r.stderr)
            ):
                raise ValueError(
                    f"{edit.name} differential failure: {command}: {(r.stdout+r.stderr)[-1500:]}"
                )
        first, width = changed_span(env.proof, proof)
        spans.append((first, width))
        records.append(
            {
                "name": edit.name,
                "sha256": key,
                "first_difference": first,
                "edited_steps": width,
            }
        )

    # Pin candidate content and execution order independently of timing.
    corpus_digest = hashlib.sha256(
        b"".join(bytes.fromhex(str(case["sha256"])) for case in records)
    ).hexdigest()
    if (
        corpus_digest
        != "b8a46de65c70baae8f882ef8aa7cb1ab583339e223d944c48616cfee6a87b644"
    ):
        raise ValueError("candidate corpus digest changed")
    metrics: dict[str, object] = {}
    reference = []
    for mode in ("B", "C"):
        start = perf_counter_ns()
        parent = ProofSession(env).start_attempt(reuse_prefix=mode == "C")
        if parent.check().status != "accepted_locally":
            raise ValueError("original proof rejected")
        setup_ms = (perf_counter_ns() - start) / 1e6
        times = []
        results = []
        checked_steps = []
        prefix_steps = []
        batch_start = perf_counter_ns()
        for idx, edit in enumerate(edits):
            start = perf_counter_ns()
            child = parent.fork(revision=0)
            child.replace_steps(edit.start, edit.stop, edit.replacement, revision=0)
            result = child.check()
            child.rollback()
            times.append((perf_counter_ns() - start) / 1e6)
            if result.status != ("accepted_locally" if edit.accepted else "rejected"):
                raise ValueError(f"{mode} disagrees with full verifiers on {edit.name}")
            results.append((result.status, result.diagnostic))
            checked_steps.append(result.checked_steps)
            first, width = spans[idx]
            prefix, tail = replay_work(first, result.reused_steps, result.checked_steps)
            prefix_steps.append(prefix)
            records[idx][mode] = {
                "replayed_prefix_steps": prefix,
                "checked_from_edit": tail,
                "ms": times[-1],
                "reused": result.reused_steps,
                "checked": result.checked_steps,
                "checked_per_edited_step": result.checked_steps / width,
                "error": result.diagnostic.code if result.diagnostic else None,
                "offset": result.diagnostic.offset if result.diagnostic else None,
            }
        batch_seconds = (perf_counter_ns() - batch_start) / 1e9
        if mode == "B":
            reference = results
        elif results != reference:
            raise ValueError("first local diagnostics differ between B and C")
        work = {}
        for group, indices in {
            "all": list(range(len(edits))),
            "operand": [
                i for i, edit in enumerate(edits) if edit.name.startswith("operand-")
            ],
            "inline": [
                i for i, edit in enumerate(edits) if edit.name.startswith("expand-")
            ],
        }.items():
            edited = sum(spans[i][1] for i in indices)
            checked = sum(checked_steps[i] for i in indices)
            prefix = sum(prefix_steps[i] for i in indices)
            work[group] = {
                "replayed_prefix_steps": prefix,
                "checked_from_edit": checked - prefix,
                "candidates": len(indices),
                "edited_steps": edited,
                "checked_steps": checked,
                "checked_per_edited_step": checked / edited,
            }
        metrics[mode] = {
            "recheck_work": work,
            "seed_check_ms": setup_ms,
            "distinct_per_second": len(times) / batch_seconds,
            "p50_ms": median(times),
            "p95_ms": sorted(times)[math.ceil(0.95 * len(times)) - 1],
            "outcomes": dict(Counter(status for status, _ in results)),
        }
    return {
        "corpus_sha256": corpus_digest,
        "modes": metrics,
        "cases": records,
        "verdicts": {
            edit.name: status
            for edit, (status, _) in zip(edits, reference, strict=True)
        },
    }
