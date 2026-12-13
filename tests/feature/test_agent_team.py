"""Transport tests use recorded responses, without model calls or live credentials."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from skfd.proof import agent_handoff, agent_team
from skfd.proof.agent_team import Assignment, Reply, run_team

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
DIAMOND = EXAMPLES / "agent_team"
CHAIN = EXAMPLES / "agent_handoff"


@pytest.fixture
def knife() -> Path:
    binary = os.getenv("METAMATH_KNIFE") or shutil.which("metamath-knife")
    if not binary:
        pytest.skip("native verifier required")
    return Path(binary)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def saved(name: str) -> bytes:
    return (DIAMOND / "replay/responses" / f"{name}.json").read_bytes()


def events(out: Path) -> list[dict[str, object]]:
    return [
        json.loads(line) for line in (out / "events.jsonl").read_bytes().splitlines()
    ]


def test_archived_run_binds_workers_and_replies() -> None:
    archive = DIAMOND / "replay"
    h = agent_handoff.Handoff.load(DIAMOND / "task.json")
    team = json.loads((archive / "team.json").read_bytes())
    manifest = json.loads((archive / "handoff.json").read_bytes())
    assert team["task_sha256"] == manifest["task_sha256"] == h.task_sha256
    assert team["handoff_sha256"] == digest(archive / "handoff.json")
    assert team["events_sha256"] == digest(archive / "events.jsonl")
    assert manifest["verification_sha256"] == digest(archive / "verification.json")
    assert manifest["commit_order"] == list(h.order)
    assert len({entry["worker_id"] for entry in team["assignments"]}) == 3
    log = events(archive)
    for receipt, binding, target in zip(
        team["assignments"], manifest["assignments"], h.order, strict=True
    ):
        assert binding.items() <= receipt.items()
        assert binding["target"] == target
        assert binding["response_sha256"] == hashlib.sha256(saved(target)).hexdigest()
        assert binding["packet_sha256"] == h.apply(
            json.loads(saved(target)), commit=False
        )
        assert any(
            e["event"] == "accepted_locally" and receipt.items() <= e.items()
            for e in log
        )


def test_parallel_repair_and_frozen_integration(tmp_path: Path, knife: Path) -> None:
    out = tmp_path / "team"
    started: list[str] = []
    gate = asyncio.Event()
    wrong = saved("syl").replace(b'"ax-1"', b'"ax-2"')

    async def answer(job: Assignment) -> Reply:
        started.append(job.target)
        if job.target == "syl":
            if job.number == 1:
                await gate.wait()
                return Reply("one", wrong)
            assert (
                job.previous == wrong and job.diagnostic and "missing" in job.diagnostic
            )
            # Neither a late edit to an earlier reply nor its path may affect integration.
            prior = next(
                item for item in events(out) if item["event"] == "accepted_locally"
            )
            (out / "attempts" / str(prior["request"]) / "response.json").write_bytes(
                wrong
            )
            return Reply("one", saved("syl"))
        assert job.number == 1 and job.previous is None
        assert json.loads(job.packet)["target"] == job.target
        if job.target == "mpd":
            assert started == ["syl", "mpd"]
        if job.target == "diamond":
            gate.set()
        return Reply(job.target, saved(job.target))

    asyncio.run(
        run_team(
            DIAMOND / "task.json",
            knife=knife,
            out=out,
            author=answer,
            jobs=2,
            timeout=5,
        )
    )
    assert started == ["syl", "mpd", "diamond", "syl"]
    log = events(out)
    assert len({item["request"] for item in log}) == 4
    assert [e["target"] for e in log if e["event"] == "rejected"] == ["syl"]
    assert [e["target"] for e in log if e["event"] == "accepted_locally"] == [
        "mpd",
        "diamond",
        "syl",
    ]
    final = out / "final"
    team = json.loads((final / "team.json").read_bytes())
    assert team["transport"] == "callback"
    assert team["events_sha256"] == digest(out / "events.jsonl")
    assert team["handoff_sha256"] == digest(final / "handoff.json")
    assert [r["attempt"] for r in team["assignments"]] == [2, 1, 1]
    assert [r["target"] for r in team["assignments"]] == ["syl", "mpd", "diamond"]
    assert (final / "responses/mpd.json").read_bytes() == saved("mpd")
    record = json.loads((final / "verification.json").read_bytes())
    expected = json.loads((DIAMOND / "replay/verification.json").read_bytes())
    assert record["audit"] == expected["audit"]
    assert (
        digest(final / "artifact.mm")
        == record["cold_rebuild_sha256"]
        == expected["artifact_sha256"]
    )
    assert {k: v["returncode"] for k, v in record["verifiers"].items()} == {
        "knife": 0,
        "mmverify": 0,
    }


def test_host_with_mixed_packets(tmp_path: Path, knife: Path) -> None:
    task = shutil.copytree(CHAIN, tmp_path / "example") / "task.json"
    manifest = json.loads(task.read_bytes())
    manifest["proof_windows"] = {"mp2": [2, 9]}
    task.write_text(json.dumps(manifest))
    out = tmp_path / "host"

    def deliver(line: str) -> None:
        event = json.loads(line)
        if event["event"] != "assigned":
            return
        target = event["target"]
        job = out / "attempts" / event["request"]
        packet = json.loads((out / "packets" / f"{target}.json").read_bytes())
        response = packet["response_template"]
        proof = json.loads((CHAIN / "replay" / f"{target}.json").read_bytes())["proof"]
        if target == "mp2":
            response["replace_steps"]["steps"] = proof[2:]
        else:
            response["proof"] = proof
        (job / "response.json").write_text(json.dumps(response))
        (job / "worker.id").write_text("test-" + target)

    asyncio.run(
        run_team(task, knife=knife, out=out, author=agent_team.host, on_event=deliver)
    )
    team = json.loads((out / "final/team.json").read_bytes())
    assert team["transport"] == "host"
    assert (
        digest(out / "final/artifact.mm")
        == json.loads((CHAIN / "replay/verification.json").read_bytes())[
            "artifact_sha256"
        ]
    )


@pytest.mark.parametrize(
    ("case", "error"),
    [
        ("misrouted", "expected assigned target"),
        ("duplicate", "shared worker ID"),
        ("empty", "missing or shared"),
        ("timeout", "timed out"),
        ("malformed", "exhausted"),
        ("policy", "policy changed"),
        ("final", "forbidden dependency"),
    ],
)
def test_failures_never_publish(
    tmp_path: Path, knife: Path, case: str, error: str
) -> None:
    task = shutil.copytree(DIAMOND, tmp_path / "copy") / "task.json"
    out = tmp_path / "run"
    if case == "final":
        manifest = json.loads(task.read_bytes())
        manifest["final_forbidden_dependencies"]["diamond"].append("ax-1")
        task.write_text(json.dumps(manifest))

    async def answer(job: Assignment) -> Reply:
        if case == "timeout":
            await asyncio.Event().wait()
        if case == "misrouted":
            return Reply(job.target, saved("mpd" if job.target == "syl" else "syl"))
        if case == "malformed":
            return Reply(job.target, b"not JSON")
        if case == "policy":
            with (task.parent / "axioms.policy").open("a") as f:
                f.write("\n")
        data = json.loads(job.packet)["response_template"]
        data["proof"] = json.loads(saved(job.target))["proof"]
        worker = {"duplicate": "shared", "empty": " "}.get(case, job.target)
        return Reply(worker, json.dumps(data).encode())

    with pytest.raises(ValueError, match=error):
        asyncio.run(
            run_team(
                task,
                knife=knife,
                out=out,
                author=answer,
                attempts=1,
                timeout=0.05 if case == "timeout" else 5,
            )
        )
    assert not (out / "final").exists()
    assert events(out)[-1]["event"] == "aborted"
    if case == "final":
        assert sum(e["event"] == "accepted_locally" for e in events(out)) == 3
        assert "diamond -> syl -> ax-1" in str(events(out)[-1])


def test_seed_and_limits_precede_dispatch(tmp_path: Path) -> None:
    out = tmp_path / "run"
    args = [
        str(DIAMOND / "task.json"),
        "--host",
        "--knife",
        str(tmp_path / "absent"),
        "--out",
        str(out),
    ]
    for option, value in [("--jobs", "0"), ("--attempts", "-1"), ("--timeout", "nan")]:
        with pytest.raises(ValueError, match="positive"):
            agent_team.main([*args, option, value])
    with pytest.raises(ValueError, match="knife"):
        agent_team.main(args)
    assert not (out / "attempts").exists()
    with pytest.raises(FileExistsError):
        agent_team.main(args)


@pytest.mark.skipif(os.name == "nt", reason="POSIX command shim")
@pytest.mark.parametrize("mode", ["success", "missing-id", "failed", "timeout"])
def test_codex_transport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    cli = tmp_path / "codex"
    cli.write_text(
        f"#!{sys.executable}\n"
        """import os, sys, time
from pathlib import Path
args = sys.argv
assert args[1] == 'exec' and '--ephemeral' in args and '--json' in args
assert args[args.index('--sandbox') + 1] == 'read-only'
data = sys.stdin.read()
assert all(s in data for s in ['current packet', 'prior candidate', 'bad rule'])
mode = os.environ['TEST_MODE']
if mode == 'timeout':
    time.sleep(15)
if mode == 'failed':
    sys.exit(7)
if mode != 'missing-id':
    print('{"type":"thread.started","thread_id":"test-thread"}')
print('{"type":"turn.completed"}')
Path(args[args.index('--output-last-message') + 1]).write_bytes(b'raw reply')
"""
    )
    cli.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("TEST_MODE", mode)
    job = Assignment(
        "a", 2, tmp_path, b"current packet", b"prior candidate", "bad rule"
    )
    if mode == "success":
        assert asyncio.run(agent_team.codex(job)) == Reply("test-thread", b"raw reply")
    elif mode == "timeout":
        with pytest.raises(TimeoutError):
            asyncio.run(asyncio.wait_for(agent_team.codex(job), 0.2))
    else:
        with pytest.raises(
            ValueError, match="thread ID" if mode == "missing-id" else "exited 7"
        ):
            asyncio.run(agent_team.codex(job))
