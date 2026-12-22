"""R25. End-to-end costs of one session, including adapters and checkpoints."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter_ns

from skfd.proof._native_attempt import NativeAttempt, extension
from skfd.proof.session import Attempt, ProofSession, attempt_backend
from skfd.proof.slice import TheoremSlice

from mm_frontend.operations import OperationAttempt


class EagerAttempt(OperationAttempt):
    """Control that converts the entire eligible suffix before checking."""

    def _first_end(self, matches: list[int], end: int) -> int:
        return end


def source(size: int) -> TheoremSlice:
    data = (
        "$c T $. $v x $. fx $f T x $. id $a T x $. alt $a T x $. p $p T x $= fx "
        + "id " * (size - 2)
        + "alt $."
    ).encode()
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "seed.mm"
        file.write_bytes(data)
        for cmd in (
            [sys.executable, "-m", "skfd.verifier.mmverify"],
            [os.environ["METAMATH_KNIFE"], "--verify", "--split"],
        ):
            checked = subprocess.run([*cmd, str(file)], capture_output=True)
            assert checked.returncode == 0 and file.read_bytes() == data, checked
            assert (
                b"0 diagnostics issued" if "--verify" in cmd else b"verifying p"
            ) in checked.stdout + checked.stderr
    return TheoremSlice.from_verified(
        data, "p", verified_sha256=sha256(data).hexdigest()
    )


def trial(
    env: TheoremSlice, cls: type[Attempt], suffix: bool
) -> tuple[str, dict[str, int], dict[str, str], dict[str, int]]:
    proof = sha256()
    elapsed: dict[str, int] = {}
    engines: dict[str, str] = {}
    steps: dict[str, int] = {}
    with attempt_backend(cls):
        start = perf_counter_ns()
        a = ProofSession(env).start_attempt(reuse_suffix=suffix)
        for i in range(19):
            name = ("cold", "first", "undo")[i] if i <= 2 else f"edit{i}"
            if i:
                start = perf_counter_ns()
                a.replace_steps(2, 3, ("alt" if i % 2 else "id",), revision=i - 1)
            r = a.check()
            elapsed[name] = perf_counter_ns() - start
            assert (
                r.status == "accepted_locally"
                and r.reused_steps + r.checked_steps == len(env.proof)
            )
            engines[name] = str(a.last_check_backend)
            steps[name] = r.checked_steps
            proof.update(json.dumps(asdict(r), sort_keys=True).encode())
            proof.update(a.proof_hash.encode())
        assert a._proof == env.proof
    return proof.hexdigest(), elapsed, engines, steps


def measure(size: int, suffix: bool, rounds: int = 15) -> None:
    env = source(size)
    paths = {
        "python": Attempt,
        "installed": NativeAttempt,
        "operations": OperationAttempt,
    }
    if suffix:
        paths["eager"] = EagerAttempt
    results: dict[str, dict[str, list[int]]] = {
        name: defaultdict(list) for name in paths
    }
    actual: dict[str, Counter[str]] = {}
    reference = None
    for r in range(rounds + 1):
        order = list(paths)
        for name in order[r % len(order) :] + order[: r % len(order)]:
            digest, times, backends, checked = trial(env, paths[name], suffix)
            if reference is None:
                reference = (digest, checked)
            assert reference == (digest, checked)
            actual[name] = Counter(backends.values())
            if name in ("operations", "eager"):
                assert actual[name] == {"native": 19}
            if name == "installed":
                assert backends["first"] == "native"
            if r:
                for phase, t in times.items():
                    results[name][
                        "edits" if phase.startswith("edit") else phase
                    ].append(t)
    assert reference
    print(
        json.dumps(
            dict(
                size=size,
                suffix=suffix,
                rounds=rounds,
                trace=reference[0],
                checked=reference[1],
                engines=actual,
                median_us={
                    name: {
                        phase: round(median(times) / 1000, 2)
                        for phase, times in series.items()
                    }
                    for name, series in results.items()
                },
            ),
            sort_keys=True,
        ),
        flush=True,
    )


if __name__ == "__main__":
    if not extension():
        raise RuntimeError("install the companion wheel for the three-way comparison")
    for length in (33, 4097):
        for reuse in (False, True):
            measure(length, reuse)
