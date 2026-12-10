from __future__ import annotations

import pytest

from skfd.proof.scheduler import CandidateQueue
from skfd.proof.session import Hole, ProofSession
from tests.feature.test_incremental_attempt import environment


def test_duplicate_content_and_cancelled_ticket() -> None:
    env = environment()
    parent = ProofSession(env).start_attempt()
    queue = CandidateQueue(parent, revision=0, max_pending=3, cache_size=2)
    first = queue.submit(6, 7, ())
    cancelled = queue.submit(0, 7, env.proof)
    duplicate = queue.submit(5, 7, env.proof[5:6])
    with pytest.raises(OverflowError):
        queue.submit(0, 0, ())
    assert queue.cancel(cancelled)
    assert not queue.cancel(cancelled)
    result = queue.run_next()
    cached = queue.run_next()
    assert (result.ticket, cached.ticket) == (first, duplicate)
    assert not result.cache_hit and cached.cache_hit
    assert cached.result.diagnostic == result.result.diagnostic
    assert cached.result.status == "rejected" and cached.result.checked_steps == 0
    assert queue.run_next() is None


def test_cache_is_revision_scoped_and_never_certifies_a_commit() -> None:
    parent = ProofSession(environment()).start_attempt()
    queue = CandidateQueue(parent, revision=0, max_pending=2, cache_size=1)
    for _ in range(2):
        queue.submit(0, 0, ())
    assert queue.run_next().result.status == "accepted_locally"
    parent.replace_steps(0, 1, ("later",), revision=0)
    with pytest.raises(ValueError, match="stale"):
        queue.run_next()
    with pytest.raises(ValueError, match="stale"):
        queue.submit(0, 1, ("fx",))
    with pytest.raises(ValueError):
        parent.commit(revision=1)


def test_hole_identity_and_lru_eviction() -> None:
    env = environment()
    parent = ProofSession(env).start_attempt()
    queue = CandidateQueue(parent, revision=0, max_pending=1, cache_size=2)
    holes = [
        Hole("h", 0, env.conclusion),
        Hole("h", 1, env.conclusion),
        Hole("h", 0, env.conclusion),
        Hole("other", 0, env.conclusion),
        Hole("h", 1, env.conclusion),
    ]
    for hole, hit in zip(holes, [False, False, True, False, False], strict=True):
        queue.submit(0, len(env.proof), (hole,))
        item = queue.run_next()
        assert item.cache_hit == hit and item.result.status == "open"
    queue.submit(0, len(env.proof), env.proof)
    item = queue.run_next()
    assert not item.cache_hit and item.result.status == "accepted_locally"


def test_bad_patch_and_stale_base() -> None:
    session = ProofSession(environment())
    parent = session.start_attempt()
    queue = CandidateQueue(parent, revision=0, max_pending=1, cache_size=0)
    with pytest.raises(ValueError):
        queue.submit(-1, 0, ())
    queue.submit(0, 0, ())
    winner = session.start_attempt()
    winner.check()
    winner.commit(revision=0)
    with pytest.raises(ValueError, match="stale"):
        queue.run_next()


def test_response_is_bound_to_edited_parent_and_roll_back_closes_queue() -> None:
    parent = ProofSession(environment()).start_attempt()
    rev = parent.replace_steps(0, 1, ("later",), revision=0)
    queue = CandidateQueue(parent, revision=rev, max_pending=1, cache_size=0)
    queue.submit(0, 0, ())
    first = queue.run_next()
    assert (
        first.parent_revision == rev
        and first.result.diagnostic.code == "invisible_reference"
    )
    queue.submit(0, 0, ())
    second = queue.run_next()
    assert not second.cache_hit and second.result.checked_steps > 0
    assert not queue.cancel(first.ticket)
    parent.rollback()
    with pytest.raises(ValueError, match="closed"):
        queue.run_next()


@pytest.mark.parametrize("pending,capacity", [(0, 1), (1, -1)])
def test_queue_limits(pending: int, capacity: int) -> None:
    parent = ProofSession(environment()).start_attempt()
    with pytest.raises(ValueError):
        CandidateQueue(parent, revision=0, max_pending=pending, cache_size=capacity)


def test_queue_reports_checkpoint_shared_and_queue_local_hits_separately() -> None:
    from skfd.proof.session import LocalProofCache

    env = environment()
    shared = LocalProofCache(4)
    first_parent = ProofSession(env).start_attempt()
    assert first_parent.check().status == "accepted_locally"
    queue = CandidateQueue(
        first_parent, revision=0, max_pending=1, cache_size=1, shared_cache=shared
    )
    queue.submit(0, 0, ())
    checkpoint = queue.run_next()
    assert checkpoint and checkpoint.result.checked_steps == 0
    assert not checkpoint.cache_hit and not checkpoint.shared_cache_hit
    # The trailing comment changes the artifact digest only.
    from tests.feature.test_incremental_attempt import SOURCE

    new = environment(SOURCE + " $( another snapshot $)")
    second = CandidateQueue(
        ProofSession(new).start_attempt(),
        revision=0,
        max_pending=2,
        cache_size=1,
        shared_cache=shared,
    )
    for _ in range(2):
        second.submit(0, 0, ())
    hit = second.run_next()
    assert hit and hit.shared_cache_hit and not hit.cache_hit
    assert (
        hit.result.reused_steps == len(env.proof)
        and hit.result.snapshot_digest == new.digest
    )
    duplicate = second.run_next()
    assert duplicate and duplicate.cache_hit and not duplicate.shared_cache_hit
    assert duplicate.result.checked_steps == duplicate.result.reused_steps == 0


def test_shared_hit_rechecks_graph_after_queue_verdict_invalidation() -> None:
    from skfd.proof.session import LocalProofCache
    from tests.feature.test_dependency_workspace import workspace

    ws = workspace()
    queue = CandidateQueue(
        ws.session("A").start_attempt(),
        revision=0,
        max_pending=1,
        cache_size=1,
        shared_cache=LocalProofCache(2),
    )
    queue.submit(0, 1, ("B",))
    first = queue.run_next()
    assert first and first.result.status == "accepted_locally"
    edit = ws.session("B").start_attempt()
    edit.replace_steps(0, 1, ("A",), revision=0)
    assert edit.check().status == "accepted_locally"
    edit.commit(revision=1)
    queue.submit(0, 1, ("B",))
    stale = queue.run_next()
    assert stale and stale.shared_cache_hit and not stale.cache_hit
    assert stale.result.status == "rejected" and stale.result.checked_steps == 0
    assert (
        stale.result.diagnostic and stale.result.diagnostic.code == "dependency_cycle"
    )


@pytest.mark.parametrize("cache_size", [0, 1])
def test_queue_wait_expiry_precedes_fork_and_cached_verdict(
    monkeypatch: pytest.MonkeyPatch, cache_size: int
) -> None:
    from skfd.proof import scheduler
    from skfd.proof.session import LocalProofCache

    now = 100
    monkeypatch.setattr(scheduler, "monotonic_ns", lambda: now)
    parent = ProofSession(environment()).start_attempt()
    queue = CandidateQueue(
        parent,
        revision=0,
        max_pending=2,
        cache_size=cache_size,
        shared_cache=LocalProofCache(1),
    )
    queue.submit(0, 0, ())
    assert queue.run_next().result.status == "accepted_locally"
    expired = queue.submit(0, 0, (), max_queue_wait_ns=10)
    live = queue.submit(0, 0, (), max_queue_wait_ns=11)
    now += 10
    with monkeypatch.context() as patch:
        patch.setattr(
            parent, "fork", lambda **_: pytest.fail("expired ticket reached fork")
        )
        with pytest.raises(scheduler.QueueWaitExpired) as error:
            queue.run_next()
    assert (
        error.value.ticket,
        error.value.parent_revision,
        error.value.budget_ns,
        error.value.waited_ns,
    ) == (expired, 0, 10, 10)
    assert not queue.cancel(expired)
    result = queue.run_next()
    assert result.ticket == live and result.result.status == "accepted_locally"
    assert queue.run_next() is None


def test_queue_wait_budget_cancellation_and_stale_revision() -> None:
    parent = ProofSession(environment()).start_attempt()
    queue = CandidateQueue(parent, revision=0, max_pending=1, cache_size=0)
    with pytest.raises(ValueError, match="budget"):
        queue.submit(0, 0, (), max_queue_wait_ns=-1)
    first = queue.submit(0, 0, (), max_queue_wait_ns=0)
    assert first == 0 and queue.cancel(first) and queue.run_next() is None
    queue.submit(0, 0, (), max_queue_wait_ns=0)
    parent.rollback()
    with pytest.raises(ValueError, match="stale"):
        queue.run_next()


def test_wait_budget_stops_at_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    from skfd.proof import scheduler

    parent = ProofSession(environment()).start_attempt()
    queue = CandidateQueue(parent, revision=0, max_pending=1, cache_size=0)
    # Exactly two clock reads, one at submission and one at dispatch.
    ticks = iter([100, 109])
    monkeypatch.setattr(scheduler, "monotonic_ns", lambda: next(ticks))
    queue.submit(0, 0, (), max_queue_wait_ns=10)
    assert queue.run_next().result.status == "accepted_locally"
    queue.submit(0, 0, ())
    assert queue.run_next().result.status == "accepted_locally"


def test_step_limit_is_ticket_local_and_does_not_cache_partial_results() -> None:
    from skfd.proof.scheduler import CandidateStepLimit
    from skfd.proof.session import LocalProofCache

    parent = ProofSession(environment()).start_attempt()
    shared = LocalProofCache(2)
    q = CandidateQueue(
        parent, revision=0, max_pending=2, cache_size=2, shared_cache=shared
    )
    with pytest.raises(ValueError, match="step budget"):
        q.submit(0, 0, (), max_checked_steps=-1)
    first = q.submit(0, 0, (), max_checked_steps=6)
    second = q.submit(0, 0, (), max_checked_steps=7)
    with pytest.raises(CandidateStepLimit) as failure:
        q.run_next()
    assert (
        failure.value.ticket,
        failure.value.parent_revision,
        failure.value.checked_steps,
        failure.value.next_offset,
    ) == (first, 0, 6, 6)
    normal = q.run_next()
    assert normal.ticket == second and normal.result.checked_steps == 7
    assert not normal.cache_hit and not normal.shared_cache_hit
    q.submit(0, 0, (), max_checked_steps=0)
    assert q.run_next().cache_hit
    q2 = CandidateQueue(
        parent, revision=0, max_pending=1, cache_size=0, shared_cache=shared
    )
    q2.submit(0, 0, (), max_checked_steps=0)
    assert q2.run_next().shared_cache_hit


def test_last_budgeted_step_can_return_a_real_diagnostic() -> None:
    q = CandidateQueue(
        ProofSession(environment()).start_attempt(),
        revision=0,
        max_pending=1,
        cache_size=0,
    )
    q.submit(1, 2, ("unknown",), max_checked_steps=2)
    result = q.run_next().result
    assert result.status == "rejected" and result.checked_steps == 2
    assert result.diagnostic and result.diagnostic.offset == 1


def test_submission_budget_counts_issued_tickets_even_after_cancel_or_delivery() -> (
    None
):
    from skfd.proof.scheduler import CandidateSubmissionLimit

    parent = ProofSession(environment()).start_attempt()
    queue = CandidateQueue(
        parent, revision=0, max_pending=1, cache_size=1, max_submissions=3
    )
    with pytest.raises(ValueError, match="invalid patch"):
        queue.submit(-1, 0, ())
    assert queue.submit(0, 0, ()) == 0
    with pytest.raises(OverflowError, match="queue is full"):
        queue.submit(0, 0, ())
    assert queue.cancel(0)
    assert queue.submit(0, 0, ()) == 1
    assert queue.run_next().result.status == "accepted_locally"
    assert queue.submit(0, 0, ()) == 2
    with pytest.raises(CandidateSubmissionLimit):
        queue.submit(0, 0, ())
    assert queue.run_next().cache_hit
    with pytest.raises(CandidateSubmissionLimit):
        queue.submit(0, 0, ())
    assert queue.run_next() is None


@pytest.mark.parametrize("budget", [-1, True, 0.5])
def test_invalid_submission_budget(budget: object) -> None:
    parent = ProofSession(environment()).start_attempt()
    with pytest.raises(ValueError, match="submission budget"):
        CandidateQueue(
            parent, revision=0, max_pending=1, cache_size=0, max_submissions=budget
        )


def test_zero_submission_budget() -> None:
    from skfd.proof.scheduler import CandidateSubmissionLimit

    parent = ProofSession(environment()).start_attempt()
    queue = CandidateQueue(
        parent, revision=0, max_pending=1, cache_size=0, max_submissions=0
    )
    with pytest.raises(CandidateSubmissionLimit):
        queue.submit(0, 0, ())


def test_bounded_resume_preserves_ticket_and_counts_only_new_work() -> None:
    from skfd.proof.scheduler import CandidateStepLimit

    parent = ProofSession(environment()).start_attempt()
    queue = CandidateQueue(
        parent,
        revision=0,
        max_pending=2,
        cache_size=0,
        max_submissions=2,
        max_suspended=1,
    )
    first, second = [queue.submit(0, 0, (), max_checked_steps=2) for _ in range(2)]
    for ticket, resumable in [(first, True), (second, False)]:
        with pytest.raises(CandidateStepLimit) as stopped:
            queue.run_next()
        assert (stopped.value.ticket, stopped.value.resumable) == (ticket, resumable)
    with pytest.raises(KeyError):
        queue.resume(second)
    with pytest.raises(ValueError):
        queue.resume(first, max_checked_steps=-1)
    with pytest.raises(CandidateStepLimit) as again:
        queue.resume(first, max_checked_steps=2)
    assert (again.value.resumable, again.value.next_offset) == (True, 4)
    done = queue.resume(first)
    assert done.ticket == first and done.result.status == "accepted_locally"
    assert done.result.checked_steps == 3
    assert not queue.cancel(first)


def test_can_cancel_suspended_ticket_after_parent_becomes_stale() -> None:
    from skfd.proof.scheduler import CandidateStepLimit

    parent = ProofSession(environment()).start_attempt()
    queue = CandidateQueue(
        parent, revision=0, max_pending=1, cache_size=0, max_suspended=1
    )
    ticket = queue.submit(0, 0, (), max_checked_steps=1)
    with pytest.raises(CandidateStepLimit):
        queue.run_next()
    parent.replace_steps(0, 0, (), revision=0)
    with pytest.raises(ValueError, match="stale"):
        queue.resume(ticket)
    assert queue.cancel(ticket)
    assert not queue.cancel(ticket)


def test_shared_cache_hashes_each_resumed_proof_revision_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from skfd.proof import session
    from skfd.proof.scheduler import CandidateStepLimit

    parent = ProofSession(environment()).start_attempt()
    shared = session.LocalProofCache(2)
    queue = CandidateQueue(
        parent,
        revision=0,
        max_pending=1,
        max_suspended=1,
        cache_size=0,
        shared_cache=shared,
    )
    hashes = []
    original = session._proof_hash

    def recording_hash(steps: tuple[session.Step, ...]) -> str:
        hashes.append(steps)
        return original(steps)

    monkeypatch.setattr(session, "_proof_hash", recording_hash)
    ticket = queue.submit(0, 0, (), max_checked_steps=1)
    with pytest.raises(CandidateStepLimit):
        queue.run_next()
    with pytest.raises(CandidateStepLimit):
        queue.resume(ticket, max_checked_steps=1)
    assert queue.resume(ticket).result.status == "accepted_locally"
    assert len(hashes) == 1
    parent.check(cache=shared)
    parent.replace_steps(0, 1, ("unknown",), revision=0)
    assert parent.check(cache=shared).status == "rejected"
    assert hashes[-1] != hashes[0]


def test_compact_suspension_restores_partial_edit_and_releases_without_rebuild(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from skfd.proof.scheduler import CandidateStepLimit
    from skfd.proof.session import _ProofSplice

    env = environment()
    parent = ProofSession(env).start_attempt()
    queue = CandidateQueue(
        parent,
        revision=0,
        max_pending=1,
        max_suspended=2,
        compact_suspended=True,
        cache_size=1,
    )
    materialized = []
    original = _ProofSplice.materialize

    def track(splice: _ProofSplice) -> tuple[str | Hole, ...]:
        result = original(splice)
        materialized.append(result)
        return result

    monkeypatch.setattr(_ProofSplice, "materialize", track)
    for _ in range(2):
        ticket = queue.submit(6, 7, (), max_checked_steps=1)
        with pytest.raises(CandidateStepLimit):
            queue.run_next()
    assert queue.cancel(ticket)
    assert not materialized
    with pytest.raises(CandidateStepLimit):
        queue.resume(0, max_checked_steps=1)
    result = queue.resume(0).result
    assert result.status == "rejected" and result.checked_steps == 4
    assert materialized == [env.proof[:-1]] * 2
    queue.submit(6, 7, ())
    assert queue.run_next().cache_hit
