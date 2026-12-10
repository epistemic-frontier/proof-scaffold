from __future__ import annotations

from importlib import import_module
from itertools import count
from pathlib import Path

import pytest

from skfd.proof.session import LocalProofCache, ProofSession
from tests.feature.test_incremental_attempt import environment


def test_window_latency_includes_time_waiting_for_earlier_candidates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030")
    )
    bench = import_module("queue_latency")
    edit = import_module("candidates").Edit
    parent = ProofSession(environment()).start_attempt()
    edits = [edit("valid", 0, 0, (), True), edit("broken", 6, 7, (), False)]
    shared = LocalProofCache(2)
    serial = bench.run_window(parent, edits, 1, shared, clock=count().__next__)
    burst = bench.run_window(parent, edits, 2, shared, clock=count().__next__)
    assert [s.feedback for s in burst] == [s.feedback for s in serial]
    assert [s.delivered_ns - s.submitted_ns for s in serial] == [2, 2]
    assert [s.delivered_ns - s.submitted_ns for s in burst] == [3, 4]
    assert [s.delivered_ns - s.dispatch_ns for s in burst] == [1, 1]
    assert [s.shared_hit for s in burst] == [True, False]
    assert burst[0].checked_steps == 0
    assert bench.distribution(list(range(1_000_000, 21_000_000, 1_000_000))) == {
        "p50_ms": 10.5,
        "p95_ms": 19.0,
    }
    with pytest.raises(ValueError, match="window"):
        bench.run_window(parent, edits, 0)


def test_recovery_profile_counts_partial_work_and_checks_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030")
    )
    bench = import_module("budget_recovery")
    edit = import_module("candidates").Edit
    parent = ProofSession(environment()).start_attempt()
    edits = [edit("valid", 0, 0, (), True), edit("broken", 6, 7, (), False)]
    control, restart, resume = [
        bench.run(parent, edits, mode, 1) for mode in ("unlimited", "restart", "resume")
    ]
    assert restart.feedback == resume.feedback == control.feedback
    assert restart.feedback[1][2] is not None
    assert restart.exhausted == resume.exhausted == 2
    assert restart.initial_steps == resume.initial_steps == 2
    assert restart.recovery_steps == control.initial_steps
    assert resume.initial_steps + resume.recovery_steps == control.initial_steps


def test_suspended_window_drains_final_partial_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "benchmarks/project030")
    )
    bench = import_module("retained_memory")
    edit = import_module("candidates").Edit
    parent = ProofSession(environment()).start_attempt()
    edits = [
        edit("valid", 0, 0, (), True),
        edit("broken", 6, 7, (), False),
        edit("another", 0, 0, (), True),
    ]
    trial, live, delta = bench.measure(
        parent, edits, 1, 2, iter([100, 160, 140]).__next__
    )
    control = bench.run(parent, edits, "unlimited", 1)
    assert trial.feedback == control.feedback
    assert trial.initial_steps + trial.recovery_steps == control.initial_steps
    assert (trial.exhausted, live, delta) == (3, 2, 60)
