"""Measure where to reverse a conditional equality chain before RPN replay."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ._dual_rpn import RPN, Term
from .cost import Entry, Profile, Vector, _measure
from .slice import Contract


@dataclass(frozen=True)
class Route:
    prefix: int
    reverse: str
    proof: Term
    profile: Profile

    def score(self, weights: Vector | None = None) -> tuple[int, int, int]:
        return (
            self.profile.expanded(weights),
            self.profile.height(),
            len(self.proof.proof),
        )


def reverse_chain(
    entries: Mapping[str, Entry],
    frame: Contract,
    condition: Term,
    points: tuple[Term, ...],
    equalities: tuple[Term, ...],
    *,
    weights: Vector | None = None,
) -> tuple[Route, ...]:
    """Given forward edges, try late and early reversal, including a single-use lift.

    Each cut first folds the suffix from the right, reverses it, then consumes
    preceding edges with the expensive accumulated proof in the first slot.
    Weights are expanded input costs in essential-premise order. This ranks
    derivations of the supplied frame only. Verify the resulting database.
    """
    n = len(equalities)
    if not 1 <= n <= 12 or len(points) != n + 1:
        raise ValueError("expected 1..12 consecutive edges")
    r = RPN(entries)

    def available(*rules: str) -> bool:
        return all(k in entries for k in rules)

    routes = []
    for cut in range(n):
        if cut and not available("eqtr4d"):
            continue
        if cut < n - 1 and not available("eqtrd"):
            continue
        work = equalities[-1]
        for i in reversed(range(cut, n - 1)):
            work = r(
                "eqtrd",
                condition,
                points[i],
                points[i + 1],
                points[-1],
                equalities[i],
                work,
            )
        x, y = points[cut], points[-1]
        choices = []
        if available("eqcomd"):
            choices.append(("eqcomd", r("eqcomd", condition, x, y, work)))
        if available("sylib", "eqcom", "wceq"):
            choices.append(
                (
                    "sylib",
                    r(
                        "sylib",
                        condition,
                        r.eq(x, y),
                        r.eq(y, x),
                        work,
                        r("eqcom", x, y),
                    ),
                )
            )
        for label, proof in choices:
            for i in reversed(range(cut)):
                proof = r(
                    "eqtr4d",
                    condition,
                    y,
                    points[i + 1],
                    points[i],
                    proof,
                    equalities[i],
                )
            if proof.formula != frame.conclusion:
                raise ValueError("chain target mismatch")
            profile = _measure(entries, frame, proof.proof).profile
            routes.append(Route(cut, label, proof, profile))
    if not routes:
        raise ValueError("no supported reverse rule")
    return tuple(sorted(routes, key=lambda x: x.score(weights)))
