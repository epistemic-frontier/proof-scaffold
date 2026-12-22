# skfd/linker/api.py
from __future__ import annotations

from dataclasses import dataclass, field

from skfd.core.context import Context
from skfd.core.diag import Diagnostic, LinkerDiagError
from skfd.core.origin import OriginTable
from skfd.core.source_map import SourceMap
from skfd.core.symbols import SymbolInterner
from skfd.core.unit import ProofUnitIR

from .emit.emit_mm import emit_mm
from .passes.stage1_resolve import run as stage1_run
from .passes.stage2_contracts import ContractIndex
from .passes.stage2_contracts import run as stage2_extract
from .passes.stage3_disjoint import run as stage3_enrich
from .passes.stage4_topo_sort import run as stage4_topo_sort
from .passes.stage5_scope import run as stage5_planning
from .passes.stage6_relocation import run as stage6_relocate


@dataclass(frozen=True)
class LinkResult:
    mm_text: str
    source_map: SourceMap
    ctx: Context
    label_lines: dict[str, int] = field(default_factory=dict, compare=False, repr=False)


@dataclass(frozen=True)
class Prepared:
    ctx: Context
    units: list[ProofUnitIR]
    contracts: ContractIndex
    relocation: dict[int, str]


def resolve(
    units: list[ProofUnitIR],
    origin_table: OriginTable,
    interner: SymbolInterner,
    conformance_level: int,
) -> tuple[Context, list[ProofUnitIR]]:
    """Shared Python policy boundary for resolved symbols and package access."""
    # Stage1: lint/resolution baseline (bootstrap assumes Stage0 already interned)
    ctx = Context(
        origin_table=origin_table, interner=interner, symtab=interner.symbol_table()
    )
    try:
        units1 = stage1_run(ctx=ctx, units=units, conformance_level=conformance_level)
    except LinkerDiagError:
        raise
    except Exception as e:  # wrap as diagnostic
        raise LinkerDiagError(
            Diagnostic(
                error_code="E_INTERNAL_INVARIANT",
                message="unexpected internal error",
                primary_origin_ref=0,
                details={"exc": repr(e)},
            )
        ) from e
    return ctx, units1


def prepare(
    units: list[ProofUnitIR],
    origin_table: OriginTable,
    interner: SymbolInterner,
    conformance_level: int,
) -> Prepared:
    """Linking and browsing must decode exactly the same final slots."""
    ctx, resolved = resolve(units, origin_table, interner, conformance_level)
    ordered = stage4_topo_sort(resolved)
    contracts = stage2_extract(ordered, ctx.symtab)
    stage3_enrich(ordered, ctx.symtab, contracts)
    return Prepared(ctx, ordered, contracts, stage6_relocate(ctx.symtab))


class LinkerV1:
    @staticmethod
    def link(
        *,
        units: list[ProofUnitIR],
        origin_table: OriginTable,
        interner: SymbolInterner,
        conformance_level: int = 0,
        compressed: bool = False,
    ) -> LinkResult:
        linked = prepare(units, origin_table, interner, conformance_level)
        ctx = linked.ctx
        plan = stage5_planning(linked.units, ctx.symtab)
        lines: dict[str, int] = {}
        mm_text, source_map = emit_mm(
            symtab=ctx.symtab,
            plan=plan,
            reloc_table=linked.relocation,
            label_lines=lines,
            compressed_contracts=linked.contracts if compressed else None,
        )
        return LinkResult(
            mm_text=mm_text, source_map=source_map, ctx=ctx, label_lines=lines
        )
