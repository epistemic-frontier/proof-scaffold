"""Exact public fibers of a Boolean rule, including conditional witness maps."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import reduce
from itertools import product
from operator import and_
from typing import cast

from .reversal import involutions
from .slice import Contract, Formula
from .witness import Row


@dataclass(frozen=True)
class Fiber:
    kind: str
    terms: dict[str, Formula]
    evidence: Row

    def describe(self) -> Row:
        return dict(kind=self.kind, terms=self.terms, **self.evidence)


def _terms(
    atoms: dict[str, int], full: int, depth: int
) -> Iterator[tuple[int, Formula]]:
    """Enumerate Boolean expressions by connective count, quotienting by truth."""
    layers: list[dict[int, Formula]] = [{v: (k,) for k, v in atoms.items()}]
    seen = set(layers[0])
    yield from layers[0].items()
    for cost in range(1, depth + 1):
        now: dict[int, Formula] = {}
        for x, a in layers[-1].items():
            if (x ^ full) not in seen:
                now.setdefault(x ^ full, ("-.", *a))
        for i in range(cost):
            for x, a in layers[i].items():
                for y, b in layers[cost - 1 - i].items():
                    for op, z in (
                        ("/\\", x & y),
                        ("\\/", x | y),
                        ("<->", full ^ (x ^ y)),
                        ("->", (x ^ full) | y),
                    ):
                        if z not in seen:
                            now.setdefault(z, ("(", *a, op, *b, ")"))
        layers.append(now)
        seen.update(now)
        yield from now.items()


def infer_fiber(
    c: Contract,
    rename: dict[str, str],
    evaluate: Callable[[Formula, dict[str, int], int], tuple[int, str]],
) -> Fiber:
    """All assignments, including contexts without an admissible witness."""
    slots = tuple(h.formula[1] for h in c.hypotheses if h.kind == "$f")
    pub = tuple(x for x in slots if x in c.conclusion)
    hidden = tuple(x for x in slots if x not in c.conclusion)
    names = pub + hidden
    if not 2 <= len(names) <= 6 or not pub:
        raise ValueError("invalid Boolean fiber")
    n, d = 1 << len(pub), 1 << len(hidden)
    worlds = range(n * d)
    full = (1 << len(worlds)) - 1
    atoms = {
        s: sum(1 << i for i in worlds if i & (1 << j)) for j, s in enumerate(names)
    }
    shared = reduce(
        and_,
        (evaluate(h.formula, atoms, full)[0] for h in c.hypotheses if h.kind == "$e"),
    )
    rows = [
        tuple(bool(shared & (1 << (i + n * j))) for j in range(d)) for i in range(n)
    ]
    flip = tuple(
        sum(((i >> pub.index(rename.get(x, x))) & 1) << k for k, x in enumerate(pub))
        for i in range(n)
    )
    counts = list(map(sum, rows))
    info: Row = dict(public=pub, hidden=hidden, counts=counts, flip=flip)
    for i, j in enumerate(flip):
        if counts[i] and not counts[j]:
            info["obstruction"] = dict(
                source=i,
                target=j,
                counts=(counts[i], counts[j]),
                witness=rows[i].index(True),
            )
            return Fiber("empty_target", {}, info)
    for i, j in enumerate(flip):
        if counts[i] > counts[j]:
            info["obstruction"] = dict(
                source=i, target=j, counts=(counts[i], counts[j])
            )
            # A section of the target projection can forget the old hidden values.
            # Use the smallest public formula fitting the allowed next bit.
            allowed = [[w for w, b in enumerate(rows[k]) if b] for k in flip]
            terms: dict[str, Formula] = {}
            for k, name in enumerate(hidden):
                for vector, term in _terms({x: atoms[x] for x in pub}, full, 2):
                    kept = [
                        [w for w in ws if ((w >> k) ^ (vector >> index)) & 1 == 0]
                        for index, ws in enumerate(allowed)
                    ]
                    if all(
                        bool(x) == bool(y) for x, y in zip(allowed, kept, strict=True)
                    ):
                        terms[name] = term
                        allowed = kept
                        break
                else:
                    return Fiber("lossy", {}, info)
            return Fiber("lossy", terms, info)
    uniform = involutions(rows, flip)
    info["uniform_count"] = uniform["count"]
    if uniform["count"]:
        turn = cast(list[list[int]], uniform["examples"])[0]
        transport = [turn for _ in range(n)]
        kind = "uniform"
    else:
        # Equal ranks within both truth classes give inverse maps over flipped rows.
        transport = []
        for i, j in enumerate(flip):
            turn = list(range(d))
            for b in (False, True):
                left = [w for w in range(d) if rows[i][w] == b]
                right = [w for w in range(d) if rows[j][w] == b]
                for x, y in zip(left, right, strict=True):
                    turn[x] = y
            transport.append(turn)
        kind = "conditional"
    terms = {}
    if kind == "conditional" and d == 2:
        # Non-singleton fibers can admit many completions. Search for a
        # shorter globally involutive formula before committing to ranks.
        for v, t in _terms(atoms, full, 2):

            def act(i: int, w: int) -> int:
                return (v >> (i + n * w)) & 1

            if all(
                rows[i][w] == rows[flip[i]][act(i, w)] and act(flip[i], act(i, w)) == w
                for i, w in product(range(n), range(d))
            ):
                transport = [[act(i, w) for w in range(d)] for i in range(n)]
                terms[hidden[0]] = t
                break
    info["transport"] = transport
    if not terms:
        for k, name in enumerate(hidden):
            desired = sum(
                ((transport[i][w] >> k) & 1) << (i + n * w)
                for i, w in product(range(n), range(d))
            )
            for v, t in _terms(atoms, full, 2):
                if v == desired:
                    terms[name] = t
                    break
            else:
                return Fiber(kind, {}, info)
    return Fiber(kind, terms, info)
