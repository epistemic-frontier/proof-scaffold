"""R23. Measure existing ProofSession objects against one sealed unit image."""

from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
import tracemalloc
from contextlib import ExitStack, closing
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from skfd.proof.session import ProofSession
from skfd.proof.slice import TheoremSlice

from . import backend, capture
from .unit_image import Reader
from .unit_store import NAME, Handle, Store, View, attach

N = 256
ROOT = Path(__file__).resolve().parents[3]


def _targets(reader: Reader) -> list[str]:
    # Include the edited lemma, its caller and a small early theorem. Sample
    # the rest at even statement intervals through the database.
    labels = ["f1resrcmplf1dlem", "f1resrcmplf1d", "idi"]
    for j in range(1, N - 2):
        for i in range(j * reader.rows // (N - 2), reader.rows):
            row = reader.row(i)
            if row.op == 8 and (name := reader.name(row.label)) not in labels:
                labels.append(name)
                break
    if len(labels) != N:
        raise ValueError("too few distinct targets")
    return labels


def _identity(env: TheoremSlice) -> tuple[str, str, str]:
    return env.anchors.statement_hash, env.anchors.contract_digest, env.environment_hash


def _memory() -> tuple[int, int]:
    # Exclude the image from process-private increments. Count it separately.
    in_image = False
    private = pss = 0
    with Path("/proc/self/smaps").open() as stream:
        for line in stream:
            key = line.split()[0]
            if "-" in key:
                in_image = f"/memfd:{NAME} " in line
            elif in_image and key == "Pss:":
                pss += int(line.split()[1])
            elif not in_image and key in ("Private_Dirty:", "Private_Clean:"):
                private += int(line.split()[1])
    return private, pss


def _run(
    live: list[object],
    view: View,
    targets: list[str],
    pin: str,
    independent: bool,
    trace: bool,
) -> dict[str, object]:
    factory = view.sessions(pin)
    saved: list[ProofSession] = []
    stamps: list[int] = []
    durations: list[float] = []

    def open_session(label: str) -> ProofSession:
        owner = view.sessions(pin) if independent else factory
        return owner.open(label)

    def mark() -> None:
        gc.collect()
        stamps.append(
            tracemalloc.get_traced_memory()[0] if trace else _memory()[0] * 1024
        )

    if trace:
        tracemalloc.start()
    mark()
    start = perf_counter()
    first = open_session(targets[0])
    durations.append(perf_counter() - start)
    mark()
    start = perf_counter()
    saved.extend(open_session(targets[0]) for _ in range(N))
    durations.append((perf_counter() - start) / N)
    mark()
    parent = first.start_attempt()
    start = perf_counter()
    forks = [parent.fork(revision=0) for _ in range(N)]
    durations.append((perf_counter() - start) / N)
    mark()
    start = perf_counter()
    others = [open_session(label) for label in targets[1:]]
    durations.append((perf_counter() - start) / len(others))
    mark()
    if trace:
        tracemalloc.stop()
    if any((s.environment is first.environment) == independent for s in saved):
        raise ValueError("incorrect sharing control")
    if len({id(a) for a in forks}) != N:
        raise ValueError("aliased attempts")
    live.extend((factory, first, saved, parent, forks, others))
    actual = {s.environment.target: _identity(s.environment) for s in [first, *others]}
    if json.loads(input()) != json.loads(json.dumps(actual)):
        raise ValueError("session differs from the Python scanner")
    return dict(
        independent=independent,
        trace=trace,
        retained_bytes=[
            (end - begin) / count
            for begin, end, count in zip(
                stamps[:-1], stamps[1:], (1, N, N, N - 1), strict=True
            )
        ],
        seconds=durations,
        private_bytes=stamps if not trace else None,
    )


def _child() -> None:
    spec = json.loads(input())
    handle = Handle(**spec["handle"])
    with attach(handle) as view:
        os.close(handle.fd)
        live: list[object] = []
        report = _run(
            live, view, spec["targets"], spec["pin"], spec["independent"], spec["trace"]
        )
        print(json.dumps(report), flush=True)
        if sys.stdin.readline() == "measure\n":
            print(json.dumps(_memory()), flush=True)
            sys.stdin.readline()


def _receive(p: subprocess.Popen[str]) -> str:
    assert p.stdout
    line = p.stdout.readline()
    if not line:
        raise RuntimeError("reader failed before barrier")
    return line


def _group(
    handle: Handle,
    reference: dict[str, tuple[str, str, str]],
    pin: str,
    independent: bool,
    trace: bool,
) -> dict[str, object]:
    children: list[subprocess.Popen[str]] = []
    with ExitStack() as stack:
        for _ in range(1 if trace else 3):
            child = stack.enter_context(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "benchmarks.project033.mm_frontend.unit_workers",
                        "--child",
                    ],
                    cwd=ROOT,
                    pass_fds=(handle.fd,),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    text=True,
                )
            )
            children.append(child)
            assert child.stdin
            print(
                json.dumps(
                    dict(
                        handle=asdict(handle),
                        targets=list(reference),
                        pin=pin,
                        independent=independent,
                        trace=trace,
                    )
                ),
                file=child.stdin,
                flush=True,
            )
        # Send references only after every child has started. The child reads
        # this input after the final private-memory sample.
        for child in children:
            assert child.stdin
            print(json.dumps(reference), file=child.stdin, flush=True)
        reports = [json.loads(_receive(c)) for c in children]
        for child in children:
            assert child.stdin
            print("measure", file=child.stdin, flush=True)
        memory = [json.loads(_receive(c)) for c in children]
        # Keep the session objects alive until the last reader has sampled.
        for child in children:
            assert child.stdin
            print("stop", file=child.stdin, flush=True)
    if any(c.returncode for c in children):
        raise RuntimeError("reader failed")
    return dict(workers=reports, pss_kib=sum(row[1] for row in memory))


def measure(path: Path, knife: Path) -> None:
    pin = sha256(path.read_bytes()).hexdigest()
    verdict = subprocess.run(
        [knife, "--verify", "--split", path], check=True, capture_output=True
    )
    if b"0 diagnostics issued" not in verdict.stdout + verdict.stderr:
        raise ValueError("no independent verification")
    plan, _ = capture(backend(), path.parent, path, audit=False)
    if sha256(plan.contents[0]).hexdigest() != pin:
        raise ValueError("verified bytes changed")
    with closing(Store()) as store:
        handle = store.publish(plan, expected=0).handle
        with attach(handle) as view:
            targets = _targets(view.reader)
        # Existing authoring scan in one pass. Empty candidate, no additional
        # imports. All active hypotheses, variables and DV pairs still count.
        source = plan.contents[0]
        del plan
        envs = TheoremSlice._scan(
            source, set(targets), pin, None, {}, None, frozenset()
        )
        expected = {env.target: _identity(env) for env in envs}
        del source
        reference = {label: expected[label] for label in targets}
        print(
            json.dumps(
                dict(
                    pin=pin,
                    count=len(reference),
                    image=handle.digest,
                    target_digest=sha256(json.dumps(reference).encode()).hexdigest(),
                )
            ),
            flush=True,
        )
        for trace in (False, True):
            for independent in (True, False):
                print(
                    json.dumps(_group(handle, reference, pin, independent, trace)),
                    flush=True,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("entry", type=Path, nargs="?")
    args = parser.parse_args()
    if args.child:
        _child()
    else:
        measure(args.entry.resolve(), Path(os.environ["METAMATH_KNIFE"]))
