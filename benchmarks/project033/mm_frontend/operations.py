"""R25 adapters for frozen sources, configured rules and private proof windows."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from importlib import import_module
from typing import Literal, NamedTuple, Protocol, cast

from skfd.analysis._calls import DecodeError, Input, call_backend
from skfd.analysis.snapshot import CallRow
from skfd.proof._packed import DvSpec, RuleRow, frame_tables
from skfd.proof.session import (
    Attempt,
    Checkpoint,
    Diagnostic,
    Hole,
    LocalResult,
    ProofStepLimit,
    Step,
    attempt_backend,
)
from skfd.proof.slice import Formula, TheoremSlice

from . import Plan, Resolver

Words = list[int]
Point = tuple[int, list[Words], bool]
Fault = tuple[str, int, Words, Words]
Status = Literal["accepted_locally", "open", "rejected", "budget", "converged"]


class Machine(Protocol):
    def run(
        self,
        initial: Point,
        total: int,
        window: tuple[Words, dict[int, Words | None]],
        suffix: list[Point],
        record: bool,
    ) -> tuple[Status, int, Fault | None, list[Point]]: ...


class Engine(Protocol):
    def check_native(
        self, entry: bytes, policy: Resolver, audit: bool
    ) -> tuple[list[int], bytes]: ...
    def count_calls(self, batch: list[Input]) -> list[list[tuple[str, int]]]: ...
    def EditMachine(
        self,
        hyps: list[Words | None],
        rules: list[RuleRow | None],
        goal: Words,
        constants: set[int],
        typed: set[int],
        dv: DvSpec | None,
    ) -> Machine: ...


def engine() -> Engine:
    return cast(Engine, import_module("skfd_analysis_baseline"))


class Counts(NamedTuple):
    proofs: int
    named: int
    calls: int
    saves: int
    recalls: int
    max_stack: int
    max_saved: int


def replay(plan: Plan, *, audit: bool = False) -> tuple[Counts, bytes]:
    """Check this frozen stream. Never promote the result to a verified digest."""
    backend = engine()
    counts, rows = plan._run(
        lambda raw, resolve: backend.check_native(raw, resolve, audit)
    )
    return Counts(*counts), rows


def decode(batch: list[Input]) -> list[CallRow]:
    try:
        rows = engine().count_calls(batch)
    except ValueError as exc:
        if len(exc.args) != 3:
            raise
        index, reason, offset = exc.args
        # The walker reports a byte in the concatenated code. Restore the
        # original public diagnostic only on this exceptional path.
        chunks = batch[index][1]
        if reason == "invalid compressed proof encoding" and chunks:
            ch = "".join(chunks).encode()[offset:].decode()[:1]
            if "U" <= ch <= "Y":
                reason = "incomplete compressed proof index"
            else:
                reason = f"invalid compressed proof character or placement: {ch}"
        raise DecodeError(index, reason) from exc
    return [(tuple(k for k, _ in row), tuple(n for _, n in row)) for row in rows]


class Binding:
    """A frame table belongs to the immutable environment of one attempt."""

    def __init__(self, env: TheoremSlice) -> None:
        symbols, labels, hyps, rules, goal, dv = frame_tables(env)
        self.symbols = symbols
        self.names = list(symbols)
        self.labels = labels
        self.machine = engine().EditMachine(
            hyps,
            rules,
            goal,
            {symbols[t] for t in env.constants},
            {symbols[h.formula[1]] for h in env.hypotheses.values() if h.kind == "$f"},
            dv,
        )

    def point(self, position: int, cp: Checkpoint) -> Point:
        stack, opened = cp
        return position, [[self.symbols[t] for t in expr] for expr in stack], opened

    def window(
        self, proof: tuple[Step, ...], start: int, end: int
    ) -> tuple[Words, dict[int, Words | None]]:
        codes: Words = []
        holes: dict[int, Words | None] = {}
        for i in range(start, end):
            step = proof[i]
            if isinstance(step, Hole):
                holes[i - start] = (
                    None
                    if step.expected is None
                    else [self.symbols.get(t, len(self.symbols)) for t in step.expected]
                )
                codes.append(len(self.labels))
            else:
                codes.append(self.labels.get(step, len(self.labels)))
        return codes, holes

    def formula(self, ids: Words) -> Formula:
        return tuple(self.names[j] for j in ids)


class OperationAttempt(Attempt):
    """Only execution crosses into Rust. Attempt still enforces all edit guards."""

    _binding: Binding | None = None

    def commit(self, *, revision: int) -> None:
        super().commit(revision=revision)
        self._binding = None

    def rollback(self) -> None:
        super().rollback()
        self._binding = None

    def _first_end(self, matches: list[int], end: int) -> int:
        return matches[0] if matches else end

    def _check_rpn(self, max_checked_steps: int | None) -> LocalResult:
        self.last_check_backend = "native"
        env = self._session.environment
        if self._binding is None:
            self._binding = Binding(env)
        b = self._binding
        proof = self._proof
        start = max(self._points)
        end = (
            len(proof)
            if max_checked_steps is None
            else min(len(proof), start + max_checked_steps)
        )
        suffix = self._suffix
        matches = (
            []
            if suffix is None
            else sorted(i for i in suffix[1] if start < i <= end and i >= suffix[0])
        )
        # Encode only up to the first comparable checkpoint. On a miss, run
        # the rest in one batch. Never confuse this cut with the caller's limit.
        stop = self._first_end(matches, end)
        pos = start
        checked = 0
        while True:
            points = (
                []
                if suffix is None
                else [b.point(i, suffix[1][i]) for i in matches if pos < i <= stop]
            )
            status, count, fault, saved = b.machine.run(
                b.point(pos, self._points[pos]),
                len(proof),
                b.window(proof, pos, stop),
                points,
                self._reuse,
            )
            checked += count
            for position, stack, opened in saved:
                self._points[position] = (tuple(b.formula(t) for t in stack), opened)
            if status != "budget" or stop == end:
                break
            pos, stop = stop, end
        if status == "budget":
            if self._reuse and checked and start % 64:
                del self._points[start]
            raise ProofStepLimit(checked, end)
        reused = start
        if status == "converged":
            assert suffix is not None
            self._points.update(
                (i, cp) for i, cp in suffix[1].items() if i >= start + checked
            )
            self._suffix = None
            reused = len(proof) - checked
            status = "accepted_locally"
        diagnostic = None
        if fault is not None:
            code, offset, expected, actual = fault
            label = proof[offset] if offset < len(proof) else env.target
            diagnostic = Diagnostic(
                code,
                offset,
                label.tag if isinstance(label, Hole) else label,
                b.formula(expected),
                b.formula(actual),
            )
        return LocalResult(
            status,
            env.digest,
            env.target,
            self._base,
            self._revision,
            reused,
            checked,
            diagnostic,
        )


@contextmanager
def selected() -> Iterator[None]:
    """Select both consumers explicitly within the current context."""
    backend = engine()
    if not all(
        hasattr(backend, n) for n in ("check_native", "EditMachine", "count_calls")
    ):
        raise RuntimeError("private operations feature required")
    with call_backend(decode), attempt_backend(OperationAttempt):
        yield
