"""Opt-in differential checks for the Task 06 PyO3 prototype."""

import os
from importlib import import_module
from pathlib import Path

import pytest

from skfd.proof.session import Hole, ProofSession
from tests.feature.test_incremental_attempt import SOURCE, environment


def test_native_closed_replay_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    extension = os.environ.get("SKFD_RPN_EXPERIMENT")
    if not extension:
        pytest.skip("set SKFD_RPN_EXPERIMENT to the built prototype library")
    directory = Path(__file__).resolve().parents[2] / "benchmarks/project030/native"
    monkeypatch.syspath_prepend(str(directory))
    check = import_module("worker").native_checker(Path(extension))
    with pytest.raises(ValueError, match="DV"):
        check(ProofSession(environment()).start_attempt(), None)
    env = environment(SOURCE.replace("$d x z $.", ""))
    for proof in (
        env.proof,
        (),
        ("later",),
        ("join",),
        ("fx", "fy", "widen"),
        ("fx",),
        ("fx", "fy"),
        ("fx", "fx", "widen", "fy", "join"),
    ):
        a, b = [ProofSession(env).start_attempt() for _ in range(2)]
        for attempt in (a, b):
            attempt.replace_steps(0, len(env.proof), proof, revision=0)
        assert check(a, None) == b.check()
    attempt = ProofSession(env).start_attempt()
    with pytest.raises(ValueError, match="unbudgeted"):
        check(attempt, 1)
    attempt.replace_steps(0, 1, (Hole("h", 0, env.conclusion),), revision=0)
    with pytest.raises(TypeError):
        check(attempt, None)
