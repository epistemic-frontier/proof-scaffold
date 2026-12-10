from __future__ import annotations

import hashlib
import subprocess
import sys

import pytest

from skfd.proof.session import Hole, ProofSession
from skfd.proof.slice import TheoremSlice
from skfd.proof.workspace import ProofWorkspace


SOURCE = """
$c wff |- pair $.
$v x y z $.
fx $f wff x $. fy $f wff y $.
${ fz $f wff z $. $d x z $. join $a wff x pair z $. $}
${ hh $e wff x $. widen $a |- x $. $}
${ $d x y $. theorem $p |- x pair y $= fx fy join fx fy join widen $. $}
later $a wff y $.
"""


def environment(source: str = SOURCE) -> TheoremSlice:
    data = source.encode()
    return TheoremSlice.from_verified(
        data, "theorem", verified_sha256=hashlib.sha256(data).hexdigest()
    )


@pytest.mark.parametrize("reuse", [True, False])
def test_suffix_repair_and_attempt_isolation(reuse: bool) -> None:
    env = environment()
    session = ProofSession(env)
    attempt = session.start_attempt(reuse_prefix=reuse)
    stale = session.start_attempt()
    assert attempt.check().status == "accepted_locally"
    rev = attempt.replace_steps(6, 7, (), revision=0)
    result = attempt.check()
    assert result.diagnostic.code == "final_stack_size"
    with pytest.raises(ValueError):
        attempt.commit(revision=rev)
    rev = attempt.replace_steps(6, 6, ("widen",), revision=rev)
    result = attempt.check()
    assert result.status == "accepted_locally"
    assert result.checked_steps == (1 if reuse else 7)
    with pytest.raises(ValueError):
        attempt.commit(revision=0)
    attempt.commit(revision=rev)
    with pytest.raises(ValueError, match="stale"):
        stale.check()
    assert session.start_attempt().check().status == "accepted_locally"


def test_hole_checkpoint_cannot_certify_closed_proof() -> None:
    env = environment()
    attempt = ProofSession(env).start_attempt()
    grounded = Hole("h", 1, env.conclusion)
    rev = attempt.replace_steps(0, 7, (grounded,), revision=0)
    assert attempt.check().status == "open"
    assert attempt.check().reused_steps == 1
    with pytest.raises(ValueError):
        attempt.commit(revision=rev)
    rev = attempt.replace_steps(0, 1, (Hole("h", 2, None),), revision=rev)
    result = attempt.check()
    assert result.reused_steps == 0 and result.diagnostic.code == "unresolved_hole"
    rev = attempt.replace_steps(0, 1, (grounded,), revision=rev)
    with pytest.raises(ValueError, match="goal"):
        attempt.fill_hole(0, ("fx",), revision=rev)
    attempt.fill_hole(0, env.proof, revision=rev)
    assert attempt.check().status == "accepted_locally"
    attempt.rollback()
    with pytest.raises(ValueError):
        attempt.check()


@pytest.mark.parametrize(
    "proof,code",
    [
        (("theorem",), "invisible_reference"),
        (("later",), "invisible_reference"),
        (("fz",), "invisible_reference"),
        (("join",), "stack_underflow"),
        (("fx", "fx", "join"), "disjoint_violation"),
        (("fx", "fy", "widen"), "essential_mismatch"),
        (("fx",), "conclusion_mismatch"),
    ],
)
def test_negative_candidates(proof: tuple[str, ...], code: str) -> None:
    attempt = ProofSession(environment()).start_attempt()
    attempt.replace_steps(0, 7, proof, revision=0)
    result = attempt.check()
    assert result.status == "rejected" and result.diagnostic.code == code


def test_stub_replays_with_external_reference_and_dummy_variables(tmp_path) -> None:
    env = environment()
    p = tmp_path / "theorem.dev.mm"
    for proof, valid in [(env.proof, True), (("fx", "fx", "join"), False)]:
        p.write_text(env.dev_text(proof))
        assert "DEV_STUBBED" in p.read_text()
        run = subprocess.run(
            [sys.executable, "-m", "skfd.verifier.mmverify", str(p)],
            capture_output=True,
        )
        assert (run.returncode == 0) == valid


def test_snapshot_binding_and_open_failure() -> None:
    with pytest.raises(ValueError, match="digest"):
        TheoremSlice.from_verified(SOURCE.encode(), "theorem", verified_sha256="other")
    attempt = ProofSession(environment()).start_attempt()
    attempt.replace_steps(0, 7, (Hole("h", 0, ("bad",)),), revision=0)
    assert attempt.check().diagnostic.code == "invalid_hole_formula"


def test_first_middle_edit_invalidates_all_later_checkpoints() -> None:
    # The same hypothesis occurs on both sides of a checkpoint.
    env = environment()
    attempt = ProofSession(env).start_attempt()
    prefix = ("fx",) * 130
    rev = attempt.replace_steps(0, 7, prefix, revision=0)
    assert attempt.check().diagnostic.code == "final_stack_size"
    attempt.replace_steps(90, 91, ("later",), revision=rev)
    result = attempt.check()
    assert (result.reused_steps, result.checked_steps) == (64, 27)
    assert (result.diagnostic.offset, result.diagnostic.code) == (
        90,
        "invisible_reference",
    )


def test_equal_formula_in_real_step_and_hole_does_not_reuse_open_state() -> None:
    env = environment()
    attempt = ProofSession(env).start_attempt()
    rev = attempt.replace_steps(0, 1, (Hole("h", 0, ("wff", "x")),), revision=0)
    assert attempt.check().status == "open"
    attempt.replace_steps(0, 1, ("fx",), revision=rev)
    result = attempt.check()
    assert result.status == "accepted_locally"
    assert result.reused_steps == 0
    assert (result.snapshot_digest, result.target) == (env.digest, env.target)


def test_sessions_do_not_share_signatures_or_prefixes() -> None:
    left = ProofSession(environment()).start_attempt()
    other = SOURCE.replace("join $a wff x pair z", "join $a wff z pair x").replace(
        "theorem $p |- x pair y", "theorem $p |- y pair x"
    )
    right = ProofSession(environment(other)).start_attempt()
    assert left.check().status == right.check().status == "accepted_locally"
    assert left.check().snapshot_digest != right.check().snapshot_digest


def test_child_attempts_share_only_the_parents_unchanged_prefix() -> None:
    parent = ProofSession(environment()).start_attempt()
    parent.check()
    left = parent.fork(revision=0)
    right = parent.fork(revision=0)
    left.replace_steps(0, 1, ("later",), revision=0)
    assert left.check().diagnostic.code == "invisible_reference"
    assert right.check().reused_steps == parent.check().reused_steps == 7
    left.rollback()
    right.commit(revision=0)
    with pytest.raises(ValueError, match="stale"):
        parent.fork(revision=0)


def test_fork_tracks_edited_and_open_prefix() -> None:
    parent = ProofSession(environment()).start_attempt()
    rev = parent.replace_steps(0, 1, (Hole("h", 0, ("wff", "x")),), revision=0)
    assert parent.check().status == "open"
    with pytest.raises(ValueError, match="stale"):
        parent.fork(revision=0)
    child = parent.fork(revision=rev)
    parent.rollback()
    assert child.check().status == "open"
    child.fill_hole(0, ("fx",), revision=0)
    assert child.check().status == "accepted_locally"


def test_simultaneous_substitution_with_empty_and_repeated_arguments() -> None:
    source = """
    $c T pair $.
    $v x y $.
    fx $f T x $. fy $f T y $.
    empty $a T $.
    build $a T pair x y x $.
    ${ e $e T pair x y x $. use $a T x $. $}
    theorem $p T y $= fy empty fy empty build use $.
    """
    attempt = ProofSession(environment(source)).start_attempt()
    assert attempt.check().status == "accepted_locally"
    # For x := y and y := empty, inserted y survives both occurrences.
    # Change the witness only. The expected and actual formulas have different lengths.
    attempt.replace_steps(3, 4, ("fx",), revision=0)
    diagnostic = attempt.check().diagnostic
    assert diagnostic is not None
    assert (diagnostic.code, diagnostic.expected, diagnostic.actual) == (
        "essential_mismatch",
        ("T", "pair", "y", "y"),
        ("T", "pair", "y", "x", "y"),
    )


def test_budgeted_check_can_resume_but_cannot_publish_partial_proof() -> None:
    from skfd.proof.session import ProofStepLimit

    env = environment()
    attempt = ProofSession(env).start_attempt()
    for budget, offset in [(0, 0), (2, 2), (3, 5)]:
        with pytest.raises(ProofStepLimit) as failure:
            attempt.check(max_checked_steps=budget)
        assert (failure.value.checked_steps, failure.value.next_offset) == (
            budget,
            offset,
        )
        with pytest.raises(ValueError, match="closed local proof"):
            attempt.commit(revision=0)
    result = attempt.check(max_checked_steps=2)
    assert (
        result.status == "accepted_locally"
        and result.reused_steps == 5
        and result.checked_steps == 2
    )
    attempt.commit(revision=0)


def test_zero_step_recheck_cannot_reuse_prior_verdict_without_checkpoint() -> None:
    from skfd.proof.session import ProofStepLimit

    attempt = ProofSession(environment()).start_attempt(reuse_prefix=False)
    assert attempt.check().status == "accepted_locally"
    with pytest.raises(ProofStepLimit):
        attempt.check(max_checked_steps=0)
    with pytest.raises(ValueError, match="closed local proof"):
        attempt.commit(revision=0)


def test_partial_checkpoint_keeps_open_hole_and_invalidates_after_edit() -> None:
    from skfd.proof.session import ProofStepLimit

    attempt = ProofSession(environment()).start_attempt()
    attempt.replace_steps(0, 1, (Hole("h", 0, ("wff", "x")),), revision=0)
    with pytest.raises(ProofStepLimit):
        attempt.check(max_checked_steps=2)
    assert attempt.check(max_checked_steps=5).status == "open"
    attempt.fill_hole(0, ("fx",), revision=1)
    with pytest.raises(ProofStepLimit) as failure:
        attempt.check(max_checked_steps=2)
    assert failure.value.next_offset == 2


def test_suffix_reuse_requires_unchanged_tail_and_complete_closed_stack() -> None:
    from skfd.proof.session import ProofStepLimit

    source = (
        "$c T a b $. seed $a T a $. other $a T b $. "
        "${ h $e T a $. id $a T a $. alias $a T a $. $} "
        "theorem $p T a $= seed alias " + "id " * 190 + "$."
    )
    session = ProofSession(environment(source))
    with pytest.raises(ValueError, match="requires prefix"):
        session.start_attempt(reuse_prefix=False, reuse_suffix=True)
    parent = session.start_attempt(reuse_suffix=True)
    assert parent.check().status == "accepted_locally"
    child = parent.fork(revision=0)
    child.replace_steps(70, 71, ("alias",), revision=0)
    with pytest.raises(ProofStepLimit):
        child.check(max_checked_steps=48)
    result = child.check(max_checked_steps=16)
    assert result.status == "accepted_locally"
    assert (result.checked_steps, result.reused_steps) == (16, 176)
    assert child.check(max_checked_steps=0).status == "accepted_locally"

    for replacement, status in [
        (Hole("h", 0, ("T", "a")), "open"),
        ("other", "rejected"),
    ]:
        branch = parent.fork(revision=0)
        branch.replace_steps(0, 1, (replacement,), revision=0)
        assert branch.check().status == status

    child = parent.fork(revision=0)
    rev = child.replace_steps(70, 71, ("alias",), revision=0)
    child.replace_steps(160, 161, ("unknown",), revision=rev)
    error = child.check().diagnostic
    assert error is not None and (error.offset, error.code) == (
        160,
        "invisible_reference",
    )


def test_matching_stack_top_alone_cannot_reuse_suffix() -> None:
    source = (
        "$c T a b $. seed $a T a $. other $a T b $. "
        "${ h $e T a $. id $a T a $. $} "
        "${ first $e T a $. second $e T a $. pair $a T a $. $} "
        "theorem $p T a $= seed seed " + "id " * 126 + "pair $."
    )
    data = source.encode()
    workspace = ProofWorkspace(
        data,
        verified_sha256=hashlib.sha256(data).hexdigest(),
        helpers={"theorem": {"other"}},
    )
    parent = workspace.session("theorem").start_attempt(reuse_suffix=True)
    assert parent.check().status == "accepted_locally"
    parent.replace_steps(0, 1, ("other",), revision=0)
    diagnostic = parent.check().diagnostic
    assert diagnostic is not None
    assert (diagnostic.offset, diagnostic.code) == (128, "essential_mismatch")


@pytest.mark.parametrize("delta", [-65, -1, 1, 65])
def test_shifted_tail_checkpoints_survive_another_edit(delta: int) -> None:
    # Distinct adjacent aliases keep the first changed offset unambiguous.
    source = (
        "$c T $. seed $a T $. ${ h $e T $. id $a T $. alias $a T $. $} "
        "theorem $p T $= seed " + "id alias " * 224 + "$."
    )
    parent = ProofSession(environment(source)).start_attempt(reuse_suffix=True)
    assert parent.check().status == "accepted_locally"
    start = 73
    stop = start + max(0, -delta)
    steps = ("alias",) * max(0, delta)
    rev = parent.replace_steps(start, stop, steps, revision=0)
    result = parent.check()
    match = ((stop + 63) // 64) * 64 + delta
    assert result.status == "accepted_locally"
    assert result.checked_steps == match - 64
    assert result.checked_steps + result.reused_steps == 449 + delta

    branch = parent.fork(revision=rev)
    offset = 300 + delta
    branch.replace_steps(offset, offset + 1, ("bad",), revision=0)
    error = branch.check().diagnostic
    assert error is not None and (error.offset, error.code) == (
        offset,
        "invisible_reference",
    )


def test_deleting_a_stack_input_reports_the_new_failure_offset() -> None:
    source = (
        "$c T $. seed $a T $. ${ h $e T $. id $a T $. $} "
        "${ x $e T $. y $e T $. pair $a T $. $} "
        "theorem $p T $= seed " + "id " * 69 + "seed " + "id " * 125 + "pair $."
    )
    session = ProofSession(environment(source))
    for reuse in (False, True):
        attempt = session.start_attempt(reuse_suffix=reuse)
        assert attempt.check().status == "accepted_locally"
        attempt.replace_steps(70, 71, (), revision=0)
        result = attempt.check()
        assert result.status == "rejected" and result.diagnostic is not None
        assert (result.diagnostic.offset, result.diagnostic.code) == (
            195,
            "stack_underflow",
        )
