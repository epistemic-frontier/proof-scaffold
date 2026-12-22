# skfd/linker/emit/emit_mm.py
from __future__ import annotations

from skfd.core.diag import Diagnostic, LinkerDiagError
from skfd.core.lir import (
    Axiom,
    Comment,
    ConstDecl,
    DisjointVar,
    EssentialHyp,
    FloatingHyp,
    ScopeEnter,
    ScopeExit,
    Theorem,
    VarDecl,
)
from skfd.core.source_map import SourceMap, SourceMapEntry
from skfd.core.symbols import SymbolDef, SymbolId, SymbolKey
from skfd.linker.emit.compressed import compress, compressed_lines
from skfd.linker.passes.stage2_contracts import ContractIndex
from skfd.linker.passes.stage5_scope import LinearPlan


def emit_mm(
    *,
    symtab: dict[SymbolId, SymbolDef],
    plan: LinearPlan,
    reloc_table: dict[SymbolId, str] | None = None,
    compressed_contracts: ContractIndex | None = None,
    label_lines: dict[str, int] | None = None,
) -> tuple[str, SourceMap]:
    """
    Emit a single .mm text stream from a LinearPlan.
    Returns (content, source_map).
    """
    out: list[str] = []
    map_entries: list[SourceMapEntry] = []

    # helper to resolve name
    def get_name(sid: SymbolId) -> str:
        if reloc_table and sid in reloc_table:
            return reloc_table[sid]
        return symtab[sid].local_name

    arity: dict[SymbolId, int] = {}
    hyp_order: dict[SymbolId, int] = {}

    def stable_key(sid: SymbolId) -> SymbolKey:
        symbol = symtab[sid]
        return symbol.origin_module_id, symbol.local_name, symbol.kind

    # 1. Preamble
    for line in plan.preamble:
        out.append(line)

    # 2. Global Header
    const_names = [get_name(sid) for sid in plan.header_consts]
    if const_names:
        out.append(f"$c {' '.join(const_names)} $.")

    var_names = [get_name(sid) for sid in plan.header_vars]
    if var_names:
        out.append(f"$v {' '.join(var_names)} $.")

    # 3. Body Frames
    extra_lines = 0
    for frame in plan.frames:
        for st in frame.stmts:
            # ConstDecl/VarDecl handled in header (shouldn't differ here, but check just in case)
            if isinstance(st, ConstDecl | VarDecl):
                continue

            # Map the start of this statement to the current line (1-based)
            start_line = len(out) + 1 + extra_lines
            if label_lines is not None and isinstance(st, (Axiom, Theorem)):
                label_lines[get_name(st.label)] = start_line

            # Origin tracking: most statements have origin_ref
            if hasattr(st, "origin_ref") and st.origin_ref >= 0:
                map_entries.append(
                    SourceMapEntry(line=start_line, origin=st.origin_ref)
                )

            if compressed_contracts is not None and isinstance(
                st, (FloatingHyp, EssentialHyp)
            ):
                hyp_order[st.label] = len(hyp_order)
                arity[st.label] = 0

            if isinstance(st, Comment):
                comment = f"$( {st.text} $)"
                extra_lines += len(comment.splitlines()) - 1
                out.append(comment)
            elif isinstance(st, FloatingHyp):
                lab = get_name(st.label)
                tc = get_name(st.typecode)
                v = get_name(st.var)
                out.append(f"{lab} $f {tc} {v} $.")
            elif isinstance(st, EssentialHyp):
                lab = get_name(st.label)
                tc = get_name(st.typecode)
                expr = [get_name(t) for t in st.expr]
                out.append(f"{lab} $e {tc} {' '.join(expr)} $.")
            elif isinstance(st, Axiom):
                lab = get_name(st.label)
                tc = get_name(st.typecode)
                expr = [get_name(t) for t in st.expr]
                out.append(f"{lab} $a {tc} {' '.join(expr)} $.")
            elif isinstance(st, Theorem):
                lab = get_name(st.label)
                tc = get_name(st.typecode)
                expr = [get_name(t) for t in st.expr]
                out.append(f"{lab} $p {tc} {' '.join(expr)} $=")
                if st.compressed is not None:
                    out.extend(
                        compressed_lines(
                            [get_name(sid) for sid in st.compressed.table],
                            st.compressed.code,
                        )
                    )
                elif compressed_contracts is None:
                    out.append("  " + " ".join(get_name(t) for t in st.proof))
                else:
                    contract = compressed_contracts.contracts[st.label]
                    mandatory = sorted(
                        contract.mandatory_vars + contract.mandatory_hyps,
                        key=hyp_order.__getitem__,
                    )
                    try:
                        table, encoded = compress(
                            st.proof, mandatory, arity, stable_key
                        )
                    except ValueError as exc:
                        raise LinkerDiagError(
                            Diagnostic(
                                error_code="E_COMPRESSED_PROOF",
                                message=f"{lab}: {exc}",
                                primary_origin_ref=st.origin_ref,
                            )
                        ) from exc
                    out.extend(
                        compressed_lines([get_name(sid) for sid in table], encoded)
                    )
                out.append("$.")
            elif isinstance(st, DisjointVar):
                vars_ = [get_name(v) for v in st.vars]
                out.append(f"$d {' '.join(vars_)} $.")
            elif isinstance(st, ScopeEnter):
                out.append("${")
            elif isinstance(st, ScopeExit):
                out.append("$}")

            if compressed_contracts is not None and isinstance(st, (Theorem, Axiom)):
                contract = compressed_contracts.contracts[st.label]
                arity[st.label] = len(contract.mandatory_vars) + len(
                    contract.mandatory_hyps
                )

    return "\n".join(out) + "\n", SourceMap(entries=map_entries)
