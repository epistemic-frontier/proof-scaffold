"""Integer frame and checkpoint layout shared by the installed and benchmark checkers."""

from __future__ import annotations

from array import array
from types import ModuleType
from typing import NamedTuple, Protocol

from .session import Checkpoint
from .slice import TheoremSlice


Fault = tuple[str, int, list[int], list[int]]


class EditedPrefix(Protocol):
    position: int | None
    allocated_words: int
    restores: int
    saves: int
    copied_words: int

    def before_edit(
        self, start: int, inserted: int, *, prefix_unchanged: bool = False
    ) -> None: ...


class Kernel(Protocol):
    def check_recording(
        self, start: int, stop: int, steps: list[int], warm: bool, suffix: bool
    ) -> tuple[
        tuple[int, int, Fault | None, int | None],
        tuple[list[list[int]], list[tuple[int, list[int]]]],
    ]: ...

    def new_prefix_cache(
        self, limit: int, *, midpoint: bool = False, placement: str | None = None
    ) -> EditedPrefix: ...

    def check(
        self, start: int, stop: int, steps: list[int], warm: bool, suffix: bool
    ) -> tuple[int, int, Fault | None]: ...

    def check_revision(
        self,
        start: int,
        stop: int,
        steps: list[int],
        warm: bool,
        suffix: bool,
        resume: tuple[int, int] | None,
        prefix: EditedPrefix | None = None,
    ) -> tuple[int, int, Fault | None, int | None]: ...

    def check_segments(
        self,
        segments: list[tuple[int, int, list[int]]],
        warm: bool,
        suffix: bool,
        resume: tuple[int, int] | None,
        prefix: EditedPrefix | None = None,
    ) -> tuple[int, int, Fault | None, int | None]: ...


def dictionary(entries: list[str]) -> dict[str, int]:
    return {name: i for i, name in enumerate(sorted(set(entries)))}


def frame_symbols(env: TheoremSlice) -> dict[str, int]:
    symbols = dictionary([*env.constants, *env.variables])
    # A provider can have a floating variable whose scope ended before the target.
    formal = {
        h.formula[1]
        for r in env.imports.values()
        for h in r.hypotheses
        if h.kind == "$f"
    }
    for name in sorted(formal - symbols.keys()):
        symbols[name] = len(symbols)
    return symbols


def image_sections(
    env: TheoremSlice, points: dict[int, Checkpoint]
) -> list[array[int]]:
    labels = dictionary([*env.hypotheses, *env.imports])
    symbols = frame_symbols(env)
    proof = array("I", (labels.get(label, len(labels)) for label in env.proof))
    formula_offsets, tokens = array("I", [0]), array("I")
    checkpoint_offsets, ids = array("I", [0]), array("I")
    interned: dict[tuple[str, ...], int] = {}
    for position in sorted(points):
        stack, opened = points[position]
        if opened:
            raise ValueError("open checkpoint")
        for formula in stack:
            if formula not in interned:
                interned[formula] = len(interned)
                tokens.extend(symbols[s] for s in formula)
                formula_offsets.append(len(tokens))
            ids.append(interned[formula])
        checkpoint_offsets.append(len(ids))
    parts = [proof, formula_offsets, tokens, checkpoint_offsets, ids]
    offsets = array("I", [len(parts) + 1])
    for part in parts:
        offsets.append(offsets[-1] + len(part))
    return [offsets, *parts]


RuleRow = tuple[list[tuple[bool, list[int]]], list[int]]
DvSpec = tuple[set[int], set[tuple[int, int]], dict[int, list[tuple[int, int]]]]


class FrameTables(NamedTuple):
    symbols: dict[str, int]
    labels: dict[str, int]
    hyps: list[list[int] | None]
    rules: list[RuleRow | None]
    goal: list[int]
    dv: DvSpec | None


def frame_tables(env: TheoremSlice) -> FrameTables:
    """Use one symbol and slot order across packed and editable readers."""
    symbols = frame_symbols(env)
    labels = dictionary([*env.hypotheses, *env.imports])
    rules = []
    rule_pairs = {}
    hyps = []
    for label in labels:
        hyp = env.hypotheses.get(label)
        hyps.append([symbols[t] for t in hyp.formula] if hyp else None)
        rule = env.imports.get(label)
        if rule and rule.disjoint:
            slots = {
                h.formula[1]: i for i, h in enumerate(rule.hypotheses) if h.kind == "$f"
            }
            rule_pairs[labels[label]] = [
                (slots[x], slots[y]) for x, y in sorted(rule.disjoint)
            ]
        rules.append(
            (
                [
                    (h.kind == "$f", [symbols[t] for t in h.formula])
                    for h in rule.hypotheses
                ],
                [symbols[t] for t in rule.conclusion],
            )
            if rule
            else None
        )
    goal = [symbols[t] for t in env.conclusion]
    if rule_pairs:
        variables = {symbols[v] for v in env.variables}
        active = {(symbols[x], symbols[y]) for x, y in env.disjoint}
        return FrameTables(
            symbols, labels, hyps, rules, goal, (variables, active, rule_pairs)
        )
    return FrameTables(symbols, labels, hyps, rules, goal, None)


def build_kernel(
    module: ModuleType, words: memoryview, env: TheoremSlice
) -> tuple[Kernel, dict[str, int], list[str]]:
    symbols, labels, hyps, rules, goal, dv = frame_tables(env)
    if dv:
        kernel = module.PackedKernel(words, hyps, rules, goal, dv=dv)
    else:
        kernel = module.PackedKernel(words, hyps, rules, goal)
    return kernel, labels, list(symbols)
