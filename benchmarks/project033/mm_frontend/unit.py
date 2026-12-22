"""Batch adapters for the private R23 ordered-unit feature."""

from __future__ import annotations

from collections.abc import Sequence
from importlib import import_module
from typing import Protocol, cast

from skfd.core import lir
from skfd.core.symbols import SymbolInterner
from skfd.core.unit import ProofUnitIR, UnitKind

from . import Plan, Resolver

NONE = 2**32 - 1
KINDS = ("foundation", "library", "application")
TYPES = ("Const", "Var", "Label")
OPS = ("${", "$}", "$c", "$v", "$d", "$f", "$e", "$a", "$p", "comment")
Definition = tuple[str, str, int, int]
Instruction = tuple[int, int, int, int, list[int], list[int], str]
Unit = tuple[str, str, int, int, list[int], list[Instruction]]


class Kernel(Protocol):
    def native_unit(
        self, entry: bytes, resolve: Resolver, name: str, kind: int
    ) -> bytes: ...
    def lir_units(self, defs: list[Definition], units: list[Unit]) -> bytes: ...


def kernel() -> Kernel:
    return cast(Kernel, import_module("skfd_analysis_baseline"))


def native(plan: Plan, name: str = "book", kind: UnitKind = "library") -> bytes:
    # No fresh file resolution and no emitter in this path.
    engine = kernel()
    return plan._run(
        lambda data, resolve: engine.native_unit(data, resolve, name, KINDS.index(kind))
    )


def _position(value: int) -> int:
    if value == -1:
        return NONE
    if not 0 <= value < NONE:
        raise ValueError("invalid LIR position")
    return value


def _instruction(stmt: lir.LIRStmt) -> Instruction:
    label = NONE
    body: list[int] = []
    refs: list[int] = []
    text = ""
    if isinstance(stmt, lir.ScopeEnter | lir.ScopeExit):
        op = 0 if isinstance(stmt, lir.ScopeEnter) else 1
    elif isinstance(stmt, lir.ConstDecl | lir.VarDecl):
        op = 2 if isinstance(stmt, lir.ConstDecl) else 3
        body = stmt.tokens
    elif isinstance(stmt, lir.DisjointVar):
        op, body = 4, stmt.vars
    elif isinstance(stmt, lir.FloatingHyp):
        op, label, body = 5, stmt.label, [stmt.typecode, stmt.var]
    elif isinstance(stmt, lir.Comment):
        op, text = 9, stmt.text
    else:
        label, body = stmt.label, [stmt.typecode, *stmt.expr]
        if isinstance(stmt, lir.Theorem):
            op, refs = 8, stmt.references
            if stmt.compressed is not None:
                text = stmt.compressed.code
                if not text or stmt.proof:
                    raise ValueError("malformed compressed LIR")
        else:
            op = 6 if isinstance(stmt, lir.EssentialHyp) else 7
    return (
        op,
        label,
        _position(stmt.stmt_id),
        _position(stmt.origin_ref),
        body,
        refs,
        text,
    )


def batch(
    units: Sequence[ProofUnitIR], symbols: SymbolInterner
) -> tuple[list[Definition], list[Unit]]:
    """Preserve the original IDs, unit order and proof representations."""
    table = symbols.symbol_table()
    defs: list[Definition] = []
    for i in range(len(table)):
        d = table[i]
        defs.append(
            (
                d.origin_module_id,
                d.local_name,
                TYPES.index(d.kind),
                _position(d.origin_ref),
            )
        )
    rows: list[Unit] = [
        (
            u.unit_id,
            u.origin_module_id,
            KINDS.index(u.kind),
            _position(u.origin_ref),
            u.exports,
            [_instruction(s) for s in u.lir_stmts],
        )
        for u in units
    ]
    return defs, rows


def ordered(units: Sequence[ProofUnitIR], symbols: SymbolInterner) -> bytes:
    """Accept an already resolved order. Preserve the interner's original IDs."""
    return kernel().lir_units(*batch(units, symbols))
