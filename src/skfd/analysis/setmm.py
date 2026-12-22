"""Optional token patterns for the set.mm dialect."""

from __future__ import annotations


def split_outer(tokens: list[str], op: str) -> list[list[str]]:
    """Split a parenthesized connective only at its outermost level."""
    if tokens[:1] != ["("] or tokens[-1:] != [")"]:
        return []
    start = 1
    parts = []
    depth = 0
    for i, t in enumerate(tokens[1:-1], 1):
        if t == "(":
            depth += 1
        elif t == ")":
            depth -= 1
            if depth < 0:
                return []
        elif depth == 0 and t == op:
            parts.append(tokens[start:i])
            start = i + 1
    if depth or not parts:
        return []
    return [*parts, tokens[start:-1]]
