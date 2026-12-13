"""Run concurrent proof authors against verified Project 030 contracts."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from .agent_handoff import Handoff, _read, _sha, _string, _write, publish


@dataclass(frozen=True)
class Assignment:
    target: str
    number: int
    directory: Path
    packet: bytes
    previous: bytes | None
    diagnostic: str | None


@dataclass(frozen=True)
class Reply:
    worker_id: str
    response: bytes


Author = Callable[[Assignment], Awaitable[Reply]]


async def host(job: Assignment) -> Reply:
    """The host atomically places worker.id after its worker closes response.json."""
    receipt = job.directory / "worker.id"
    while not receipt.exists():
        await asyncio.sleep(0.1)
    return Reply(
        receipt.read_text(encoding="utf-8").strip(),
        (job.directory / "response.json").read_bytes(),
    )


async def codex(job: Assignment) -> Reply:
    """Start a fresh read-only session. Keep only its thread ID and final JSON."""
    prompt = (
        "Derive a new Metamath proof for your assigned target. Use only the supplied "
        "packet as data. Respect its ordered hypotheses, disjoint variables and all "
        "reference restrictions. Helpers have fixed contracts. Return ONLY the JSON "
        "response_template with proof filled with normal RPN labels, or for v2 fill "
        "replace_steps within the given half-open window. Preserve all other fields. "
        "Do not return Markdown or explanation.\nPacket:\n" + job.packet.decode()
    )
    if job.previous is not None:
        prompt += (
            "\nYour previous candidate and the local checker's diagnostic follow. "
            "Correct the candidate against the original packet.\n"
            + job.previous.decode(errors="replace")
            + "\n"
            + str(job.diagnostic)
        )
    with TemporaryDirectory() as directory:
        response = Path(directory) / "reply.json"
        proc = await asyncio.create_subprocess_exec(
            "codex",
            "exec",
            "--ephemeral",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "--json",
            "--output-last-message",
            str(response),
            "-",
            cwd=directory,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )
        try:
            events, _ = await proc.communicate(prompt.encode())
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.communicate()
        if proc.returncode:
            raise ValueError(f"{job.target}: codex exited {proc.returncode}")
        threads = []
        for line in events.splitlines():
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError("invalid Codex event")
            if event.get("type") == "thread.started":
                threads.append(_string(event, "thread_id"))
        if len(threads) != 1:
            raise ValueError(f"{job.target}: expected one Codex thread ID")
        return Reply(threads[0], response.read_bytes())


async def run_team(
    task: Path,
    *,
    knife: Path,
    out: Path,
    author: Author,
    jobs: int = 3,
    attempts: int = 2,
    timeout: float = 600,
    on_event: Callable[[str], None] | None = None,
) -> None:
    """Start a new run. The author callback supplies host attribution and raw bytes."""
    if jobs < 1 or attempts < 1 or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("jobs, attempts and timeout must be positive and finite")
    handoff = Handoff.load(task)
    out.mkdir(mode=0o700, parents=True)
    packets = out / "packets"
    publish(handoff, knife, packets)
    transport = "callback"
    if author is host:
        transport = "host"
    elif author is codex:
        transport = "codex"
    slots = asyncio.Semaphore(jobs)
    owners: dict[str, str] = {}
    selected: dict[str, bytes] = {}
    receipts: dict[str, dict[str, object]] = {}
    log = out / "events.jsonl"
    start = monotonic()

    def record(event: str, **fields: object) -> None:
        line = json.dumps(
            {
                "event": event,
                "elapsed_ms": round((monotonic() - start) * 1000),
                **fields,
            }
        )
        with log.open("a", encoding="utf-8") as stream:
            print(line, file=stream)
        if on_event is not None:
            on_event(line)

    async def solve(target: str) -> None:
        packet = (packets / f"{target}.json").read_bytes()
        previous: bytes | None = None
        diagnostic: str | None = None
        for number in range(1, attempts + 1):
            async with slots:
                request = uuid4().hex
                directory = out / "attempts" / request
                directory.mkdir(parents=True)
                job = Assignment(
                    target, number, directory, packet, previous, diagnostic
                )
                info = {"target": target, "attempt": number, "request": request}
                record("assigned", **info, diagnostic=diagnostic)
                try:
                    reply = await asyncio.wait_for(author(job), timeout)
                except TimeoutError:
                    raise ValueError(f"{target}: worker timed out") from None
                worker = reply.worker_id.strip()
                if not worker or owners.setdefault(worker, target) != target:
                    raise ValueError(f"{target}: missing or shared worker ID")
                data = reply.response
                if author is not host:
                    (directory / "response.json").write_bytes(data)
                receipt = {**info, "worker_id": worker, "response_sha256": _sha(data)}
                try:
                    response = _read(
                        data, "skfd.agent-response.v1", "skfd.agent-response.v2"
                    )
                    if _string(response, "target") != target:
                        raise ValueError(f"expected assigned target {target}")
                    packet_sha = handoff.apply(response, commit=False)
                except ValueError as error:
                    diagnostic = str(error)
                    previous = data
                    record("rejected", **receipt, diagnostic=diagnostic)
                    continue
                selected[target] = data
                receipts[target] = {**receipt, "packet_sha256": packet_sha}
                record("accepted_locally", **receipts[target])
                return
        raise ValueError(f"{target}: exhausted {attempts} attempts: {diagnostic}")

    pending = [asyncio.create_task(solve(name)) for name in handoff.order]
    try:
        await asyncio.gather(*pending)
        fresh = Handoff.load(task)
        if fresh.task_sha256 != handoff.task_sha256:
            raise ValueError("task or policy changed during authoring")
        with TemporaryDirectory(dir=out) as tmp:
            stage = Path(tmp) / "verified"
            publish(fresh, knife, stage, responses=selected.values())
            _write(
                stage / "team.json",
                {
                    "schema": "skfd.agent-team.v1",
                    "transport": transport,
                    "task_sha256": fresh.task_sha256,
                    "assignments": [receipts[name] for name in fresh.order],
                    "events_sha256": _sha(log.read_bytes()),
                    "handoff_sha256": _sha((stage / "handoff.json").read_bytes()),
                },
            )
            final = out / "final"
            if final.exists() or final.is_symlink():
                raise ValueError(f"expected new output directory: {final}")
            stage.rename(final)
    except BaseException as exc:
        for child in pending:
            child.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        record("aborted", diagnostic=str(exc))
        raise


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", type=Path)
    parser.add_argument("--knife", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    transport = parser.add_mutually_exclusive_group(required=True)
    transport.add_argument(
        "--host", action="store_true", help="host supplies response.json and worker.id"
    )
    transport.add_argument(
        "--codex", action="store_true", help="start read-only Codex CLI sessions"
    )
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument(
        "--attempts", type=int, default=2, help="maximum submissions per target"
    )
    parser.add_argument(
        "--timeout", type=float, default=600, help="seconds per submission"
    )
    args = parser.parse_args(argv)
    asyncio.run(
        run_team(
            args.task,
            knife=args.knife,
            out=args.out,
            author=host if args.host else codex,
            jobs=args.jobs,
            attempts=args.attempts,
            timeout=args.timeout,
            on_event=lambda line: print(line, flush=True),
        )
    )
    print(json.dumps({"event": "verified", "directory": str(args.out / "final")}))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
