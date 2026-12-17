"""Checked proof DAGs, source spans and exact inlining for lemma extraction."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field

from skfd.linker.emit.compressed import compress, compressed_lines

from .cost import CostIndex, Entry, _Meter
from .slice import Contract, Hypothesis

Node = tuple[str, tuple[int, ...]]
Graph = tuple[Node, ...]
Steps = tuple[str, ...]
Edit = tuple[int, int, bytes]


class Skip(Exception):
    """A candidate lies outside the supported fragment or the local search budget."""


class Collector(_Meter):
    def __init__(self, only: Collection[str] | None = None) -> None:
        super().__init__()
        self.only = only
        self.graphs: dict[str, Graph] = {}

    def record_assertion(self, label: str, kind: str, stat: list[str]) -> None:
        super().record_assertion(label, kind, stat)
        if (
            kind != "$p"
            or stat[0] != "|-"
            or (self.only is not None and label not in self.only)
        ):
            return
        proof = self._proof
        steps = self.compressed_steps(stat, proof) if proof[0] == "(" else iter(proof)
        stack: list[int] = []
        saved: list[int] = []
        nodes: dict[Node, int] = {}
        for step in steps:
            if step is None:
                saved.append(stack[-1])
            elif isinstance(step, int):
                stack.append(saved[step])
            else:
                start = len(stack) - len(self.hypothesis_order.get(step, ()))
                key = (step, tuple(stack[start:]))
                del stack[start:]
                stack.append(nodes.setdefault(key, len(nodes)))
        self.graphs[label] = tuple(nodes)


@dataclass(frozen=True)
class Span:
    insert: int
    start: int
    end: int
    compressed: bool


@dataclass
class Layout:
    proofs: dict[str, Span] = field(default_factory=dict)
    defined: dict[str, int] = field(default_factory=dict)
    globals: list[tuple[int, Hypothesis]] = field(default_factory=list)
    occupied: set[str] = field(default_factory=set)
    first_dv: int | None = None

    @classmethod
    def scan(cls, data: bytes) -> Layout:
        """Locate edits in verified text. Keep every byte outside proof bodies."""
        layout = cls()
        depth = last = start = 0
        in_comment = in_proof = global_essential = False
        header: list[str] = []
        for match in re.finditer(rb"\S+", data):
            raw = match[0]
            if in_comment or raw == b"$(":
                in_comment = raw != b"$)"
                continue
            if raw == b"${":
                depth += 1
            elif raw == b"$}":
                depth -= 1
            elif raw == b"$=":
                start = match.end()
                in_proof = True
                continue
            elif raw == b"$.":
                op = header[0] if header[0].startswith("$") else header[1]
                label = header[0]
                if op in {"$a", "$p"}:
                    layout.defined[label] = match.end()
                if op == "$p" and not global_essential:
                    body = data[start : match.start()]
                    if b"$(" not in body:
                        layout.proofs[label] = Span(
                            last, start, match.start(), body.lstrip().startswith(b"(")
                        )
                if depth == 0:
                    if op == "$e":
                        global_essential = True
                    if op == "$d" and layout.first_dv is None:
                        layout.first_dv = match.end()
                    if op == "$f":
                        layout.globals.append(
                            (match.end(), Hypothesis("$f", label, tuple(header[2:])))
                        )
                in_proof = False
                header.clear()
            else:
                if not in_proof:
                    token = raw.decode("ascii")
                    layout.occupied.add(token)
                    header.append(token)
                continue
            if depth == 0:
                last = match.end()
        return layout


def splice(source: bytes, edits: Iterable[Edit]) -> bytes:
    pieces: list[bytes] = []
    cursor = 0
    for start, end, replacement in sorted(edits):
        if start < cursor or end < start:
            raise ValueError("overlapping source edits")
        pieces.extend((source[cursor:start], replacement))
        cursor = end
    pieces.append(source[cursor:])
    return b"".join(pieces)


def normal(
    graph: Graph, substitutions: Mapping[int, tuple[str, tuple[int, ...]]]
) -> Steps:
    """Expand only for the repository encoder, never for proof identity checks."""
    pending = [len(graph) - 1]
    out = []
    visited = 0
    while pending:
        i = pending.pop()
        if i < 0:
            out.append(substitutions.get(~i, graph[~i])[0])
            continue
        visited += 1
        if visited > 32768:
            raise Skip("large body")
        pending.append(~i)
        pending.extend(reversed(substitutions.get(i, graph[i])[1]))
    return tuple(out)


@dataclass(frozen=True)
class Encoding:
    text: bytes
    operations: int


def encode(
    entries: Mapping[str, Entry],
    frame: Contract,
    proof: Steps,
    compressed: bool,
    extra: str = "",
    arity: int = 0,
) -> Encoding:
    if not compressed:
        return Encoding((" " + " ".join(proof) + " ").encode("ascii"), len(proof))
    mandatory = [h.label for h in frame.hypotheses]
    names = list(dict.fromkeys([*mandatory, *proof]))
    ids = {name: i for i, name in enumerate(names)}
    counts = {
        i: len(entries[t].contract.hypotheses)
        if t in entries
        else (arity if t == extra else 0)
        for i, t in enumerate(names)
    }
    table, code = compress(
        [ids[k] for k in proof],
        [ids[k] for k in mandatory],
        counts,
        lambda i: ("", names[i], "Label"),
    )
    lines = compressed_lines([names[i] for i in table], code)
    ops = sum(c <= "T" or c == "Z" for c in code)
    return Encoding(("\n" + "\n".join(lines) + " ").encode("ascii"), ops)


def expand_equal(
    original: Graph, rewritten: Graph, helpers: Mapping[str, tuple[Steps, Graph]]
) -> bool:
    """Intern into the original graph. Equality here compares terms, not hashes."""
    ids = {node: i for i, node in enumerate(original)}

    def intern(k: str, args: tuple[int, ...]) -> int:
        return ids.setdefault((k, args), len(ids))

    built: list[int] = []
    for label, children in rewritten:
        args = tuple(built[j] for j in children)
        if label not in helpers:
            built.append(intern(label, args))
            continue
        slots, body = helpers[label]
        assignment = dict(zip(slots, args, strict=True))
        block: list[int] = []
        for key, cs in body:
            if key in helpers:
                raise ValueError("nested extracted lemmas are unsupported")
            block.append(
                assignment[key]
                if key in assignment
                else intern(key, tuple(block[c] for c in cs))
            )
        built.append(block[-1])
    return built[-1] == len(original) - 1


def check_result(
    before: CostIndex,
    graphs: Mapping[str, Graph],
    data: bytes,
    added: set[str],
    changed: set[str],
    protect: Collection[str],
) -> tuple[CostIndex, int]:
    from .cost_advice import impact

    reader = Collector(changed | added)
    after = CostIndex._checked(data, None, reader)
    delta = impact(before, after, protect=protect)
    if after.entries.keys() - before.entries.keys() != added or delta[
        "edits"
    ] != sorted(changed):
        raise ValueError("unplanned assertions or edits")
    templates = {
        k: (
            tuple(h.label for h in after.entries[k].contract.hypotheses),
            reader.graphs[k],
        )
        for k in added
    }
    for k in changed:
        if not expand_equal(graphs[k], reader.graphs[k], templates):
            raise ValueError(f"inlining failed: {k}")
    affected = 0
    for k, e in before.entries.items():
        new = after.entries[k].cost
        if new.profile != e.cost.profile or new.axioms != e.cost.axioms:
            raise ValueError(f"logical profile or axiom support changed: {k}")
    rows = delta["affected"]
    if isinstance(rows, dict):
        affected = len(rows)
    return after, affected
