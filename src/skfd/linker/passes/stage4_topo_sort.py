"""Order resolved units by written visibility before interpreting proof slots."""

from __future__ import annotations

import graphlib
from typing import TYPE_CHECKING

from skfd.core.diag import Diagnostic, LinkerDiagError
from skfd.core.lir import Axiom, EssentialHyp, FloatingHyp, Theorem
from skfd.core.unit import ProofUnitIR

if TYPE_CHECKING:
    from skfd.linker.passes.stage2_contracts import ContractIndex


def cycle_error(cycle: list[str], origin: int) -> LinkerDiagError:
    return LinkerDiagError(
        Diagnostic(
            error_code="E_DEPENDENCY_CYCLE",
            message="Circular dependency detected between units: " + " -> ".join(cycle),
            primary_origin_ref=origin,
            details={"cycle": cycle},
            origin_chain=({"stage": 4},),
        )
    )


def foundation_error(unit_id: str, owner: str, origin: int) -> LinkerDiagError:
    return LinkerDiagError(
        Diagnostic(
            error_code="E_FOUNDATION_DEPENDENCY",
            message=f"Foundation {unit_id} depends on unit {owner}",
            primary_origin_ref=origin,
            details={"unit_id": unit_id, "owner_unit_id": owner},
            origin_chain=({"stage": 4},),
        )
    )


def run(
    units: list[ProofUnitIR], contracts: ContractIndex | None = None
) -> list[ProofUnitIR]:
    """Retain the old second argument for callers of the individual pass.

    Written slots include unused labels. Decoding with a provisional frame can
    both reject a legal slot and select a different in-bounds label.
    """
    by_id = {u.unit_id: u for u in units}
    # Stage 1 checks access. Even compatibility mode must order the actual
    # definition before a use, regardless of redundant export lists.
    owner = {
        st.label: u.unit_id
        for u in units
        for st in u.lir_stmts
        if isinstance(st, (Axiom, Theorem, FloatingHyp, EssentialHyp))
    }
    # Insertion order makes the graphlib tie and cycle rules reproducible.
    graph: dict[str, dict[str, None]] = {}
    for unit in units:
        uid = unit.unit_id
        if uid in graph:
            raise LinkerDiagError(
                Diagnostic("E_DUPLICATE_UNIT", f"Duplicate unit {uid}", unit.origin_ref)
            )
        deps = graph[uid] = {}
        for stmt in unit.lir_stmts:
            if isinstance(stmt, Theorem):
                for sid in stmt.references:
                    dependency = owner.get(sid)
                    if dependency is None or dependency == uid:
                        continue
                    if unit.kind == "foundation":
                        raise foundation_error(uid, dependency, stmt.origin_ref)
                    deps[dependency] = None
    try:
        ordered = list(graphlib.TopologicalSorter(graph).static_order())
    except graphlib.CycleError as exc:
        cycle = list(exc.args[1])
        raise cycle_error(cycle, by_id[cycle[0]].origin_ref) from exc
    # A foundation supplies mandatory slots even to an empty written table.
    return sorted((by_id[uid] for uid in ordered), key=lambda u: u.kind != "foundation")
