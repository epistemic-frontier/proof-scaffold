"""R25 adapter for the separately built research wheel."""

from __future__ import annotations
from contextlib import contextmanager
from collections.abc import Iterator
from typing import NamedTuple, Protocol, cast

from skfd.analysis._calls import Input, call_backend
from skfd.analysis.snapshot import CallRow
from skfd.proof import _operations as ops
from skfd.proof._operations import Binding as Binding
from skfd.proof.session import attempt_backend

from . import Plan, Resolver, binding


class Engine(ops.Engine, Protocol):
    def check_native(
        self, entry: bytes, policy: Resolver, audit: bool
    ) -> tuple[list[int], bytes]: ...


def engine() -> Engine:
    return cast(Engine, binding())


class OperationAttempt(ops.OperationAttempt):
    engine = staticmethod(engine)


def decode(batch: list[Input]) -> list[CallRow]:
    return ops.decode(engine(), batch)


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
