"""Price the bounded classical case compiler without allocating proof streams.

Use lengths of syntax and proof RPN, never character lengths. The emitted
proof is measured again by CostIndex. See _reversal_tautology.entail.
"""

from __future__ import annotations

from functools import lru_cache
from .slice import Formula


@lru_cache(maxsize=6)
def _contexts(n: int) -> tuple[int, list[tuple[int, list[int]]]]:
    # pm2.61i, then pm2.61dan at each prefix. Leave the goal length out.
    cost = 2
    rows: list[tuple[int, list[int]]] = [(0, [])]
    for d in range(n):
        more = []
        for p, old in rows:
            if d:
                cost += p + 2
            for w in (1, 2):  # positive and negative literals
                ctx = p + w + int(d != 0)
                lifted = [v + p + w + 1 for v in old]
                lifted.append(ctx + int(d == 0))
                more.append((ctx, lifted))
        rows = more
    return cost, rows


def count(hyps: tuple[Formula, ...], goal: Formula) -> int:
    names = list(dict.fromkeys(t for f in (*hyps, goal) for t in f if t.isidentifier()))
    n = len(names)
    if not 1 <= n <= 5:
        raise ValueError("case price expects 1..5 variables")
    # Leaf proof costs depend on assumption lengths, including the sign.
    weights, contexts = _contexts(n)
    # At each extension adantr cites the old (signed) assumption once.
    instructions: list[tuple[str, int, int]] = []

    def parse(f: Formula) -> int:
        it = iter(f)

        def expr() -> int:
            x = next(it)
            if x == "(":
                a = expr()
                op = next(it)
                b = expr()
                if next(it) != ")":
                    raise ValueError("unclosed formula")
                instructions.append((op, a, b))
                return a + b + 1
            if x == "-.":
                size = expr()
                instructions.append((x, size, 0))
                return size + 1
            instructions.append(("atom", names.index(x), 0))
            return 1

        length = expr()
        if next(it, None) is not None:
            raise ValueError("trailing tokens")
        return length

    sizes = [parse(f) for f in hyps]
    length = parse(goal)
    for a in reversed(sizes):
        instructions.append(("->", a, length))
        weights += a + length + 2
        length += a + 1
    weights += length * ((1 << n) - 1)
    for row, (p, old) in enumerate(contexts):
        stack: list[tuple[bool, int]] = []
        for op, lhs, rhs in instructions:
            if op == "atom":
                neg = (row >> (n - 1 - lhs)) & 1
                stack.append((not neg, old[lhs] + (n - 1 - lhs) * (1 + neg)))
                continue
            y, cy = stack.pop()
            if op == "-.":
                stack.append((not y, cy + (p + lhs + 1 if y else 0)))
                continue
            x, cx = stack.pop()
            s = lhs + rhs
            base = p + s + 1
            if op == "->":
                stack.append(
                    (not x or y, base + (cx if not x else cy if y else cx + cy))
                )
            elif op == "/\\":
                if x and y:
                    stack.append((True, base + cx + cy))
                else:
                    stack.append(
                        (False, p + 2 * s + 3 + (lhs + cx if not x else rhs + cy))
                    )
            elif op == "\\/":
                if x or y:
                    stack.append((True, base + (cx if x else cy)))
                else:
                    stack.append((False, 2 * p + 4 * s + 10 + cx + cy))
            elif op == "<->":
                stack.append(
                    (x == y, (base if x == y else 2 * p + 4 * s + 5) + cx + cy)
                )
            else:
                raise ValueError("unsupported connective")
        if len(stack) != 1 or not stack[0][0]:
            raise ValueError("unproved obligation")
        weights += stack[0][1]
    return weights
