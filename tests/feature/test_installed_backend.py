"""Exercise dispatch through the public session, with an optional installed wheel."""

import importlib.util

import pytest

from skfd.proof.session import (
    Attempt,
    Hole,
    ProofSession,
    ProofStepLimit,
    attempt_backend,
)
from tests.feature.test_incremental_attempt import environment


def test_budget_and_holes_use_python() -> None:
    session = ProofSession(environment())
    attempt = session.start_attempt()
    attempt.replace_steps(
        0, 7, (Hole("h", 0, session.environment.conclusion),), revision=0
    )
    assert attempt.check().status == "open"
    assert attempt.last_check_backend == "python"
    attempt = session.start_attempt()
    attempt.replace_steps(0, 7, ("bad",), revision=0)
    assert attempt.check(max_checked_steps=1).diagnostic.code == "invisible_reference"
    assert attempt.last_check_backend == "python"


@pytest.mark.skipif(
    importlib.util.find_spec("proof_scaffold_native") is None,
    reason="install the native extra",
)
@pytest.mark.parametrize("warm", [False, True])
@pytest.mark.parametrize(
    "patch",
    [
        ("fx", "fy", "join", "fx", "fy", "join", "widen"),
        ("fx", "fx", "join"),
        ("missing",),
        (),
        ("join",),
    ],
)
def test_packed_candidate_matches_python_and_can_continue(
    warm: bool, patch: tuple[str, ...]
) -> None:
    session = ProofSession(environment())
    with attempt_backend(Attempt):
        control = session.start_attempt(reuse_suffix=True)
    candidate = session.start_attempt(reuse_suffix=True)
    for attempt in (control, candidate):
        if warm:
            assert attempt.check().status == "accepted_locally"
        attempt.replace_steps(0, 7, patch, revision=0)
    assert candidate.check() == control.check()
    assert candidate.last_check_backend == "native"
    try:
        budgeted = control.check(max_checked_steps=1)
    except ProofStepLimit as reference:
        with pytest.raises(ProofStepLimit) as observed:
            candidate.check(max_checked_steps=1)
        assert (observed.value.checked_steps, observed.value.next_offset) == (
            reference.checked_steps,
            reference.next_offset,
        )
    else:
        assert candidate.check(max_checked_steps=1) == budgeted
    for attempt in (control, candidate):
        attempt.replace_steps(0, len(patch), session.proof_tokens, revision=1)
    assert candidate.check() == control.check()


@pytest.mark.skipif(
    importlib.util.find_spec("proof_scaffold_native") is None,
    reason="install the native extra",
)
@pytest.mark.parametrize("suffix", [False, True])
def test_shifted_checkpoints_resume_at_the_same_budget_boundary(suffix: bool) -> None:
    seed = " ".join(["fx"] + ["a", "b"] * 128)
    env = environment(
        "$c t $. $v x $. fx $f t x $. a $a t x $. b $a t x $. theorem $p t x $= "
        + seed
        + " $."
    )
    session = ProofSession(env)
    with attempt_backend(Attempt):
        control = session.start_attempt(reuse_suffix=suffix)
    candidate = session.start_attempt(reuse_suffix=suffix)
    for attempt in (candidate, control):
        attempt.check()
        attempt.replace_steps(65, 66, ("a", "b"), revision=0)
    assert candidate.check() == control.check()
    assert candidate.last_check_backend == "native"
    for attempt in (candidate, control):
        child = attempt.fork(revision=1)
        child.replace_steps(133, 134, ("missing",), revision=0)
        with pytest.raises(ProofStepLimit) as stopped:
            child.check(max_checked_steps=1)
        if attempt is candidate:
            boundary = stopped.value.next_offset
        else:
            assert stopped.value.next_offset == boundary
        assert child.check().diagnostic.offset == 133
    candidate.commit(revision=1)
    next_attempt = session.start_attempt()
    next_attempt.replace_steps(0, 1, ("missing",), revision=0)
    assert next_attempt.check().status == "rejected"
    assert next_attempt.last_check_backend == "python"
