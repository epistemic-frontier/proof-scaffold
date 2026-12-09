from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from skfd.proof.scheduler import CandidateQueue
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
        assert diag and (diag.code, diag.rule, diag.offset) == (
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
    with pytest.raises(ValueError, match="dependency_cycle"):
        other.commit(revision=1)
    assert ws.session("B").proof_tokens == ("ax",)
    queue.submit(0, 1, ("A",))
    second = queue.run_next()
    assert (
        second
        and second.result.diagnostic
        and second.result.diagnostic.code == "dependency_cycle"
    )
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
