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
