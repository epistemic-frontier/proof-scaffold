"""R22 Linux cross-process controls using the Project 030 session and image APIs."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from . import backend, capture
from .image import NAME, Handle, Reader, attach, publish
from skfd.interop.mm import IncludeGraph, iter_statements
from skfd.proof.agent_handoff import Handoff
from skfd.proof.agent_handoff import publish as integrate

EXAMPLE = Path(__file__).resolve().parents[3] / "examples" / "agent_team"


def _memory() -> tuple[int, int]:
    """Only this worker's source memfd. Exclude the interpreter and proof images."""
    active = False
    values: dict[str, int] = {}
    with Path("/proc/self/smaps").open() as stream:
        for line in stream:
            key = line.split()[0]
            if "-" in key:
                active = f"/memfd:{NAME} " in line
            elif active and key in {"Pss:", "Private_Clean:", "Private_Dirty:"}:
                values[key] = values.get(key, 0) + int(line.split()[1])
    return values["Pss:"], values["Private_Clean:"] + values["Private_Dirty:"]


def _candidate(reader: Reader, target: str, seed: tuple[int, str]) -> dict[str, str]:
    # from_inputs currently requires a bytes object for the small, normal artifact.
    # Large source readers below do not materialize the entire mapping.
    task = json.loads((EXAMPLE / "task.json").read_bytes())
    handoff = Handoff.from_inputs(
        task,
        base=reader.read(0),
        axioms=(EXAMPLE / task["approved_axioms"]).read_bytes(),
        exports=(EXAMPLE / task["expected_exports"]).read_bytes(),
    )
    if target not in handoff.order:
        raise ValueError("unassigned target")
    found = 0
    for index in range(reader.count):
        row = reader.row(index)
        if (
            row.label_end
            and reader.read(row.file, row.start, row.label_end) == target.encode()
        ):
            if reader.read(row.file, row.opcode, row.opcode + 2) != b"$p":
                raise ValueError("wrong statement kind")
            found += 1
    if found != 1:
        raise ValueError("missing or duplicate target")
    payload = (EXAMPLE / "replay" / "responses" / f"{target}.json").read_text()
    response = json.loads(payload)
    if response["target"] != target:
        raise ValueError("wrong assignment")
    shared = import_module("benchmarks.project030.native.shared_worker")
    timings = shared.ReplayTimings()
    with shared.shared_replay(
        Path(os.environ["SKFD_RPN_EXPERIMENT"]), {target: seed}, timings=timings
    ):
        packet = handoff.apply(response, commit=False)
    if not timings.kernel_ns:
        raise ValueError("packed replay was bypassed")
    return dict(target=target, packet=packet, payload=payload)


def _sample(reader: Reader) -> str:
    digest = sha256()
    for index in range(0, reader.count, 1 if reader.count < 127 else 127):
        row = reader.row(index)
        digest.update(reader.read(row.file, row.start, row.end))
    return digest.hexdigest()


def _child() -> None:
    job = json.loads(input())
    handle = Handle(**job["source"])
    start = perf_counter()
    with attach(handle, private=job["private"]) as reader:
        elapsed = perf_counter() - start
        os.close(handle.fd)
        result = (
            _candidate(reader, job["target"], tuple(job["seed"]))
            if "target" in job
            else {}
        )
        sample = _sample(reader)
        print(json.dumps(dict(**result, sample=sample, attach_s=elapsed)), flush=True)
        # Keep every VMA alive across both the commit and the group measurement.
        if sys.stdin.readline() == "measure\n":
            if sample != _sample(reader):
                raise ValueError("old reader changed")
            print(json.dumps(_memory() if "target" not in job else (0, 0)), flush=True)
            sys.stdin.readline()


@dataclass(frozen=True)
class Job:
    target: str
    seed: tuple[int, str]


@dataclass(frozen=True)
class Reply:
    sample: str
    attach_s: float
    target: str = ""
    packet: str = ""
    payload: str = ""


def _receive(proc: subprocess.Popen[str]) -> str:
    assert proc.stdout
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError("worker exited before the barrier")
    return line


@contextmanager
def _group(
    image: Handle,
    jobs: list[Job | None],
    *,
    private: bool = False,
) -> Iterator[tuple[list[Reply], list[subprocess.Popen[str]]]]:
    processes: list[subprocess.Popen[str]] = []
    with ExitStack() as stack:
        for job in jobs:
            fds = (image.fd, job.seed[0]) if job else (image.fd,)
            proc = stack.enter_context(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "benchmarks.project033.mm_frontend.workers",
                        "--child",
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    text=True,
                    pass_fds=fds,
                    cwd=EXAMPLE.parents[1],
                )
            )
            assert proc.stdin
            print(
                json.dumps(
                    dict(
                        **(asdict(job) if job else {}),
                        source=asdict(image),
                        private=private,
                    )
                ),
                file=proc.stdin,
                flush=True,
            )
            processes.append(proc)
        results = [Reply(**json.loads(_receive(p))) for p in processes]
        if len({r.sample for r in results}) != 1:
            raise ValueError("different source views")
        yield results, processes
    if any(p.returncode for p in processes):
        raise RuntimeError("worker failure")


def _measure(processes: list[subprocess.Popen[str]]) -> dict[str, int]:
    for proc in processes:
        assert proc.stdin
        print("measure", file=proc.stdin, flush=True)
    snapshots: list[tuple[int, int]] = [json.loads(_receive(p)) for p in processes]
    return dict(
        pss_kib=sum(s[0] for s in snapshots), uss_kib=sum(s[1] for s in snapshots)
    )


def team() -> dict[str, object]:
    engine = backend()
    plan, result = capture(engine, EXAMPLE, EXAMPLE / "diamond.source", audit=False)
    handoff = Handoff.load(EXAMPLE / "task.json")
    sessions = {t: handoff.workspace.session(t) for t in handoff.order}
    sibling = sessions[handoff.order[0]].start_attempt()
    if sibling.check().status != "accepted_locally":
        raise ValueError("failed to check competing seed")
    shared = import_module("benchmarks.project030.native.shared_worker")
    with ExitStack() as stack, TemporaryDirectory() as tmp:
        image = stack.enter_context(publish(engine, plan, result[1][1]))
        seeds = {
            t: stack.enter_context(shared.checkpoint_image(s))
            for t, s in sessions.items()
        }
        # A second reader of the same target shares its proof checkpoint image.
        jobs: list[Job | None] = [
            Job(t, seeds[t]) for t in (*handoff.order, handoff.order[0])
        ]
        with _group(image, jobs) as (results, workers):
            if [r.target for r in results] != [*handoff.order, handoff.order[0]]:
                raise ValueError("worker returned another target")
            if results[0].packet != results[-1].packet:
                raise ValueError("sibling observed a different packet")
            out = Path(tmp) / "accepted"
            # Reverse arrival order. Only the host may integrate and verify.
            integrate(
                handoff,
                Path(os.environ["METAMATH_KNIFE"]),
                out,
                responses=[r.payload.encode() for r in reversed(results[:-1])],
            )
            verification = json.loads((out / "verification.json").read_bytes())
            expected = json.loads(
                (EXAMPLE / "replay" / "verification.json").read_bytes()
            )
            artifact = verification["artifact_sha256"]
            if (
                artifact != expected["artifact_sha256"]
                or artifact != verification["cold_rebuild_sha256"]
            ):
                raise ValueError("verified artifact changed")
            try:
                sibling.commit(revision=0)
            except ValueError as exc:
                if "stale" not in str(exc):
                    raise
            else:
                raise ValueError("a stale attempt committed")
            try:
                handoff.apply(json.loads(results[-1].payload), commit=True)
            except ValueError as exc:
                if "mismatched packet_sha256" not in str(exc):
                    raise
            else:
                raise ValueError("a stale packet committed")
            new, counts = capture(engine, out, out / "artifact.mm", audit=False)
            with publish(engine, new, counts[1][1]) as latest, attach(
                latest
            ) as current:
                if (
                    image.plan == latest.plan
                    or sha256(current.read(0)).hexdigest() != artifact
                ):
                    raise ValueError("wrong revision")
                _measure(workers)
            return dict(
                workers=len(workers),
                commit_order=handoff.order,
                source_plan=image.plan,
                next_plan=latest.plan,
                stale_attempt="rejected",
                stale_packet="rejected",
                packed_checks=len(results),
                old_readers="stable",
                artifact_sha256=artifact,
                verifiers={
                    k: v["returncode"] for k, v in verification["verifiers"].items()
                },
            )


def memory(entry: Path) -> dict[str, object]:
    engine = backend()
    start = perf_counter()
    plan, result = capture(engine, entry.parent, entry, audit=False)
    captured = perf_counter()
    rows = result[1][1]
    with publish(engine, plan, rows) as image:
        built = perf_counter()
        raw = sum(map(len, plan.contents))
        size = os.fstat(image.fd).st_size
        del plan
        # Check all rows independently before measuring with no publisher mapping.
        with attach(image) as reader:
            stream = iter_statements(entry, IncludeGraph(entry.parent))
            for i, (_, line, label, op, _) in zip(range(rows), stream, strict=True):
                row = reader.row(i)
                name = (
                    reader.read(0, row.start, row.label_end) if row.label_end else b""
                )
                code = reader.read(0, row.opcode, row.opcode + 2)
                if (row.file, row.line, name, code) != (
                    0,
                    line,
                    label.encode(),
                    op.encode(),
                ):
                    raise ValueError(f"row {i} changed")
        metrics = []
        samples = set()
        for count, private in ((1, False), (3, False), (3, True)):
            with _group(image, [None] * count, private=private) as (
                results,
                procs,
            ):
                samples.add(results[0].sample)
                metrics.append(
                    dict(
                        workers=count,
                        private=private,
                        attach_s=[r.attach_s for r in results],
                        **_measure(procs),
                    )
                )
        if len(samples) != 1:
            raise ValueError("private and shared views differ")
        return dict(
            source_plan=image.plan,
            source_bytes=raw,
            image_bytes=size,
            statements=rows,
            image_sha256=image.digest,
            metrics=metrics,
            capture_s=captured - start,
            publish_s=built - captured,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--memory", type=Path, help="single-file set.mm")
    args = parser.parse_args()
    if args.child:
        _child()
    else:
        print(
            json.dumps(
                memory(args.memory.resolve()) if args.memory else team(), sort_keys=True
            )
        )


if __name__ == "__main__":
    main()
