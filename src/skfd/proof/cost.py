"""Read-only logical proof costs for self-contained, single-turnstile databases.

Check with the existing mmverify before measuring any derivation. This is
diagnostic information, never a replacement for the release audit.
"""

from __future__ import annotations

import hashlib
import io
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from skfd.verifier import mmverify

from .slice import Contract, Hypothesis

Vector = tuple[int, ...]
Dispatch = Callable[[str, tuple["Profile", ...]], str]


def _inputs(n: int, values: Vector | None) -> Vector:
    if values is None:
        return (0,) * n
    if len(values) != n or any(type(v) is not int or v < 0 for v in values):
        raise ValueError(f"expected {n} nonnegative integer inputs in $e order")
    return values


@dataclass(frozen=True)
class Profile:
    """Distances and multiplicities are indexed by ordered essential premises."""

    closed: int | None
    distances: tuple[int | None, ...]
    work: int
    uses: Vector

    def height(self, inputs: Vector | None = None) -> int:
        x = _inputs(len(self.distances), inputs)
        branches = [
            v + d for v, d in zip(x, self.distances, strict=True) if d is not None
        ]
        return max([self.closed or 0, *branches])

    def expanded(self, inputs: Vector | None = None) -> int:
        y = _inputs(len(self.uses), inputs)
        return self.work + sum(m * v for m, v in zip(self.uses, y, strict=True))

    @property
    def excess_uses(self) -> int:
        """Additional copies after the first use of each ordered premise."""
        return sum(max(0, m - 1) for m in self.uses)

    def regression(self, old: Profile, *, work: bool = False) -> Vector | None:
        """Return a witness of strict increase, or None for universal non-increase."""
        if len(self.uses) != len(old.uses):
            raise ValueError("different premise counts")
        zeros = (0,) * len(self.uses)
        bound = old.work if work else old.height()
        if (self.work if work else self.height()) > bound:
            return zeros
        new_coeff = self.uses if work else self.distances
        old_coeff = old.uses if work else old.distances
        for i, (a, b) in enumerate(zip(new_coeff, old_coeff, strict=True)):
            if a is not None and (b is None or a > b):
                return zeros[:i] + (bound + 1,) + zeros[i + 1 :]
        return None

    def apply(self, args: tuple[Profile, ...], n: int) -> Profile:
        """Substitute the actual premise trees without materializing their copies."""
        closed, total = self.closed, self.work
        dist: list[int | None] = [None] * n
        uses = [0] * n
        for d, m, arg in zip(self.distances, self.uses, args, strict=True):
            if d is None:
                continue
            total += m * arg.work
            if arg.closed is not None:
                closed = max(closed or 0, d + arg.closed)
            for j, depth in enumerate(arg.distances):
                if depth is not None:
                    dist[j] = max(dist[j] or 0, d + depth)
                    uses[j] += m * arg.uses[j]
        return Profile(closed, tuple(dist), total, tuple(uses))


_SYNTAX = Profile(None, (), 0, ())


@dataclass(frozen=True)
class Cost:
    profile: Profile
    operations: int
    dependencies: frozenset[str]
    axioms: frozenset[str]


@dataclass(frozen=True)
class Entry:
    contract: Contract
    cost: Cost
    # None denotes $a. Proof fingerprints ignore whitespace and comments.
    proof_hash: str | None

    @property
    def slots(self) -> tuple[str, ...]:
        return _slots(self.contract)


def _slots(contract: Contract) -> tuple[str, ...]:
    return tuple(h.label for h in contract.hypotheses if h.kind == "$e")


def _measure(
    entries: Mapping[str, Entry],
    frame: Contract,
    steps: Iterable[str | int | None],
    dispatch: Dispatch | None = None,
) -> Cost:
    """Fold a checked RPN stream, including compressed Z and saved references."""
    slots = _slots(frame)
    n = len(slots)
    leaves = {
        label: Profile(
            None,
            tuple(0 if j == i else None for j in range(n)),
            0,
            tuple(int(j == i) for j in range(n)),
        )
        for i, label in enumerate(slots)
    }
    stack: list[Profile] = []
    saved: list[Profile] = []
    deps: set[str] = set()
    count = 0
    for count, step in enumerate(steps, 1):
        if step is None:
            saved.append(stack[-1])
        elif isinstance(step, int):
            stack.append(saved[step])
        elif step not in entries:
            # mmverify / ProofSession already checked active $e and $f labels.
            stack.append(leaves.get(step, _SYNTAX))
        else:
            rule = entries[step]
            hyps = rule.contract.hypotheses
            start = len(stack) - len(hyps)
            args = tuple(stack[start + j] for j, h in enumerate(hyps) if h.kind == "$e")
            del stack[start:]
            if dispatch is not None:
                step = dispatch(step, args)
                rule = entries[step]
            deps.add(step)
            if rule.contract.conclusion[0] == "|-":
                stack.append(rule.cost.profile.apply(args, n))
            else:
                stack.append(_SYNTAX)
    (result,) = stack
    support = frozenset(a for key in deps for a in entries[key].cost.axioms)
    return Cost(result, count, frozenset(deps), support)


class _Monolith(mmverify.toks):
    def readf(self) -> str | None:
        token = self.read()
        if token == "$[":
            raise ValueError("expected a self-contained monolith")
        return token


class _Meter(mmverify.MM):
    def __init__(self) -> None:
        # The bundled legacy MM constructor is unannotated.
        initialize: Callable[[], None] = super().__init__
        initialize()
        self.entries: dict[str, Entry] = {}
        self._proof: list[str] = []

    def verify(self, stat_label: str, stat: list[str], proof: list[str]) -> None:
        super().verify(stat_label, stat, proof)
        self._proof = proof

    def record_assertion(self, label: str, kind: str, stat: list[str]) -> None:
        super().record_assertion(label, kind, stat)
        frame = Contract(
            tuple(
                Hypothesis(k, name, expr)
                for name, k, expr in self.hypothesis_order[label]
            ),
            tuple(stat),
            frozenset(self.labels[label][1][0]),
        )
        n = len(_slots(frame))
        logical = stat[0] == "|-"
        if (not logical and n) or any(
            (h.kind == "$e") != (h.formula[0] == "|-") for h in frame.hypotheses
        ):
            raise ValueError(f"{label}: expected |- essentials and syntax-only $f")
        proof_hash = None
        if kind == "$a":
            p = Profile(None if n else 1, (1,) * n, 1, (1,) * n) if logical else _SYNTAX
            cost = Cost(p, 0, frozenset(), frozenset({label}))
        else:
            proof = self._proof
            proof_hash = hashlib.sha256(" ".join(proof).encode()).hexdigest()
            steps = (
                self.compressed_steps(stat, proof) if proof[0] == "(" else iter(proof)
            )
            cost = _measure(self.entries, frame, steps)
        self.entries[label] = Entry(frame, cost, proof_hash)


@dataclass(frozen=True)
class CostIndex:
    sha256: str
    size: int
    entries: Mapping[str, Entry]

    @classmethod
    def read(cls, data: bytes, *, sha256: str | None = None) -> CostIndex:
        return cls._checked(data, sha256, _Meter())

    @classmethod
    def _checked(cls, data: bytes, sha256: str | None, meter: _Meter) -> CostIndex:
        digest = hashlib.sha256(data).hexdigest()
        if sha256 is not None and digest != sha256:
            raise ValueError("artifact digest mismatch")
        if b"DEV_STUBBED" in data:
            raise ValueError("development stubs are not cost baselines")
        meter.read(_Monolith(io.StringIO(data.decode("utf-8"))))
        if any(
            kind == "$f" and body[0] == "|-" for kind, body in meter.labels.values()
        ):
            raise ValueError("logical floating hypotheses are unsupported")
        if not any(e.contract.conclusion[0] == "|-" for e in meter.entries.values()):
            raise ValueError("expected a database with logical assertions of type |-")
        return cls(digest, len(data), MappingProxyType(meter.entries))

    @property
    def operations(self) -> int:
        return sum(e.cost.operations for e in self.entries.values())
