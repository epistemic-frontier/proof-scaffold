"""Bounded serial checking of sibling RPN edits on one fixed parent revision."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, replace
from time import monotonic_ns

from .session import (
    Attempt,
    LocalProofCache,
    LocalResult,
    ProofStepLimit,
    Step,
    _ProofSplice,
    _validate_step_limit,
)


@dataclass(frozen=True)
class ScheduledResult:
    ticket: int
    parent_revision: int
    result: LocalResult
    cache_hit: bool
    shared_cache_hit: bool = False
    backend: str | None = None


class CandidateSubmissionLimit(OverflowError):
    """All tickets allowed over this queue's lifetime have been issued."""


class QueueWaitExpired(TimeoutError):
    """The ticket was consumed before its proof check began."""

    def __init__(
        self, ticket: int, parent_revision: int, budget_ns: int, waited_ns: int
    ):
        self.ticket = ticket
        self.parent_revision = parent_revision
        self.budget_ns = budget_ns
        self.waited_ns = waited_ns
        super().__init__(
            f"ticket {ticket} exceeded its queue wait budget ({waited_ns} >= {budget_ns} ns)"
        )


class CandidateStepLimit(ProofStepLimit):
    def __init__(
        self,
        ticket: int,
        parent_revision: int,
        limit: ProofStepLimit,
        *,
        resumable: bool = False,
    ):
        self.resumable = resumable
        super().__init__(limit.checked_steps, limit.next_offset)
        self.ticket = ticket
        self.parent_revision = parent_revision


@dataclass(frozen=True)
class _PendingCandidate:
    patch: tuple[int, int, tuple[Step, ...]]
    submitted_ns: int
    budget_ns: int | None
    max_checked_steps: int | None


class CandidateQueue:
    """FIFO submissions with queue-local tickets and a revision-local LRU.

    Cancel removes a waiting ticket. Dispatch, parent revision validation and
    result delivery use the session lock. The queue never commits an attempt.
    max_pending bounds waiting tickets. max_submissions bounds all issued tickets.
    """

    def __init__(
        self,
        parent: Attempt,
        *,
        revision: int,
        max_pending: int,
        cache_size: int,
        shared_cache: LocalProofCache | None = None,
        max_submissions: int | None = None,
        max_suspended: int = 0,
        compact_suspended: bool = False,
    ):
        if max_pending < 1 or cache_size < 0:
            raise ValueError(
                "expected a positive pending limit and nonnegative cache size"
            )
        if max_submissions is not None and (
            type(max_submissions) is not int or max_submissions < 0
        ):
            raise ValueError("expected a nonnegative integer submission budget")
        if type(max_suspended) is not int or max_suspended < 0:
            raise ValueError("expected a nonnegative integer suspended limit")
        self._compact_suspended = compact_suspended
        self._max_suspended = max_suspended
        self._suspended: dict[int, Attempt] = {}
        self._max_submissions = max_submissions
        self._parent = parent
        self._lock = parent._session._lock
        with self._lock:
            parent._require_current(revision)
        self._revision = revision
        self._max_pending = max_pending
        self._cache_size = cache_size
        self._shared_cache = shared_cache
        self._graph_version = -1
        self._next_ticket = 0
        self._pending: OrderedDict[int, _PendingCandidate] = OrderedDict()
        self._results: OrderedDict[tuple[Step, ...], LocalResult] = OrderedDict()

    def submit(
        self,
        start: int,
        stop: int,
        steps: tuple[Step, ...],
        *,
        max_queue_wait_ns: int | None = None,
        max_checked_steps: int | None = None,
    ) -> int:
        """Optionally limit monotonic time from submission to dispatch, including lock wait."""
        _validate_step_limit(max_checked_steps)
        if max_queue_wait_ns is not None and (
            type(max_queue_wait_ns) is not int or max_queue_wait_ns < 0
        ):
            raise ValueError("expected a nonnegative integer queue wait budget in ns")
        submitted_ns = monotonic_ns() if max_queue_wait_ns is not None else 0
        with self._lock:
            self._parent._require_current(self._revision)
            if not 0 <= start <= stop <= len(self._parent._proof):
                raise ValueError("invalid patch range")
            if (
                self._max_submissions is not None
                and self._next_ticket >= self._max_submissions
            ):
                raise CandidateSubmissionLimit(
                    f"queue has issued all {self._max_submissions} allowed tickets"
                )
            if len(self._pending) >= self._max_pending:
                raise OverflowError("candidate queue is full")
            ticket = self._next_ticket
            self._pending[ticket] = _PendingCandidate(
                (start, stop, tuple(steps)),
                submitted_ns,
                max_queue_wait_ns,
                max_checked_steps,
            )
            self._next_ticket += 1
            return ticket

    def cancel(self, ticket: int) -> bool:
        with self._lock:
            if self._pending.pop(ticket, None) is not None:
                return True
            child = self._suspended.pop(ticket, None)
            if child is None:
                return False
            child.rollback()
            return True

    def resume(
        self, ticket: int, *, max_checked_steps: int | None = None
    ) -> ScheduledResult:
        """Immediately check a suspended ticket under a fresh step budget."""
        _validate_step_limit(max_checked_steps)
        with self._lock:
            self._parent._require_current(self._revision)
            child = self._suspended.pop(ticket)
            source = child._proof_data
            return self._check(
                ticket,
                child,
                max_checked_steps,
                source if isinstance(source, _ProofSplice) else None,
            )

    def run_next(self) -> ScheduledResult | None:
        with self._lock:
            self._parent._require_current(self._revision)
            if not self._pending:
                return None
            ticket, candidate = self._pending.popitem(last=False)
            if candidate.budget_ns is not None:
                waited = monotonic_ns() - candidate.submitted_ns
                if waited >= candidate.budget_ns:
                    raise QueueWaitExpired(
                        ticket, self._revision, candidate.budget_ns, waited
                    )
            child = self._parent.fork(revision=self._revision)
            child.replace_steps(*candidate.patch, revision=0)
            splice = None
            if (
                self._compact_suspended
                and self._max_suspended
                and candidate.max_checked_steps is not None
            ):
                start, stop, steps = candidate.patch
                # A full replacement already owns the submitted tuple.
                if start or stop < len(self._parent._proof):
                    splice = _ProofSplice(self._parent._proof, start, stop, steps)
            return self._check(ticket, child, candidate.max_checked_steps, splice)

    def _check(
        self,
        ticket: int,
        child: Attempt,
        max_checked_steps: int | None,
        splice: _ProofSplice | None,
    ) -> ScheduledResult:
        try:
            # Distinct descriptions of the same edit have the same complete
            # RPN tuple. Hole tag, revision and formula participate in equality.
            workspace = self._parent._session._workspace
            if (
                workspace is not None
                and self._graph_version != workspace._graph_version
            ):
                self._results.clear()
                self._graph_version = workspace._graph_version
            key = child._proof if self._cache_size else None
            previous = self._results.get(key) if key is not None else None
            if key is not None and previous is not None:
                self._results.move_to_end(key)
                return ScheduledResult(
                    ticket,
                    self._revision,
                    replace(previous, checked_steps=0, reused_steps=0),
                    True,
                    backend="cache",
                )
            # An unbudgeted queue child is always rolled back after its verdict.
            child._terminal_check = max_checked_steps is None
            result, shared_hit = child._check_with_cache(
                self._shared_cache, max_checked_steps
            )
            if key is not None:
                self._results[key] = result
                if len(self._results) > self._cache_size:
                    self._results.popitem(last=False)
            return ScheduledResult(
                ticket,
                self._revision,
                result,
                False,
                shared_hit,
                child.last_check_backend,
            )
        except ProofStepLimit as error:
            resumable = child._reuse and len(self._suspended) < self._max_suspended
            if resumable:
                if splice is not None:
                    child._proof_data = splice
                self._suspended[ticket] = child
            raise CandidateStepLimit(
                ticket, self._revision, error, resumable=resumable
            ) from error
        finally:
            if ticket not in self._suspended:
                child.rollback()
