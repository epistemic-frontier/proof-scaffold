from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from skfd.proof.scheduler import CandidateQueue
from skfd.proof.session import DependencyCycleDiagnostic
from skfd.proof.workspace import ProofWorkspace

DATA = b"$c t $. ax $a t $. A $p t $= ax $. B $p t $= ax $. C $p t $= B $."


def workspace() -> ProofWorkspace:
    return ProofWorkspace(
        DATA,
        verified_sha256=hashlib.sha256(DATA).hexdigest(),
        helpers={"A": {"A", "B", "C"}, "B": {"A", "C"}},
    )


def test_transitive_and_self_cycles() -> None:
    ws = workspace()
    for target, helper in [("B", "C"), ("A", "A")]:
        attempt = ws.session(target).start_attempt()
        attempt.replace_steps(0, 1, (helper,), revision=0)
        diag = attempt.check().diagnostic
        assert isinstance(diag, DependencyCycleDiagnostic)
        assert diag.path == (
            (target, target) if target == helper else (target, helper, target)
        )
        assert (diag.code, diag.rule, diag.offset) == (
            "dependency_cycle",
            helper,
            0,
        )


def test_commit_rechecks_edges_and_invalidates_candidate_cache() -> None:
    ws = workspace()
    a = ws.session("A").start_attempt()
    b = ws.session("B").start_attempt()
    queue = CandidateQueue(b, revision=0, max_pending=2, cache_size=2)
    queue.submit(0, 1, ("A",))
    first = queue.run_next()
    assert first and first.result.status == "accepted_locally"
    other = b.fork(revision=0)
    other.replace_steps(0, 1, ("A",), revision=0)
    assert other.check().status == "accepted_locally"
    a.replace_steps(0, 1, ("C",), revision=0)
    assert a.check().status == "accepted_locally"
    a.commit(revision=1)
    with pytest.raises(ValueError, match="dependency_cycle") as failure:
        other.commit(revision=1)
    diagnostic = failure.value.args[0]
    assert isinstance(diagnostic, DependencyCycleDiagnostic)
    assert diagnostic.path == ("B", "A", "C", "B")
    assert ws.session("B").proof_tokens == ("ax",)
    queue.submit(0, 1, ("A",))
    second = queue.run_next()
    assert (
        second
        and second.result.diagnostic
        and second.result.diagnostic.code == "dependency_cycle"
    )
    assert second.result.diagnostic == diagnostic
    undo = ws.session("A").start_attempt()
    undo.replace_steps(0, 1, ("ax",), revision=0)
    assert undo.check().status == "accepted_locally"
    undo.commit(revision=1)
    assert other.check().status == "accepted_locally"
    other.commit(revision=1)
    assert ws.session("B").proof_tokens == ("A",)


def test_simultaneous_opposite_edges_commit_only_one() -> None:
    ws = workspace()
    ready = Barrier(2)

    def edit(target: str, helper: str) -> bool:
        attempt = ws.session(target).start_attempt()
        attempt.replace_steps(0, 1, (helper,), revision=0)
        assert attempt.check().status == "accepted_locally"
        ready.wait(timeout=5)
        try:
            attempt.commit(revision=1)
        except ValueError as error:
            assert "dependency_cycle" in str(error)
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        left = pool.submit(edit, "A", "B")
        right = pool.submit(edit, "B", "A")
        assert left.result() != right.result()
    assert (ws.session("A").proof_tokens, ws.session("B").proof_tokens) in [
        (("B",), ("ax",)),
        (("ax",), ("A",)),
    ]


def test_reaudit_unchanged_export_before_publishing_helper() -> None:
    from skfd.proof.dependency_policy import ForbiddenDependency

    source = DATA + b" D $p t $= C $."
    rules = {"D": {"A"}}
    ws = ProofWorkspace(
        source,
        verified_sha256=hashlib.sha256(source).hexdigest(),
        helpers={"B": {"A"}, "C": {"ax"}},
        forbidden_dependencies=rules,
    )
    rules["D"].clear()
    change = ws.session("B").start_attempt()
    change.replace_steps(0, 1, ("A",), revision=0)
    assert change.check().status == "accepted_locally"
    with pytest.raises(ForbiddenDependency) as failure:
        change.commit(revision=1)
    assert failure.value.path == ("D", "C", "B", "A")
    assert ws.emit_full() == source
    detach = ws.session("C").start_attempt()
    detach.replace_steps(0, 1, ("ax",), revision=0)
    assert detach.check().status == "accepted_locally"
    detach.commit(revision=1)
    change.commit(revision=1)
    assert ws.session("B").proof_tokens == ("A",)
    attach = ws.session("C").start_attempt()
    attach.replace_steps(0, 1, ("B",), revision=0)
    assert attach.check().status == "accepted_locally"
    with pytest.raises(ForbiddenDependency) as failure:
        attach.commit(revision=1)
    assert failure.value.path == ("D", "C", "B", "A")


@pytest.mark.parametrize(
    ("rules", "reason"),
    [
        ({"C": {"ax"}}, "C -> B -> ax"),
        ({"C": {"missing"}}, "unknown forbidden assertion"),
        ({"ax": {"B"}}, "unknown policy theorem"),
    ],
)
def test_policy_validates_the_verified_base(
    rules: dict[str, set[str]], reason: str
) -> None:
    with pytest.raises(ValueError, match=reason):
        ProofWorkspace(
            DATA,
            verified_sha256=hashlib.sha256(DATA).hexdigest(),
            helpers={},
            forbidden_dependencies=rules,
        )


def test_merged_graph_enforces_policy_after_other_attempt_commits() -> None:
    from skfd.proof.dependency_policy import ForbiddenDependency

    ws = ProofWorkspace(
        DATA,
        verified_sha256=hashlib.sha256(DATA).hexdigest(),
        helpers={"A": {"B"}, "B": {"C"}, "C": {"ax"}},
        forbidden_dependencies={"A": {"C"}},
    )
    # Detach C from B so both candidate edges are acyclic.
    detach = ws.session("C").start_attempt()
    detach.replace_steps(0, 1, ("ax",), revision=0)
    assert detach.check().status == "accepted_locally"
    detach.commit(revision=1)
    a = ws.session("A").start_attempt()
    b = ws.session("B").start_attempt()
    for attempt, helper in [(a, "B"), (b, "C")]:
        attempt.replace_steps(0, 1, (helper,), revision=0)
        assert attempt.check().status == "accepted_locally"
    a.commit(revision=1)
    with pytest.raises(ForbiddenDependency) as failure:
        b.commit(revision=1)
    assert failure.value.path == ("A", "B", "C")
    assert ws.session("B").proof_tokens == ("ax",)


def test_shortest_cycle_and_equal_length_tie_break_at_real_proof_offset() -> None:
    from dataclasses import asdict

    data = b"""$c t $. ax $a t $.
    ${ x $e t $. y $e t $. join $a t $. $}
    T $p t $= ax $. X $p t $= T $. Y $p t $= T $.
    branch $p t $= Y X join $. along $p t $= branch $."""
    ws = ProofWorkspace(
        data,
        verified_sha256=hashlib.sha256(data).hexdigest(),
        helpers={"T": {"along", "branch", "join"}},
    )
    attempt = ws.session("T").start_attempt()
    attempt.replace_steps(0, 1, ("along", "branch", "join"), revision=0)
    diag = attempt.check().diagnostic
    assert isinstance(diag, DependencyCycleDiagnostic)
    assert (diag.rule, diag.offset) == ("branch", 1)
    assert asdict(diag)["path"] == ("T", "branch", "X", "T")


def test_deep_cycle_witness_is_iterative() -> None:
    depth = 1500
    names = [f"h{i}" for i in range(depth)]
    chain = "".join(
        f"{callee} $p t $= {caller} $. "
        for caller, callee in zip(["T", *names[:-1]], names, strict=True)
    )
    data = ("$c t $. ax $a t $. T $p t $= ax $. " + chain).encode()
    ws = ProofWorkspace(
        data,
        verified_sha256=hashlib.sha256(data).hexdigest(),
        helpers={"T": {names[-1]}},
    )
    attempt = ws.session("T").start_attempt()
    attempt.replace_steps(0, 1, (names[-1],), revision=0)
    diag = attempt.check().diagnostic
    assert isinstance(diag, DependencyCycleDiagnostic)
    assert diag.path == ("T", *reversed(names), "T")


@pytest.mark.parametrize("shared", [False, True])
@pytest.mark.parametrize(
    "initial_cycle", [False, True], ids=["add-cycle", "remove-cycle"]
)
def test_resume_checks_current_graph_for_edges_in_retained_prefix(
    shared: bool, initial_cycle: bool
) -> None:
    from skfd.proof.scheduler import CandidateStepLimit
    from skfd.proof.session import LocalProofCache

    source = (
        b"$c t $. ax $a t $. ${ h $e t $. identity $a t $. $} "
        b"A $p t $= ax identity $. B $p t $= "
        + (b"A" if initial_cycle else b"ax")
        + b" $."
    )
    ws = ProofWorkspace(
        source,
        verified_sha256=hashlib.sha256(source).hexdigest(),
        helpers={"A": {"B"}, "B": {"ax", "A"}},
    )
    parent = ws.session("A").start_attempt()
    queue = CandidateQueue(
        parent,
        revision=0,
        max_pending=2,
        cache_size=1,
        max_suspended=1,
        shared_cache=LocalProofCache(1) if shared else None,
    )
    # Suspend just after reading B. A duplicate seeds the old graph verdict.
    ticket = queue.submit(0, 1, ("B",), max_checked_steps=1)
    queue.submit(0, 1, ("B",))
    with pytest.raises(CandidateStepLimit) as stopped:
        queue.run_next()
    assert stopped.value.resumable and stopped.value.next_offset == 1
    before = queue.run_next()
    assert before and before.result.status == (
        "rejected" if initial_cycle else "accepted_locally"
    )

    edit = ws.session("B").start_attempt()
    edit.replace_steps(0, 1, ("ax" if initial_cycle else "A",), revision=0)
    assert edit.check().status == "accepted_locally"
    edit.commit(revision=1)

    resumed = queue.resume(ticket, max_checked_steps=0 if shared else 1)
    fresh = ws.session("A").start_attempt(reuse_prefix=False)
    fresh.replace_steps(0, 1, ("B",), revision=0)
    expected = fresh.check()
    assert resumed.result.diagnostic == expected.diagnostic
    assert (
        resumed.result.status
        == expected.status
        == ("accepted_locally" if initial_cycle else "rejected")
    )
    assert not resumed.cache_hit and resumed.shared_cache_hit == shared
    assert resumed.result.checked_steps == (0 if shared else 1)
    if not initial_cycle:
        diag = resumed.result.diagnostic
        assert isinstance(diag, DependencyCycleDiagnostic)
        assert (diag.path, diag.rule, diag.offset) == (("A", "B", "A"), "B", 0)
    assert ws.session("A").proof_tokens == ("ax", "identity")


def test_patch_counts_keep_repeated_edges_and_isolate_sibling_edits() -> None:
    from skfd.proof.session import Hole

    source = (
        b"$c t $. old $a t $. new $a t $. "
        b"${ x $e t $. y $e t $. join $a t $. $} A $p t $= old old join $."
    )
    ws = ProofWorkspace(
        source,
        verified_sha256=hashlib.sha256(source).hexdigest(),
        helpers={"A": {"new"}},
    )
    parent = ws.session("A").start_attempt()
    assert parent.check().status == "accepted_locally"
    child = parent.fork(revision=0)
    sibling = parent.fork(revision=0)
    child.replace_steps(0, 1, (Hole("one", 1, ("t",)),), revision=0)
    assert child.check().status == "open"
    child.fill_hole(0, ("new",), revision=1)
    assert child.check().status == "accepted_locally"
    assert child._dependencies == {"old", "new", "join"}
    child.replace_steps(1, 2, ("new",), revision=2)
    assert child.check().status == "accepted_locally"
    assert child._dependencies == {"new", "join"}
    assert sibling.check().status == "accepted_locally"
    assert sibling._dependencies == {"old", "join"}
    # Full replacement discards any incremental index.
    child.replace_steps(0, 3, ("old",), revision=3)
    assert child.check().status == "accepted_locally"
    child.commit(revision=4)
    assert ws._edges["A"] == {"old"}
