from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from benchmarks.project030 import blind_trial as trial


@pytest.fixture
def knife() -> Path:
    path = os.getenv("METAMATH_KNIFE") or shutil.which("metamath-knife")
    if not path:
        pytest.skip("native verifier required")
    return Path(path)


@pytest.fixture
def initial(tmp_path: Path) -> Path:
    root = tmp_path / "initial"
    root.mkdir()
    for name in ("commitment", "A", "planner", "proofs"):
        shutil.copy(trial.TRIAL / f"{name}.json", root)
    return root


def test_proposed_tree_and_prior_controls(initial: Path) -> None:
    a = trial.Question.load(initial, "A")
    rules, first = trial.submitted(initial, a)
    assert a.solve(trial.CATALOG) == [first]
    assert not a.solve((trial.MP, *trial.PILOT))
    assert first.calls == (rules["h1"], trial.MP)
    assert set(a.deletions()) == {"1", "2", "3"}


@pytest.mark.parametrize("word", ["xy@", "xyS@@", "yxS@S@@", "xSSSy@@@@", "xy@@S"])
def test_reject_wrong_helper(initial: Path, word: str) -> None:
    (initial / "proofs.json").write_text(json.dumps({"h1": word}))
    with pytest.raises(ValueError):
        trial.submitted(initial, trial.Question.load(initial, "A"))


def test_no_silent_replacement_of_proposed_tree(initial: Path) -> None:
    path = initial / "planner.json"
    data = json.loads(path.read_bytes())
    data["tree"][1][1:] = [3, 2]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="submitted tree"):
        trial.submitted(initial, trial.Question.load(initial, "A"))


def test_changed_opening_rejected(initial: Path) -> None:
    path = initial / "A.json"
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="wrong opening"):
        trial.Question.load(initial, "A")


def test_freeze_with_no_holdout_or_reference(initial: Path, knife: Path) -> None:
    out = initial.parent / "result"
    trial.run(out, knife, "freeze", root=initial)
    trial._match(trial.TRIAL, out, "freeze.json")
    assert not (out / "prediction.json").exists()
    with pytest.raises(ValueError, match="new output"):
        trial.run(out, knife, "freeze", root=initial)


def test_holdout_alone_cannot_change_freeze(initial: Path, knife: Path) -> None:
    # No B file. The freeze mismatch must stop the run before any attempt to read it.
    (initial / "freeze.json").write_text("{}")
    out = initial.parent / "changed"
    with pytest.raises(ValueError, match="differs from freeze"):
        trial.run(out, knife, "predict", root=initial)
    assert not out.exists()


def test_prediction_and_controls_without_key(initial: Path, knife: Path) -> None:
    from benchmarks.project030 import blind_audit

    for name in ("freeze", "B", "prediction"):
        shutil.copy(trial.TRIAL / f"{name}.json", initial)
    out = initial.parent / "audit"
    blind_audit.run(out, knife, root=initial)
    trial._match(trial.TRIAL, out, "diagnosis.json")
    b = json.loads((out / "primary/prediction.json").read_bytes())
    assert b["proofs"] is None
    assert b["B"]["plans"] == {
        "mp": 0,
        "pilot_plus_mp": 0,
        "frozen_plus_mp": 0,
        "automatic_plus_mp": 0,
        "remove_from_frozen": {"h1": 0},
        "full": 2,
    }
    assert len(b["B"]["countermodels_true_atoms"]) == 4
    diagnosis = json.loads((out / "diagnosis.json").read_bytes())
    assert [row["plans"] for row in diagnosis["B_subsets_plus_mp"]] == [0] * 7 + [1]
    assert diagnosis["B_distinct_expanded_proofs"] == 1
    assert (out / "alternative-1/inline.mm").read_bytes() == (
        out / "alternative-2/inline.mm"
    ).read_bytes()
    for i, cost in enumerate((157, 209), 1):
        folder = out / f"alternative-{i}/final"
        data = (folder / "artifact.mm").read_bytes()
        record = json.loads((folder / "verification.json").read_bytes())
        assert trial.d._sha(data) == record["cold_rebuild_sha256"]
        assert record["audit"]["export_frames"] == 2
        assert record["audit"]["axiom_frames"] == 4
        assert {k: v["returncode"] for k, v in record["verifiers"].items()} == {
            "mmverify": 0,
            "knife": 0,
        }
        assert (
            sum(len(p.split(b"$.", 1)[0].split()) for p in data.split(b"$=")[1:])
            == cost
        )
