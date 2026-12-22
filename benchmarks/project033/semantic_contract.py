"""R21 differential adapters. No new production linker or public wire format."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from graphlib import TopologicalSorter
from skfd.core.context import Context
from skfd.core.lir import EssentialHyp, FloatingHyp, Theorem
from skfd.core.origin import OriginTable
from skfd.core.symbols import SymbolInterner
from skfd.core.unit import ProofUnitIR
from skfd.interop.mm import read_unit
from skfd.linker.api import LinkResult
from skfd.linker.emit.emit_mm import emit_mm
from skfd.linker.passes import (
    stage1_resolve,
    stage2_contracts,
    stage3_disjoint,
    stage5_scope,
    stage6_relocation,
)
from skfd.proof.slice import Contract, Hypothesis


@dataclass(frozen=True)
class LinkView:
    frame: Contract
    written: tuple[str, ...]
    executed_names: frozenset[str]


def local_view(entry: Path, label: str) -> LinkView:
    """Project a single resolved namespace. Multi-unit spellings need relocation."""
    symbols = SymbolInterner()
    unit = read_unit(
        entry,
        name="book",
        kind="foundation",
        interner=symbols,
        origins=OriginTable(),
        dependencies={},
    )
    table = symbols.symbol_table()
    index = stage2_contracts.run([unit], table)
    stage3_disjoint.run([unit], table, index)

    def name(sid: int) -> str:
        return table[sid].local_name

    target = next(
        st
        for st in unit.lir_stmts
        if isinstance(st, Theorem) and name(st.label) == label
    )
    public = index.contracts[target.label]
    # Neither numeric ID order nor concatenating the two lists recovers slot order.
    hyps: list[Hypothesis] = []
    for st in unit.lir_stmts:
        if isinstance(st, FloatingHyp) and st.label in public.mandatory_vars:
            hyps.append(
                Hypothesis("$f", name(st.label), (name(st.typecode), name(st.var)))
            )
        if isinstance(st, EssentialHyp) and st.label in public.mandatory_hyps:
            hyps.append(
                Hypothesis(
                    "$e", name(st.label), (name(st.typecode), *map(name, st.expr))
                )
            )
    dv = frozenset(
        (min(name(x), name(y)), max(name(x), name(y))) for x, y in public.distinct_vars
    )
    frame = Contract(tuple(hyps), (name(target.typecode), *map(name, target.expr)), dv)
    return LinkView(
        frame,
        tuple(map(name, target.references)),
        frozenset(map(name, index.details[target.label].direct_dependencies)),
    )


def visibility_order(units: list[ProofUnitIR]) -> list[ProofUnitIR]:
    """Research control for resolved units. Do not decode proofs to sort them."""
    by_id = {u.unit_id: u for u in units}
    if len(by_id) != len(units):
        raise ValueError("Duplicate unit")
    owner = {label: u.unit_id for u in units for label in u.exports}
    graph: dict[str, set[str]] = {}
    for unit in units:
        graph[unit.unit_id] = {
            owner[token]
            for st in unit.lir_stmts
            if isinstance(st, Theorem)
            for token in st.references
            if token in owner and owner[token] != unit.unit_id
        }
        if unit.kind == "foundation" and graph[unit.unit_id]:
            raise ValueError("Foundation must not depend on other units")
    ordered = [by_id[key] for key in TopologicalSorter(graph).static_order()]
    # Same tie policy as Stage 4, including an empty compressed table.
    return sorted(ordered, key=lambda u: u.kind != "foundation")


def link_after_ordering(
    units: list[ProofUnitIR], origins: OriginTable, symbols: SymbolInterner
) -> LinkResult:
    """Change only how Stage 4 gets its input. All other passes are shared."""
    ctx = Context(origins, symbols, symbols.symbol_table())
    resolved = stage1_resolve.run(ctx=ctx, units=units, conformance_level=1)
    ordered = visibility_order(resolved)
    index = stage2_contracts.run(ordered, ctx.symtab)
    stage3_disjoint.run(ordered, ctx.symtab, index)
    text, locations = emit_mm(
        symtab=ctx.symtab,
        plan=stage5_scope.run(ordered, ctx.symtab),
        reloc_table=stage6_relocation.run(ctx.symtab),
        compressed_contracts=None,
    )
    return LinkResult(text, locations, ctx)


def census(stream: Iterable[bytes], expected: str) -> Counter[str]:
    assertions: set[str] = set()
    counts: Counter[str] = Counter(ordinary=0, floating_after_essential=0)
    digest = sha256()
    for raw in stream:
        digest.update(raw)
        counts["rows"] += 1
        row = json.loads(raw)
        if row[0] == "F":
            _, label, hypotheses, dv, _ = row
            assertions.add(label)
            counts["frames"] += 1
            counts["with_dv"] += bool(dv)
            essential = False
            for kind, *_ in hypotheses:
                if kind == "$e":
                    essential = True
                elif kind == "$f" and essential:
                    counts["floating_after_essential"] += 1
                    break
        elif row[0] == "P":
            _, label, compressed, written, calls = row
            counts["compressed" if compressed else "ordinary"] += 1
            counts["repeated_call"] += any(n > 1 for _, n in calls)
            if compressed:
                # A header can also name optional hypotheses. Count only assertions.
                unused = set(written).intersection(assertions).difference(dict(calls))
                counts["unused_header_assertion"] += bool(unused)
                counts["unused_entries_distinct_per_proof"] += len(unused)
    if digest.hexdigest() != expected:
        raise ValueError(f"Unexpected R18 stream digest {digest.hexdigest()}")
    return counts
