from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

import pytest

from skfd.proof import agent_handoff as agent

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/agent_handoff"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def knife() -> str:
    executable = os.getenv("METAMATH_KNIFE") or shutil.which("metamath-knife")
    if not executable:
        pytest.skip("native verifier required")
    return executable


def write(path: Path, payload: object) -> Path:
    path.write_text(json.dumps(payload))
    return path


@pytest.fixture
def task(tmp_path: Path) -> Path:
    axioms = "$c t $. old $a t $. new $a t $. ${ h $e t $. step $a t $. $}"
    base = (
        axioms + " helper $p t $= old $. A $p t $= old $. B $p t $= old $."
    ).encode()
    (tmp_path / "seed").write_bytes(base)
    (tmp_path / "axioms").write_text(axioms)
    (tmp_path / "exports").write_text("$c t $. A $a t $. B $a t $.")
    return write(
        tmp_path / "task.json",
        {
            "schema": "skfd.agent-task.v1",
            "base": "seed",
            "base_sha256": sha(base),
            "approved_axioms": "axioms",
            "expected_exports": "exports",
            "targets": {"A": ["helper", "new", "step", "B"], "B": ["A", "new"]},
            "required_references": {"A": ["step"]},
            "forbidden_references": {"A": ["old"]},
            "final_forbidden_dependencies": {"A": ["old"]},
        },
    )


def reply(task: Path, target: str, proof: list[str]) -> Path:
    template = agent.Handoff.load(task).packet(target)["response_template"]
    assert isinstance(template, dict)
    return write(task.parent / f"{target}.json", dict(template, proof=proof))


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("target", "B", "packet_sha256"),
        ("packet_sha256", "0", "packet_sha256"),
        ("base_sha256", "0", "base_sha256"),
        ("proof", ["old"], "unchanged"),
        ("proof", ["old", "step"], "forbidden"),
        ("proof", ["new"], "missing"),
        ("proof", ["new", "new", "step"], "rejected"),
        ("unknown", True, "fields"),
    ],
)
def test_bad_response(task: Path, field: str, value: object, reason: str) -> None:
    path = reply(task, "A", ["new", "step"])
    payload = json.loads(path.read_bytes())
    payload[field] = value
    write(path, payload)
    with pytest.raises(ValueError, match=reason):
        agent.main(["check", str(task), str(path)])


def test_stale_policy_bytes(task: Path) -> None:
    response = reply(task, "A", ["new", "step"])
    with (task.parent / "axioms").open("a") as f:
        f.write("\n")
    with pytest.raises(ValueError, match="packet_sha256"):
        agent.main(["check", str(task), str(response)])


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("commit_order", ["A", "A"], "commit_order"),
        ("targets", {"helper": []}, "missing expected exports"),
        ("required_references", {"A": ["unknown"]}, "reference constraints"),
        ("schema", "v2", "agent-task.v1"),
        ("policy", {}, "unknown task fields"),
    ],
)
def test_invalid_manifest(task: Path, field: str, value: object, reason: str) -> None:
    manifest = json.loads(task.read_bytes())
    manifest[field] = value
    write(task, manifest)
    with pytest.raises(ValueError, match=reason):
        agent.Handoff.load(task)


def test_duplicate_keys_rejected(task: Path) -> None:
    path = reply(task, "B", ["new"])
    path.write_text(path.read_text().replace('"proof":', '"proof": [], "proof":'))
    with pytest.raises(ValueError, match="duplicate JSON key"):
        agent.main(["check", str(task), str(path)])


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("transitive", "A -> helper -> old"),
        ("cycle", "dependency_cycle"),
        ("missing", "expected responses"),
        ("duplicate", "duplicate response"),
    ],
)
def test_failed_integration_publishes_nothing(
    task: Path, knife: str, case: str, reason: str
) -> None:
    root = task.parent
    a = reply(task, "A", ["B" if case == "cycle" else "helper", "step"])
    b = reply(task, "B", ["A"])
    for path in (a, b):
        agent.main(["check", str(task), str(path)])
    paths = [a] if case == "missing" else [b, a]
    if case == "duplicate":
        paths.append(a)
    with pytest.raises(ValueError, match=reason):
        agent.main(
            [
                "integrate",
                str(task),
                *map(str, paths),
                "--knife",
                knife,
                "--out",
                str(root / "final"),
            ]
        )
    assert not (root / "final").exists()


def test_seed_requires_native_verifier(task: Path) -> None:
    with pytest.raises(ValueError, match="knife"):
        agent.main(
            [
                "dispatch",
                str(task),
                "--knife",
                str(task.parent / "absent"),
                "--out",
                str(task.parent / "out"),
            ]
        )
    assert not (task.parent / "out").exists()


def test_replay_and_handoff_evidence(tmp_path: Path, knife: str) -> None:
    task = EXAMPLE / "task.json"
    packets = tmp_path / "packets"
    agent.main(["dispatch", str(task), "--knife", knife, "--out", str(packets)])
    base = json.loads((packets / "evidence/base-verification.json").read_bytes())
    assert base["artifact_sha256"] == sha((EXAMPLE / "chain.source").read_bytes())
    assert base["audit"]["forbidden_dependencies"] == {}
    paths = [EXAMPLE / f"replay/{name}.json" for name in ("mp3", "mp2")]
    for p in paths:
        agent.main(["check", str(task), str(p)])
    final = tmp_path / "final"
    args = [
        "integrate",
        str(task),
        *map(str, paths),
        "--knife",
        knife,
        "--out",
        str(final),
    ]
    agent.main(args)
    with pytest.raises(ValueError, match="new output directory"):
        agent.main(args)
    record = json.loads((final / "verification.json").read_bytes())
    archived = json.loads((EXAMPLE / "replay/verification.json").read_bytes())
    manifest = json.loads((final / "handoff.json").read_bytes())
    assert manifest["commit_order"] == ["mp2", "mp3"]
    assert (
        record["artifact_sha256"]
        == record["cold_rebuild_sha256"]
        == archived["artifact_sha256"]
    )
    assert (
        record["artifact_sha256"]
        == manifest["artifact_sha256"]
        == sha((final / "artifact.mm").read_bytes())
    )
    assert record["audit"]["forbidden_dependencies"] == {
        "mp2": ["old-mp"],
        "mp3": ["old-mp"],
    }
    assert manifest["verification_sha256"] == sha(
        (final / "verification.json").read_bytes()
    )
    assert {k: v["returncode"] for k, v in record["verifiers"].items()} == {
        "knife": 0,
        "mmverify": 0,
    }
    assert record["verifiers"]["knife"]["sha256"] == sha(Path(knife).read_bytes())
    for entry, name in zip(
        manifest["assignments"], manifest["commit_order"], strict=True
    ):
        packet = json.loads((packets / f"{name}.json").read_bytes())
        assert entry["target"] == name
        assert manifest["task_sha256"] == packet["task_sha256"]
        assert entry["packet_sha256"] == packet["response_template"]["packet_sha256"]
        data = (final / f"responses/{name}.json").read_bytes()
        assert data == (EXAMPLE / f"replay/{name}.json").read_bytes()
        assert sha(data) == entry["response_sha256"]


def test_windowed_handoff_replays_mixed_responses(tmp_path: Path, knife: str) -> None:
    for name in ("chain.source", "exports.policy", "axioms.policy"):
        shutil.copy(EXAMPLE / name, tmp_path / name)
    manifest = json.loads((EXAMPLE / "task.json").read_bytes())
    original = (
        agent.Handoff.load(EXAMPLE / "task.json").workspace.session("mp2").proof_tokens
    )
    updated = json.loads((EXAMPLE / "replay/mp2.json").read_bytes())["proof"]
    manifest["proof_windows"] = {"mp2": [2, len(original)]}
    task = write(tmp_path / "task.json", manifest)
    h = agent.Handoff.load(task)
    packet = h.packet("mp2")
    assert (
        "current_proof" not in packet
        and packet["proof_window"]["steps"] == original[2:]
    )
    patch = packet["response_template"] | {
        "replace_steps": {"start": 2, "stop": len(original), "steps": updated[2:]}
    }
    other = h.packet("mp3")["response_template"] | {
        "proof": json.loads((EXAMPLE / "replay/mp3.json").read_bytes())["proof"]
    }
    args = [
        "integrate",
        str(task),
        str(write(tmp_path / "mp3.json", other)),
        str(write(tmp_path / "mp2.json", patch)),
    ]
    agent.main([*args, "--knife", knife, "--out", str(tmp_path / "final")])
    artifact = (tmp_path / "final/artifact.mm").read_bytes()
    assert (
        sha(artifact)
        == json.loads((EXAMPLE / "replay/verification.json").read_bytes())[
            "artifact_sha256"
        ]
    )


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"proof_hash": "wrong"}, "proof_hash"),
        ({"replace_steps": {"start": False, "stop": 1, "steps": []}}, "range"),
        ({"replace_steps": {"start": 0, "stop": 1, "steps": []}}, "outside"),
        ({"replace_steps": {"start": 1, "stop": 1, "steps": ["step"]}}, "forbidden"),
    ],
)
def test_window_checks_bind_seed_and_policies(
    task: Path, change: dict, error: str
) -> None:
    manifest = json.loads(task.read_bytes())
    write(task, manifest | {"proof_windows": {"A": [1, 1]}})
    h = agent.Handoff.load(task)
    response = h.packet("A")["response_template"] | change
    with pytest.raises(ValueError, match=error):
        h.apply(response, commit=False)


@pytest.mark.parametrize("reuse_suffix", [False, True])
def test_stream_recovers_after_invalid_input(task: Path, reuse_suffix: bool) -> None:
    import subprocess
    import sys

    seed = task.parent / "seed"
    base = seed.read_bytes().replace(
        b"A $p t $= old $.", b"A $p t $= old " + b"step " * 192 + b"$."
    )
    seed.write_bytes(base)
    write(
        task,
        json.loads(task.read_bytes())
        | {"base_sha256": sha(base), "proof_windows": {"A": [0, 1]}},
    )
    template = agent.Handoff.load(task).packet("A")["response_template"]
    response = template | {
        "replace_steps": {"start": 0, "stop": 1, "steps": ["new", "step"]}
    }
    lines = [
        "bad json",
        json.dumps(response | {"proof_hash": "stale"}),
        json.dumps(
            template | {"replace_steps": {"start": 0, "stop": 1, "steps": ["step"]}}
        ),
        json.dumps(response),
    ]
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "skfd.proof.agent_handoff",
            "check-stream",
            str(task),
            "A",
            *(["--reuse-suffix"] if reuse_suffix else []),
        ],
        input="\n".join(lines),
        text=True,
        capture_output=True,
        check=True,
        timeout=30,
    )
    feedback = [json.loads(line) for line in result.stdout.splitlines()]
    assert [item["status"] for item in feedback] == [
        "invalid_response",
        "invalid_response",
        "rejected",
        "accepted_locally",
    ]
    assert feedback[2]["diagnostic"]["code"] == "stack_underflow"
    assert feedback[3]["checked_steps"] == (65 if reuse_suffix else 194)
    assert feedback[3]["reused_steps"] + feedback[3]["checked_steps"] == 194


@pytest.mark.parametrize("budget", [0, 1, 2])
def test_stream_candidate_budget(task: Path, budget: int) -> None:
    import subprocess
    import sys

    template = agent.Handoff.load(task).packet("A")["response_template"]
    good = json.dumps(template | {"proof": ["new", "step"]})
    bad = json.dumps(template | {"proof": ["step"]})
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "skfd.proof.agent_handoff",
            "check-stream",
            str(task),
            "A",
            "--max-checked-steps",
            str(budget),
        ],
        input="\n".join((good, bad, good)),
        text=True,
        capture_output=True,
        check=True,
        timeout=30,
    )
    first, middle, last = map(json.loads, proc.stdout.splitlines())
    assert first == last
    if budget < 2:
        assert first == {
            "target": "A",
            "status": "step_limit",
            "checked_steps": budget,
            "next_offset": budget,
        }
    else:
        assert first["status"] == "accepted_locally" and first["checked_steps"] == 2
    if budget == 0:
        assert middle == first
    else:
        assert (
            middle["status"] == "rejected"
            and middle["diagnostic"]["code"] == "stack_underflow"
        )


def test_invalid_stream_budget(task: Path) -> None:
    with pytest.raises(ValueError, match="nonnegative"):
        agent.main(["check-stream", str(task), "A", "--max-checked-steps", "-1"])


@pytest.mark.parametrize("resume_steps", [None, 2])
def test_worker_resumes_and_releases_one_suspended_slot(
    task: Path, resume_steps: int | None
) -> None:
    import subprocess
    import sys

    template = agent.Handoff.load(task).packet("A")["response_template"]
    quantum = resume_steps or 1
    candidate = dict(template, proof=["new"] + ["step"] * (2 * quantum))
    control = {"schema": "skfd.stream-control.v1", "action": "resume"}
    cmd = [
        sys.executable,
        "-m",
        "skfd.proof.agent_handoff",
        "check-stream",
        str(task),
        "A",
        "--max-checked-steps",
        "1",
        "--max-suspended",
        "1",
    ]
    if resume_steps is not None:
        cmd.extend(["--resume-steps", str(resume_steps)])
    with subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as proc:

        def send(request: dict) -> dict:
            assert proc.stdin and proc.stdout
            proc.stdin.write(json.dumps(request) + "\n")
            proc.stdin.flush()
            return json.loads(proc.stdout.readline())

        first = send(candidate)
        assert first["next_offset"] == 1
        assert send(candidate) == {k: v for k, v in first.items() if k != "token"}
        resume = control | {"token": first["token"]}
        assert send(resume | {"action": "typo"})["status"] == "invalid_response"
        second = send(resume)
        assert (
            second["next_offset"] == 1 + quantum and second["token"] != first["token"]
        )
        assert send(resume)["status"] == "invalid_response"
        result = send(control | {"token": second["token"]})
        assert (result["status"], result["checked_steps"], result["reused_steps"]) == (
            "accepted_locally",
            quantum,
            1 + quantum,
        )
        assert (
            send(control | {"token": second["token"]})["status"] == "invalid_response"
        )
        third = send(candidate)
        assert (
            send(control | {"action": "cancel", "token": third["token"]})["status"]
            == "cancelled"
        )
        assert send(control | {"token": third["token"]})["status"] == "invalid_response"
        assert "token" in send(candidate)
        assert proc.stdin
        proc.stdin.close()
        assert proc.wait(timeout=15) == 0


@pytest.mark.parametrize(("steps", "slots"), [("0", "1"), ("-1", "1"), ("1", "0")])
def test_invalid_resume_steps(task: Path, steps: str, slots: str) -> None:
    with pytest.raises(ValueError, match="positive allowance|nonnegative"):
        agent.main(
            [
                "check-stream",
                str(task),
                "A",
                "--max-checked-steps",
                "1",
                "--max-suspended",
                slots,
                "--resume-steps",
                steps,
            ]
        )
