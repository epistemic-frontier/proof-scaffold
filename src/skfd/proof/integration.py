"""Reintegrate committed normal proofs into a complete Metamath database."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from graphlib import TopologicalSorter

from skfd.linker.emit.compressed import compress, compressed_lines
from skfd.verifier.axiom_audit import iter_mm_tokens

from .slice import Contract, TheoremSlice


def _statements(text: str) -> Iterator[list[str]]:
    tokens = iter_mm_tokens(text)
    for first in tokens:
        statement = [first]
        if first not in {"${", "$}"}:
            for token in tokens:
                statement.append(token)
                if token == "$.":
                    break
        yield statement


def emit_committed(
    data: bytes,
    digest: str,
    edits: Mapping[str, tuple[str, ...]],
    edges: Mapping[str, frozenset[str]],
) -> bytes:
    if not edits:
        return data
    text = data.decode("utf-8")
    header: list[str] = []
    body: list[str] = []
    available: set[str] = set()
    delayed: dict[str, tuple[str, ...]] = {}
    reserved: set[str] = set()

    for statement in _statements(text):
        label = statement[0]
        reserved.add(label)
        if label in {"$v", "$c"}:
            reserved.update(statement[1:-1])
        if label == "$c":
            header.append(" ".join(statement))
            continue
        if statement[1:2] == ["$p"]:
            start = statement.index("$=") + 1
            proof = edits.get(label)
            if not edges[label].issubset(available):
                delayed[label] = (
                    proof if proof is not None else tuple(statement[start:-1])
                )
                continue
            if proof is not None:
                statement[start:-1] = proof
            available.add(label)
        elif statement[1:2] == ["$a"]:
            available.add(label)
        body.append(" ".join(statement))

    if delayed:
        # Close even the base's top-level hypotheses before restoring a delayed
        # theorem's original frame. A later global DV must not strengthen it.
        body = ["${", *body, "$}"]
        frames = {
            env.target: env
            for env in TheoremSlice._scan(data, set(delayed), digest, None, {}, None)
        }
        graph = TopologicalSorter(
            {
                label: sorted(dep for dep in edges[label] if dep in delayed)
                for label in delayed
            }
        )
        next_id = 0
        for label in graph.static_order():
            env = frames[label]
            body.append("${")
            # The public frame needs every essential premise. The edited proof
            # can also push an optional floating hypothesis for a dummy variable.
            variables = set(env.variables.intersection(env.conclusion))
            for hyp in env.hypotheses.values():
                if hyp.kind == "$e":
                    variables.update(env.variables.intersection(hyp.formula))
            for name in env.hypotheses.keys() & delayed[label]:
                hyp = env.hypotheses[name]
                if hyp.kind == "$f":
                    variables.add(hyp.formula[1])
            if variables:
                body.append("$v " + " ".join(sorted(variables)) + " $.")
            body.extend(
                f"$d {x} {y} $."
                for x, y in sorted(env.disjoint)
                if x in variables and y in variables
            )
            aliases: dict[str, str] = {}
            for hyp in env.hypotheses.values():
                if hyp.kind == "$f" and hyp.formula[1] not in variables:
                    continue
                while f"ws.h{next_id}" in reserved:
                    next_id += 1
                alias = f"ws.h{next_id}"
                next_id += 1
                aliases[hyp.label] = alias
                body.append(f"{alias} {hyp.kind} {' '.join(hyp.formula)} $.")
            rpn = " ".join(aliases.get(step, step) for step in delayed[label])
            body.extend([f"{label} $p {' '.join(env.conclusion)} $= {rpn} $.", "$}"])
    return ("\n".join([*header, *body]) + "\n").encode("ascii")


def rebuild_committed(
    data: bytes, digest: str, edits: Mapping[str, tuple[str, ...]]
) -> bytes:
    """Cold workspace rebuild from the pinned normal base and captured proof edits."""
    assertions: set[str] = set()
    edges: dict[str, frozenset[str]] = {}
    for statement in _statements(data.decode("utf-8")):
        if statement[1:2] == ["$p"] and statement[0] not in edits:
            start = statement.index("$=") + 1
            edges[statement[0]] = frozenset(
                label for label in statement[start:-1] if label in assertions
            )
        if statement[1:2] in (["$a"], ["$p"]):
            assertions.add(statement[0])
    # An edited proof can reference a helper declared later in the original base.
    for target, steps in edits.items():
        edges[target] = frozenset(step for step in steps if step in assertions)
    return emit_committed(data, digest, edits, edges)


def compress_committed(data: bytes) -> bytes:
    """Encode the already integrated normal database using its final scoped labels."""
    contracts: dict[str, Contract] = {}
    # Reuse the scope scanner on the reordered artifact. An empty target set
    # collects assertion frames without retaining any proofs or theorem slices.
    for _ in TheoremSlice._scan(data, set(), "", None, contracts, None):
        pass
    lines = []
    for statement in _statements(data.decode("utf-8")):
        if statement[1:2] != ["$p"]:
            lines.append(" ".join(statement))
            continue
        start = statement.index("$=") + 1
        proof = statement[start:-1]
        mandatory = [h.label for h in contracts[statement[0]].hypotheses]
        names = list(dict.fromkeys([*mandatory, *proof]))
        ids = {name: i for i, name in enumerate(names)}
        arity = {
            i: len(contracts[name].hypotheses) if name in contracts else 0
            for i, name in enumerate(names)
        }
        table, encoded = compress(
            [ids[name] for name in proof],
            [ids[name] for name in mandatory],
            arity,
            lambda i: ("", names[i], "Label"),
        )
        lines.append(" ".join(statement[:start]))
        lines.extend(compressed_lines([names[i] for i in table], encoded))
        lines.append("$.")
    return ("\n".join(lines) + "\n").encode("ascii")
