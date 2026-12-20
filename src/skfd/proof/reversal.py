"""Infer involutions from relations and scalar actions from polynomial graphs.

Only the adapters know the syntax of particular Metamath interfaces. This
module takes no dictionary of witness maps. Polynomial outputs are conditional
identities in characteristic zero. A verifier must still close all premises.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations, permutations
from math import factorial, gcd
from typing import TypeAlias

from .witness import Perm, Row

Word: TypeAlias = tuple[str, ...]
Poly: TypeAlias = dict[Word, int]
Matrix: TypeAlias = tuple[int, int, int, int]


def involutions(rows: Sequence[Sequence[bool]], flip: Perm) -> Row:
    """Count lifts of a public involution without searching permutations.

    rows[s][w] tells whether witness w fits public context s. Columns
    determine the observable quotient. For equal columns there may be
    several lifts even if the quotient action is forced.
    """
    if (
        not rows
        or len(rows) > 8192
        or len(rows) != len(flip)
        or any(type(x) is not int for x in flip)
        or sorted(flip) != list(range(len(rows)))
        or any(flip[j] != i for i, j in enumerate(flip))
    ):
        raise ValueError("expected a public involution on 1..8192 rows")
    n = len(rows[0])
    if not 1 <= n <= 128 or any(
        len(r) != n or any(type(x) is not bool for x in r) for r in rows
    ):
        raise ValueError("expected 1..128 Boolean witness columns")
    groups: dict[int, list[int]] = {}
    for j in range(n):
        bits = sum(1 << i for i, r in enumerate(rows) if r[j])
        groups.setdefault(bits, []).append(j)
    numbers = [1, 1]
    for k in range(2, n + 1):
        numbers.append(numbers[-1] + (k - 1) * numbers[-2])
    seen: set[int] = set()
    total = 1
    example = list(range(n))
    alt: tuple[int, int] | None = None
    classes: list[Row] = []
    for bits, left in groups.items():
        if bits in seen:
            continue
        other = sum(1 << i for i, j in enumerate(flip) if (bits >> j) & 1)
        right = groups.get(other, [])
        if len(left) != len(right):
            return dict(
                status="impossible",
                count=0,
                obstruction=dict(
                    source=left,
                    target=right,
                    source_profile=hex(bits),
                    target_profile=hex(other),
                ),
            )
        seen.update((bits, other))
        k = len(left)
        total *= numbers[k] if bits == other else factorial(k)
        for a, b in zip(left, right, strict=True):
            example[a], example[b] = b, a
        if k >= 2:
            alt = left[0], left[1]
        classes.append(dict(source=left, target=right))
    samples = [example]
    if alt is not None:
        i, j = alt
        x, y = example[i], example[j]
        variant = example.copy()
        variant[i], variant[j] = y, x
        if i != x:
            variant[x], variant[y] = j, i
        samples.append(variant)
    return dict(
        status="unique" if total == 1 else "ambiguous",
        count=total,
        classes=classes,
        examples=samples,
    )


def _add(a: Poly, b: Poly, sign: int = 1) -> Poly:
    out = Counter(a)
    for key, value in b.items():
        out[key] += sign * value
    if len(out) > 512:
        raise ValueError("sum budget")
    return {k: v for k, v in out.items() if v}


def _mul(a: Poly, b: Poly) -> Poly:
    if len(a) * len(b) > 4096:
        raise ValueError("product budget")
    out: Counter[Word] = Counter()
    for i, x in a.items():
        for j, y in b.items():
            if len(i) + len(j) > 12:
                raise ValueError("degree budget")
            out[tuple(sorted(i + j))] += x * y
    return _add({}, dict(out))


def _parse(tokens: Word, variables: Word, indices: Word) -> Poly:
    """Fully parenthesised scalar terms. Component atoms carry their index."""
    if (
        not 1 <= len(tokens) <= 512
        or len(set(variables)) != len(variables)
        or any(not x.isidentifier() or x.isdecimal() for x in variables)
    ):
        raise ValueError("invalid tokens or variables")
    pos = 0

    def pop() -> str:
        nonlocal pos
        if pos >= len(tokens):
            raise ValueError("truncated equation")
        pos += 1
        return tokens[pos - 1]

    def term(depth: int = 0) -> Poly:
        if depth > 40:
            raise ValueError("nesting budget")
        x = pop()
        if x in variables:
            return {(x,): 1}
        if x in ("0", "1", "2", "3"):
            return {(): int(x)} if int(x) else {}
        if x != "(":
            raise ValueError("expected scalar or component")
        if pos + 1 < len(tokens) and tokens[pos + 1] == "`":
            name, _, i = pop(), pop(), pop()
            if name not in variables[:-1] or i not in indices or pop() != ")":
                raise ValueError("unsupported component")
            return {(name + "@" + i,): 1}
        a = term(depth + 1)
        op = pop()
        b = term(depth + 1)
        if pop() != ")" or op not in ("+", "-", "x."):
            raise ValueError("unknown operation")
        return _mul(a, b) if op == "x." else _add(a, b, 1 if op == "+" else -1)

    lhs = term()
    if pop() != "=":
        raise ValueError("expected equality")
    residual = _add(lhs, term(), -1)
    if pos != len(tokens):
        raise ValueError("trailing context")
    return residual


def _primitive(m: Matrix) -> Matrix:
    a, b, c, d = m
    if a * d == b * c:
        raise ValueError("singular action")
    scale = gcd(*m) * (1 if (a or b) > 0 else -1)
    return a // scale, b // scale, c // scale, d // scale


def compose(after: Matrix, before: Matrix) -> Matrix:
    a, b, c, d = after
    e, f, g, h = before
    return _primitive((a * e + b * g, a * f + b * h, c * e + d * g, c * f + d * h))


def _domain(m: Matrix, carrier: str) -> str | None:
    a, b, c, d = m
    if carrier == "interval":
        if d * (c + d) <= 0:
            return "pole_on_interval"
        if not ((b == 0 and a + b == c + d) or (b == d and a + b == 0)):
            return "endpoints_not_preserved"
    elif carrier == "scalar":
        if c:
            return "finite_pole"
    elif carrier == "nonzero":
        if not ((b == 0 and c == 0) or (a == 0 and d == 0)):
            return "zero_or_pole"
    elif carrier != "projective":
        raise ValueError("unknown carrier")
    return None


@dataclass(frozen=True)
class Action:
    order: Perm
    matrix: Matrix | None
    rejection: str | None

    def describe(self) -> Row:
        return dict(order=self.order, matrix=self.matrix, rejection=self.rejection)


@dataclass(frozen=True)
class Graph:
    slots: Word
    witness: str
    numerator: Poly
    denominator: Poly
    carrier: str

    @classmethod
    def parse(
        cls, tokens: Word, slots: Word, witness: str, carrier: str, indices: Word = ()
    ) -> Graph:
        if (
            not 1 <= len(slots) <= 5
            or set(indices) & set(slots + (witness,))
            or any(not (i.isidentifier() or i.isdecimal()) for i in indices)
        ):
            raise ValueError("invalid roles or bound index")
        _domain((1, 0, 0, 1), carrier)
        residual = _parse(tokens, slots + (witness,), indices)
        n: Poly = {}
        d: Poly = {}
        for word, value in residual.items():
            if word.count(witness) > 1:
                raise ValueError("nonlinear witness")
            if witness in word:
                d[tuple(x for x in word if x != witness)] = -value
            else:
                n[word] = value
        if not d:
            raise ValueError("witness absent after normalization")
        return cls(slots, witness, n, d, carrier)

    def actions(self) -> tuple[Action, ...]:
        n, d = self.numerator, self.denominator
        # Independent columns identify the *same* matrix for all monomials.
        basis = sorted(n.keys() | d.keys())
        for u, v in combinations(basis, 2):
            x, y, z, w = n.get(u, 0), n.get(v, 0), d.get(u, 0), d.get(v, 0)
            det = x * w - y * z
            if det:
                break
        else:
            raise ValueError("rank deficient, action underdetermined")

        def solve(q: Poly) -> tuple[int, int] | None:
            i, j = q.get(u, 0), q.get(v, 0)
            a, b = i * w - j * z, j * x - i * y
            if any(
                a * n.get(k, 0) + b * d.get(k, 0) != det * q.get(k, 0)
                for k in q.keys() | set(basis)
            ):
                return None
            return a, b

        result = []
        for order in permutations(range(len(self.slots))):
            sigma = {s: self.slots[j] for s, j in zip(self.slots, order, strict=True)}

            def rename(q: Poly) -> Poly:
                def atom(t: str) -> str:
                    name, mark, index = t.partition("@")
                    return sigma[name] + mark + index

                return {tuple(sorted(map(atom, k))): v for k, v in q.items()}

            top, bot = solve(rename(n)), solve(rename(d))
            if top is None or bot is None:
                result.append(Action(order, None, "outside_span"))
                continue
            m = _primitive((*top, *bot))
            result.append(Action(order, m, _domain(m, self.carrier)))
        return tuple(result)

    def describe(self) -> Row:
        return dict(
            slots=self.slots,
            witness=self.witness,
            carrier=self.carrier,
            numerator=sorted(self.numerator.items()),
            denominator=sorted(self.denominator.items()),
            actions=[x.describe() for x in self.actions()],
            scope="equation_only",
        )
