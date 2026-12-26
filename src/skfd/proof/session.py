"""Experimental single-target normal-RPN edits. All verdicts are provisional."""

from __future__ import annotations

from collections import Counter, OrderedDict
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from itertools import islice
from threading import Lock, RLock
from typing import TYPE_CHECKING, Literal, cast

from .slice import Formula, Pair, TheoremAnchors, TheoremSlice, fingerprint

if TYPE_CHECKING:
    from ._packed import Kernel
    from .workspace import ProofWorkspace


@dataclass(frozen=True)
class Hole:
    tag: str
    revision: int
    expected: Formula | None

    def __post_init__(self) -> None:
        if not self.tag or self.revision < 0:
            raise ValueError("invalid hole identity")
        if self.expected is not None and not isinstance(self.expected, tuple):
            raise TypeError("expected an immutable formula")


Step = str | Hole
Checkpoint = tuple[tuple[Formula, ...], bool]


@dataclass(frozen=True, slots=True)
class _ProofSplice:
    base: tuple[Step, ...]
    start: int
    stop: int
    steps: tuple[Step, ...]

    def __len__(self) -> int:
        return len(self.base) - (self.stop - self.start) + len(self.steps)

    def __iter__(self) -> Iterator[Step]:
        yield from islice(self.base, self.start)
        yield from self.steps
        yield from islice(self.base, self.stop, None)

    def step_at(self, offset: int) -> Step:
        if not 0 <= offset < len(self):
            raise IndexError(offset)
        if offset < self.start:
            return self.base[offset]
        local = offset - self.start
        if local < len(self.steps):
            return self.steps[local]
        return self.base[self.stop + local - len(self.steps)]

    def index(self, label: str) -> int:
        for offset, step in enumerate(self):
            if step == label:
                return offset
        raise ValueError(f"missing proof label: {label}")

    def segment(self, start: int, stop: int) -> tuple[Step, ...]:
        """Read a range in edited coordinates without assembling the entire proof."""
        tail = self.start + len(self.steps)
        prefix = self.base[start : min(stop, self.start)]
        middle = self.steps[max(0, start - self.start) : max(0, stop - self.start)]
        suffix = self.base[
            self.stop + max(0, start - tail) : self.stop + max(0, stop - tail)
        ]
        return prefix + middle + suffix

    def trim_seed_tail(self) -> _ProofSplice:
        """Return matching trailing steps to the implicit, unchanged seed suffix."""
        stop = self.stop
        count = len(self.steps)
        if stop == self.start or not count or self.base[stop - 1] != self.steps[-1]:
            return self

        # Compare full runs in tuples, then locate the mismatch within the last block.
        block = 128
        while stop - self.start >= block and count >= block:
            if self.base[stop - block : stop] != self.steps[count - block : count]:
                break
            stop -= block
            count -= block
        while (
            stop > self.start and count and self.base[stop - 1] == self.steps[count - 1]
        ):
            stop -= 1
            count -= 1
        return _ProofSplice(self.base, self.start, stop, self.steps[:count])

    def trim_seed_prefix(self) -> _ProofSplice:
        """Move the exact common leading labels into the implicit seed prefix."""
        limit = min(self.stop - self.start, len(self.steps))
        if not limit or self.base[self.start] != self.steps[0]:
            return self

        # Tuple comparisons handle long restored runs without a Python loop per label.
        matched = 0
        block = 128
        while matched + block <= limit:
            seed = self.start + matched
            if self.base[seed : seed + block] != self.steps[matched : matched + block]:
                break
            matched += block
        while (
            matched < limit and self.base[self.start + matched] == self.steps[matched]
        ):
            matched += 1
        return _ProofSplice(
            self.base, self.start + matched, self.stop, self.steps[matched:]
        )

    def replaced(self, start: int, stop: int, steps: tuple[Step, ...]) -> _ProofSplice:
        """Compose a new edit, whose offsets refer to the current revision."""
        left = min(start, self.start)
        tail = self.start + len(self.steps)
        end = self.stop + max(0, stop - tail)
        replacement = (
            self.segment(left, start) + steps + self.segment(stop, max(stop, tail))
        )
        return _ProofSplice(self.base, left, end, replacement)

    def materialize(self) -> tuple[Step, ...]:
        return self.base[: self.start] + self.steps + self.base[self.stop :]


def _proof_hash(steps: Iterable[Step]) -> str:
    return fingerprint(
        [
            "skfd.proof.v1",
            [
                step
                if isinstance(step, str)
                else ["hole", step.tag, step.revision, step.expected]
                for step in steps
            ],
        ]
    )


@dataclass(frozen=True)
class Diagnostic:
    code: str
    offset: int
    rule: str
    expected: Formula = ()
    actual: Formula = ()


@dataclass(frozen=True, kw_only=True)
class DependencyCycleDiagnostic(Diagnostic):
    path: tuple[str, ...]


@dataclass(frozen=True)
class LocalResult:
    status: Literal["accepted_locally", "rejected", "open"]
    snapshot_digest: str
    target: str
    base_version: int
    revision: int
    reused_steps: int
    checked_steps: int
    diagnostic: Diagnostic | None = None


class ProofStepLimit(RuntimeError):
    """Local RPN checking stopped immediately before next_offset."""

    def __init__(self, checked_steps: int, next_offset: int):
        self.checked_steps = checked_steps
        self.next_offset = next_offset
        super().__init__(
            f"RPN step budget exhausted after {checked_steps} steps at offset {next_offset}"
        )


def _validate_step_limit(limit: int | None) -> None:
    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError("expected a nonnegative integer RPN step budget")


class LocalProofCache:
    """Bounded in-process LRU of closed RPN checks, shareable across snapshots."""

    def __init__(self, capacity: int):
        if capacity < 1:
            raise ValueError("expected positive local proof cache capacity")
        self._capacity = capacity
        self._entries: OrderedDict[tuple[str, str], None] = OrderedDict()
        self._lock = Lock()

    def _check_rpn(
        self, attempt: Attempt, max_checked_steps: int | None
    ) -> tuple[LocalResult, bool]:
        # The caller holds the session lock. Do not serialize stack checking
        # across unrelated sessions sharing this cache.
        env = attempt._session._env
        key = (env.environment_hash, attempt.proof_hash)
        with self._lock:
            if key in self._entries:
                self._entries.move_to_end(key)
                return LocalResult(
                    "accepted_locally",
                    env.digest,
                    env.target,
                    attempt._base,
                    attempt._revision,
                    len(attempt._proof),
                    0,
                ), True
        result = attempt._check_rpn(max_checked_steps)
        if result.status == "accepted_locally":
            with self._lock:
                self._entries[key] = None
                self._entries.move_to_end(key)
                if len(self._entries) > self._capacity:
                    self._entries.popitem(last=False)
        return result, False


def _substitute(expr: Formula, subst: dict[str, Formula]) -> Formula:
    tokens: list[str] = []
    for token in expr:
        replacement = subst.get(token)
        if replacement is None:
            tokens.append(token)
        else:
            tokens.extend(replacement)
    return tuple(tokens)


def _advance(
    env: TheoremSlice,
    label: str,
    stack: list[Formula],
    offset: int,
    *,
    dv_reads: dict[Pair, tuple[int, str]] | None = None,
) -> Diagnostic | None:
    hyp = env.hypotheses.get(label)
    if hyp is not None:
        stack.append(hyp.formula)
        return None
    rule = env.imports.get(label)
    if rule is None:
        return Diagnostic("invisible_reference", offset, label)
    start = len(stack) - len(rule.hypotheses)
    if start < 0:
        return Diagnostic("stack_underflow", offset, label)
    subst: dict[str, Formula] = {}
    for i, h in enumerate(rule.hypotheses, start):
        if h.kind == "$f":
            typecode, variable = h.formula
            if not stack[i] or stack[i][0] != typecode:
                return Diagnostic(
                    "floating_type", offset, label, (typecode,), stack[i][:1]
                )
            subst[variable] = stack[i][1:]

    for i, h in enumerate(rule.hypotheses, start):
        if h.kind == "$e":
            expected = _substitute(h.formula, subst)
            if stack[i] != expected:
                return Diagnostic(
                    "essential_mismatch", offset, label, expected, stack[i]
                )
    for x, y in sorted(rule.disjoint):
        for a in sorted(env.variables.intersection(subst[x])):
            for b in sorted(env.variables.intersection(subst[y])):
                pair = (min(a, b), max(a, b))
                if pair not in env.disjoint:
                    return Diagnostic(
                        "disjoint_violation", offset, label, (x, y), (a, b)
                    )
                if dv_reads is not None:
                    dv_reads.setdefault(pair, (offset, label))
    del stack[start:]
    stack.append(_substitute(rule.conclusion, subst))
    return None


class RuleApplicationError(ValueError):
    """A single rule application failed in the supplied local environment."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(
            f"{diagnostic.rule} at offset {diagnostic.offset}: {diagnostic.code}"
        )


def apply_rule(
    env: TheoremSlice,
    label: str,
    operands: Sequence[Sequence[str]] = (),
    *,
    offset: int = 0,
) -> Formula:
    """Derive one formula from exactly the ordered operands, without mutating them.

    An active hypothesis takes no operands. An imported assertion takes one formula
    per mandatory hypothesis. RuleApplicationError carries the local diagnostic.
    Operand derivations are checked when their complete proof is submitted.
    """
    if isinstance(operands, str) or any(isinstance(expr, str) for expr in operands):
        raise TypeError("supply each operand as a sequence of formula tokens")
    rule = env.imports.get(label)
    if rule is not None or label in env.hypotheses:
        arity = len(rule.hypotheses) if rule is not None else 0
        if len(operands) != arity:
            code = "stack_underflow" if len(operands) < arity else "excess_operands"
            raise RuleApplicationError(
                Diagnostic(code, offset, label, (str(arity),), (str(len(operands)),))
            )
    stack = [tuple(expr) for expr in operands]
    error = _advance(env, label, stack, offset)
    if error is not None:
        raise RuleApplicationError(error)
    return stack[0]


class AnchorMismatch(ValueError):
    def __init__(self, target: str, field: str, expected: str, actual: str) -> None:
        self.target = target
        self.field = field
        self.expected = expected
        self.actual = actual
        super().__init__(
            f"{target}: {field} mismatch: expected {expected}, actual {actual}"
        )


class ProofSession:
    """In-memory workspace for edits to one target in a verified artifact."""

    def __init__(self, env: TheoremSlice, *, _workspace: ProofWorkspace | None = None):
        self._env = env
        self._proof: tuple[str, ...] = env.proof
        self._version = 0
        self._packed_seed: (
            tuple[bool, tuple[Kernel, dict[str, int], list[str]]] | None
        ) = None
        self._workspace = _workspace
        self._lock = _workspace._lock if _workspace is not None else RLock()

    @property
    def environment(self) -> TheoremSlice:
        """Return the frozen context, including admitted helper contracts."""
        return self._env

    @property
    def proof_tokens(self) -> tuple[str, ...]:
        """Read the immutable committed normal proof for downstream integration."""
        with self._lock:
            return self._proof

    @property
    def anchors(self) -> TheoremAnchors:
        return self._env.anchors

    @property
    def proof_hash(self) -> str:
        return _proof_hash(self.proof_tokens)

    @property
    def environment_hash(self) -> str:
        return self._env.environment_hash

    def start_attempt(
        self,
        *,
        reuse_prefix: bool = True,
        reuse_suffix: bool = False,
        expected_statement_hash: str | None = None,
        expected_contract_digest: str | None = None,
        expected_proof_hash: str | None = None,
        expected_environment_hash: str | None = None,
    ) -> Attempt:
        """Check caller pins and open an isolated candidate.

        With reuse_suffix enabled, a splice may reuse the unchanged
        tail of a closed proof once the full RPN checkpoint state matches.
        """
        with self._lock:
            if (
                expected_statement_hash is not None
                and expected_statement_hash != self.anchors.statement_hash
            ):
                raise AnchorMismatch(
                    self._env.target,
                    "statement_hash",
                    expected_statement_hash,
                    self.anchors.statement_hash,
                )
            if (
                expected_contract_digest is not None
                and expected_contract_digest != self.anchors.contract_digest
            ):
                raise AnchorMismatch(
                    self._env.target,
                    "contract_digest",
                    expected_contract_digest,
                    self.anchors.contract_digest,
                )
            if expected_proof_hash is not None:
                actual = self.proof_hash
                if expected_proof_hash != actual:
                    raise AnchorMismatch(
                        self._env.target, "proof_hash", expected_proof_hash, actual
                    )
            if (
                expected_environment_hash is not None
                and expected_environment_hash != self.environment_hash
            ):
                raise AnchorMismatch(
                    self._env.target,
                    "environment_hash",
                    expected_environment_hash,
                    self.environment_hash,
                )
            if reuse_suffix and not reuse_prefix:
                raise ValueError("suffix reuse requires prefix checkpoints")
            implementation = _attempt_backend.get()
            if implementation is None:
                from ._native_attempt import NativeAttempt, extension

                implementation = NativeAttempt if extension() is not None else Attempt
            return implementation(
                self, self._proof, self._version, reuse_prefix, reuse_suffix
            )


class Attempt:
    def __init__(
        self,
        session: ProofSession,
        proof: tuple[Step, ...],
        version: int,
        reuse: bool,
        reuse_suffix: bool = False,
    ):
        self._session = session
        self._proof_data: tuple[Step, ...] | _ProofSplice = proof
        self._cached_proof_hash: str | None = None
        self._base = version
        self._reuse = reuse
        self._reuse_suffix = reuse_suffix
        self._suffix: tuple[int, dict[int, Checkpoint]] | None = None
        self._revision = 0
        self.last_check_backend: Literal["python", "native", "cache"] | None = None
        self._closed = False
        self._terminal_check = False
        self._result: LocalResult | None = None
        self._dependencies: frozenset[str] = frozenset()
        # Forks may share this index. Patches always replace it, never mutate it in place.
        self._dependency_counts: dict[str, int] | None = None
        # Attempt-local storage. A checkpoint denotes exactly proof[:position],
        # including each hole's identity, revision and expected formula.
        self._points: dict[int, Checkpoint] = {0: ((), False)}

    @property
    def _proof(self) -> tuple[Step, ...]:
        if isinstance(self._proof_data, _ProofSplice):
            self._proof_data = self._proof_data.materialize()
        return self._proof_data

    @property
    def proof_hash(self) -> str:
        """Fingerprint this candidate, including the identity of each open hole."""
        with self._session._lock:
            self._require_current(self._revision)
            if self._cached_proof_hash is None:
                self._cached_proof_hash = _proof_hash(self._proof_data)
            return self._cached_proof_hash

    def _require_current(self, revision: int) -> None:
        if (
            self._closed
            or revision != self._revision
            or self._base != self._session._version
        ):
            raise ValueError("closed or stale attempt revision")

    def fork(self, *, revision: int) -> Attempt:
        """Branch this revision, sharing immutable proof and stack values.

        Each child starts at revision zero and owns its checkpoint index. A
        commit still compares against the common session's base version.
        """
        with self._session._lock:
            self._require_current(revision)
            child = type(self)(
                self._session, self._proof, self._base, self._reuse, self._reuse_suffix
            )
            child._suffix = self._suffix
            child._cached_proof_hash = self._cached_proof_hash
            child._dependency_counts = self._dependency_counts
            child._points = self._points.copy()
            return child

    def replace_steps(
        self, start: int, stop: int, steps: tuple[Step, ...], *, revision: int
    ) -> int:
        """Replace a half-open interval of the indicated RPN revision."""
        with self._session._lock:
            self._require_current(revision)
            if not 0 <= start <= stop <= len(self._proof):
                raise ValueError("invalid patch range")
            updated = self._proof[:start] + steps + self._proof[stop:]
            keep = start
            while (
                keep < min(len(updated), len(self._proof))
                and updated[keep] == self._proof[keep]
            ):
                keep += 1
            # Reindex only checkpoints in the untouched tail of the old proof.
            # Keep the detached index only for a proof with a closed final stack.
            self._suffix = None
            if (
                self._reuse_suffix
                and stop < len(self._proof)
                and self._points.get(len(self._proof))
                == ((self._session._env.conclusion,), False)
            ):
                delta = len(updated) - len(self._proof)
                points = self._points
                if delta:
                    points = {j + delta: cp for j, cp in points.items() if j >= stop}
                self._suffix = (stop + delta, points)
            self._points = {i: cp for i, cp in self._points.items() if i <= keep}
            self._update_import_counts(self._proof, start, stop, steps, len(updated))
            self._proof_data = updated
            self._cached_proof_hash = None
            self._revision += 1
            self._result = None
            return self._revision

    def _update_import_counts(
        self,
        base: tuple[Step, ...] | _ProofSplice,
        start: int,
        stop: int,
        steps: tuple[Step, ...],
        new_length: int,
    ) -> None:
        if self._dependency_counts is not None:
            if stop - start + len(steps) >= new_length:
                # Large rewrites are cheaper to index once after local acceptance.
                self._dependency_counts = None
            else:
                counts = self._dependency_counts.copy()
                removed = (
                    base.segment(start, stop)
                    if isinstance(base, _ProofSplice)
                    else base[start:stop]
                )
                for old in removed:
                    if isinstance(old, str) and old in counts:
                        counts[old] -= 1
                        if counts[old] == 0:
                            del counts[old]
                for new in steps:
                    if isinstance(new, str) and new in self._session._env.imports:
                        counts[new] = counts.get(new, 0) + 1
                self._dependency_counts = counts

    def fill_hole(
        self, offset: int, replacement: tuple[str, ...], *, revision: int
    ) -> int:
        """Fill one hole with a self-contained RPN derivation of its goal."""
        with self._session._lock:
            self._require_current(revision)
            if not 0 <= offset < len(self._proof):
                raise ValueError("unknown hole")
            hole = self._proof[offset]
            if not isinstance(hole, Hole):
                raise ValueError("expected a hole")
            stack: list[Formula] = []
            for i, label in enumerate(replacement):
                error = _advance(self._session._env, label, stack, i)
                if error:
                    raise ValueError(error)
            if len(stack) != 1 or (
                hole.expected is not None and stack[0] != hole.expected
            ):
                raise ValueError("replacement does not establish the hole goal")
            return self.replace_steps(
                offset, offset + 1, replacement, revision=revision
            )

    def _check_rpn(self, max_checked_steps: int | None) -> LocalResult:
        self.last_check_backend = "python"
        env = self._session._env
        proof = self._proof
        start = max(self._points)
        values, opened = self._points[start]
        stack = list(values)
        status: Literal["accepted_locally", "rejected", "open"] = "accepted_locally"
        error = None
        count = 0
        stop = len(proof)
        if max_checked_steps is not None:
            stop = min(stop, start + max_checked_steps)
        suffix = self._suffix
        for i in range(start, stop):
            step = proof[i]
            count += 1
            if isinstance(step, Hole):
                opened = True
                expr = step.expected
                if expr is None:
                    status = "open"
                    error = Diagnostic("unresolved_hole", i, step.tag)
                    break
                typed = {
                    h.formula[1] for h in env.hypotheses.values() if h.kind == "$f"
                }
                if (
                    not expr
                    or expr[0] not in env.constants
                    or any(t not in typed and t not in env.constants for t in expr)
                ):
                    error = Diagnostic("invalid_hole_formula", i, step.tag)
                else:
                    stack.append(expr)
            else:
                error = _advance(env, step, stack, i)
            if error:
                status = "rejected"
                break
            position = i + 1
            previous = (
                suffix[1].get(position)
                if suffix is not None and suffix[0] <= position
                else None
            )
            if self._reuse and (
                position % 64 == 0 or position == len(proof) or previous is not None
            ):
                point = (tuple(stack), opened)
                self._points[position] = point
                if suffix is not None and previous == point and position < len(proof):
                    old_points = suffix[1]
                    self._points.update(
                        (j, cp) for j, cp in old_points.items() if j > position
                    )
                    self._suffix = None
                    return LocalResult(
                        "accepted_locally",
                        env.digest,
                        env.target,
                        self._base,
                        self._revision,
                        len(proof) - count,
                        count,
                    )
        else:
            if stop < len(proof):
                if self._reuse and count:
                    # Keep regular checkpoints plus the latest budget boundary.
                    if start % 64:
                        del self._points[start]
                    self._points[stop] = (tuple(stack), opened)
                raise ProofStepLimit(count, stop)
            if stack != [env.conclusion]:
                status = "rejected"
                code = "final_stack_size" if len(stack) != 1 else "conclusion_mismatch"
                error = Diagnostic(
                    code,
                    len(proof),
                    env.target,
                    env.conclusion,
                    stack[-1] if stack else (),
                )
            elif opened:
                status = "open"
        return LocalResult(
            status,
            env.digest,
            env.target,
            self._base,
            self._revision,
            start,
            count,
            error,
        )

    def check(
        self,
        *,
        cache: LocalProofCache | None = None,
        max_checked_steps: int | None = None,
    ) -> LocalResult:
        _validate_step_limit(max_checked_steps)
        result, _ = self._check_with_cache(cache, max_checked_steps)
        return result

    def _cycle_diagnostic(
        self, workspace: ProofWorkspace
    ) -> DependencyCycleDiagnostic | None:
        path = workspace._cycle_path(self._session._env.target, self._dependencies)
        if path is None:
            return None
        helper = path[1]
        return DependencyCycleDiagnostic(
            "dependency_cycle",
            self._proof_data.index(helper),
            helper,
            path=path,
        )

    def _check_with_cache(
        self, cache: LocalProofCache | None, max_checked_steps: int | None
    ) -> tuple[LocalResult, bool]:
        with self._session._lock:
            self._require_current(self._revision)
            env = self._session._env
            self._result = None
            result, shared_hit = (
                (self._check_rpn(max_checked_steps), False)
                if cache is None
                else cache._check_rpn(self, max_checked_steps)
            )
            if shared_hit:
                self.last_check_backend = "cache"
            workspace = self._session._workspace
            if workspace is not None and result.status == "accepted_locally":
                if self._dependency_counts is None:
                    labels = Counter(self._proof_data)
                    self._dependency_counts = {
                        label: n
                        for label, n in labels.items()
                        if isinstance(label, str) and label in env.imports
                    }
                self._dependencies = frozenset(self._dependency_counts)
                cycle = self._cycle_diagnostic(workspace)
                if cycle is not None:
                    result = replace(result, status="rejected", diagnostic=cycle)
            self._result = result
            return result, shared_hit

    def commit(self, *, revision: int) -> None:
        """Publish only to this local session, never to a release artifact."""
        with self._session._lock:
            self._require_current(revision)
            if self._result is None or self._result.status != "accepted_locally":
                raise ValueError("current revision needs a closed local proof")
            workspace = self._session._workspace
            if workspace is not None:
                target = self._session._env.target
                cycle = self._cycle_diagnostic(workspace)
                if cycle is not None:
                    raise ValueError(cycle)
                workspace._commit_edges(target, self._dependencies)
            # A local acceptance implies every step is a closed label reference.
            self._session._proof = cast(tuple[str, ...], self._proof)
            self._session._version += 1
            self._session._packed_seed = None
            self._closed = True

    def rollback(self) -> None:
        with self._session._lock:
            self._closed = True
            self._suffix = None
            self._points.clear()


_attempt_backend: ContextVar[type[Attempt] | None] = ContextVar(
    "proof_attempt_backend", default=None
)


@contextmanager
def attempt_backend(implementation: type[Attempt]) -> Iterator[None]:
    """Select the implementation for attempts started in the current context."""
    token = _attempt_backend.set(implementation)
    try:
        yield
    finally:
        _attempt_backend.reset(token)
