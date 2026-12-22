"""Private evidence for reusing a single native assertion's frame."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations

from skfd.proof.slice import Formula, Hypothesis, Pair


def frame_key(label: str, expr: Formula) -> bytes:
    # MM tokens cannot contain whitespace. Neither the proof nor its location
    # is an input to Contract.from_active. This key only locates a candidate.
    return sha256(("skfd.frame.1 " + label + " " + " ".join(expr)).encode()).digest()


def bindings(hypotheses: Iterable[Hypothesis]) -> bytes:
    """Preserve multiplicity, labels and interleaving, ignoring absolute slots."""
    rows = (h.kind + " " + h.label + " " + " ".join(h.formula) for h in hypotheses)
    return sha256("\n".join(rows).encode()).digest()


@dataclass(frozen=True, slots=True)
class Dependencies:
    bound: frozenset[str]
    absent: frozenset[str]
    ordered: bytes
    groups: bytes
    disjoint: frozenset[Pair]

    def encode(self) -> bytes:
        # Two fixed-width SHA-256 digests followed by the variable-length data.
        payload = json.dumps(
            [sorted(self.bound), sorted(self.absent), sorted(self.disjoint)],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()
        return self.ordered + self.groups + payload

    @classmethod
    def decode(cls, raw: bytes) -> Dependencies:
        bound, absent, pairs = json.loads(raw[64:])
        return cls(
            frozenset(bound),
            frozenset(absent),
            raw[:32],
            raw[32:64],
            frozenset((x, y) for x, y in pairs),
        )

    def agrees(self, groups: Iterable[frozenset[str]]) -> bool:
        """On a $d edit check both additions and removal of the last support."""
        remaining = set(self.disjoint)
        for group in groups:
            for pair in combinations(sorted(group & self.bound), 2):
                if pair not in self.disjoint:
                    return False
                remaining.discard(pair)
        return not remaining
