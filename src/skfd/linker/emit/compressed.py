"""Metamath compressed proof encoding, scoped to a single theorem."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence

from skfd.core.symbols import SymbolId, SymbolKey


def _index(number: int) -> str:
    """Encode a positive one-based index."""
    prefix, digit = divmod(number - 1, 20)
    chars = [chr(ord("A") + digit)]
    while prefix:
        prefix, digit = divmod(prefix - 1, 5)
        chars.append(chr(ord("U") + digit))
    return "".join(reversed(chars))


def compress(
    proof: Sequence[SymbolId],
    mandatory: Sequence[SymbolId],
    arity: Mapping[SymbolId, int],
    stable_key: Callable[[SymbolId], SymbolKey],
) -> tuple[list[SymbolId], str]:
    # A node is a label followed by its children, in stack order.
    interned: dict[tuple[int, ...], int] = {}
    nodes: list[tuple[int, ...]] = []
    incoming: list[int] = []
    stack: list[int] = []
    for step, label in enumerate(proof):
        if label not in arity:
            raise ValueError(f"unknown proof label at step {step}: {label}")
        count = arity[label]
        if count > len(stack):
            raise ValueError(f"stack underflow at step {step}")
        children = tuple(stack[-count:]) if count else ()
        if count:
            del stack[-count:]
        key = (label, *children)
        node = interned.get(key)
        if node is None:
            node = interned[key] = len(nodes)
            nodes.append(key)
            incoming.append(0)
            for child in children:
                incoming[child] += 1
        stack.append(node)
    if len(stack) != 1:
        raise ValueError(f"expected one final stack entry, found {len(stack)}")

    # Negative work items finish a node. Negative output ops recall a saved
    # formula, non-negative ops are labels, and None marks Z.
    work = stack
    ops: list[int | None] = []
    saved: dict[int, int] = {}
    while work:
        item = work.pop()
        if item < 0:
            node = ~item
            ops.append(nodes[node][0])
            if incoming[node] >= 2:
                saved[node] = len(saved)
                ops.append(None)
        elif item in saved:
            ops.append(~saved[item])
        elif len(nodes[item]) == 1:
            ops.append(nodes[item][0])
        else:
            work.append(~item)
            work.extend(reversed(nodes[item][1:]))

    slots = {label: i for i, label in enumerate(mandatory, 1)}
    freq = Counter(op for op in ops if op is not None and op >= 0 and op not in slots)
    table = sorted(freq, key=lambda label: (-freq[label], stable_key(label)))
    slots.update((label, i) for i, label in enumerate(table, len(mandatory) + 1))
    encoded = [
        "Z" if op is None else _index(slots[op] if op >= 0 else len(slots) - op)
        for op in ops
    ]
    return table, "".join(encoded)


def compressed_lines(labels: Sequence[str], encoded: str) -> list[str]:
    """Lay out one compressed label table and operation stream."""
    lines = []
    line = "  ("
    for token in [*labels, ")"]:
        if len(line) + 1 + len(token) > 80:
            lines.append(line)
            line = "  " + token
        else:
            line += " " + token
    lines.append(line)
    lines.extend("  " + encoded[i : i + 78] for i in range(0, len(encoded), 78))
    return lines
