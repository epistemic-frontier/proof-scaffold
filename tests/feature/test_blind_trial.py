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
