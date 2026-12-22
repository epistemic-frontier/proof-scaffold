"""R24 regressions in the Python compatibility path. No extension required."""

from __future__ import annotations

from dataclasses import replace
from itertools import permutations
from pathlib import Path

import pytest

from skfd.core import lir
from skfd.core.diag import LinkerDiagError
from skfd.core.origin import OriginRecord, OriginTable
from skfd.core.symbols import SymbolInterner
from skfd.core.unit import ProofUnitIR
from skfd.interop.mm import read_unit
from skfd.linker.api import LinkerV1
from skfd.web.theorem_browser import build_mm_context_bundle, build_theorem_graph


def test_visibility_precedes_decoding_in_linker_and_browser(tmp_path: Path) -> None:
    ot, symbols = OriginTable(), SymbolInterner()
    f = tmp_path / "F.mm"
    f.write_text("$c T $. $v x $. fx $f T x $. ax $a T x $.")
    base = read_unit(
        f, name="F", kind="foundation", interner=symbols, origins=ot, dependencies={}
    )
    exports = {symbols.symbol_table()[i].local_name: i for i in base.exports}
    for proof, edges in (
        ("( ax ) AB", [exports["ax"]]),
        ("( ) A", []),
        ("( ax ) A", []),
    ):
        p = tmp_path / "U.mm"
        p.write_text(f"goal $p T x $= {proof} $.")
        u = read_unit(
            p,
            name="U",
            kind="library",
            interner=symbols,
            origins=ot,
            dependencies={"F": exports},
        )
        for pair in permutations([base, u]):
            result = LinkerV1.link(
                units=list(pair), origin_table=ot, interner=symbols, conformance_level=1
            )
            assert result.mm_text.index("fx $f") < result.mm_text.index("goal $p")
            graph = build_theorem_graph(
                units=list(pair), origin_table=ot, interner=symbols, conformance_level=1
            )
            assert graph.edges[u.exports[0]] == edges
            assert graph.reverse_edges[exports["ax"]] == (
                [u.exports[0]] if edges else []
            )


def test_browser_cannot_read_a_spurious_edge(tmp_path: Path) -> None:
    ot, symbols = OriginTable(), SymbolInterner()
    p = tmp_path / "in.mm"
    p.write_text("$c T $. $v x $. fx $f T x $. ax $a T x $.")
    f = read_unit(
        p, name="F", kind="foundation", interner=symbols, origins=ot, dependencies={}
    )
    public = {symbols.symbol_table()[i].local_name: i for i in f.exports}
    p.write_text("q $p T x $= ( ax ) A $.")
    q = read_unit(
        p,
        name="Q",
        kind="library",
        interner=symbols,
        origins=ot,
        dependencies={"F": public},
    )
    assert (
        build_theorem_graph(units=[q, f], origin_table=ot, interner=symbols).edges[
            q.exports[0]
        ]
        == []
    )


def test_relocated_browser_context_and_physical_lines() -> None:
    ot, symbols = OriginTable(), SymbolInterner()
    units = []
    for name in ("L", "R"):
        ref = ot.intern(OriginRecord(name, name + ".py", 23))
        tc = symbols.intern(
            origin_module_id=name, local_name="T", kind="Const", origin_ref=ref
        )
        a = symbols.intern(
            origin_module_id=name, local_name="same", kind="Label", origin_ref=ref
        )
        units.append(
            ProofUnitIR(
                name,
                ref,
                name,
                [
                    lir.Comment(0, ref, "note\r\nsame $a fake $.\nsame0 $a fake $."),
                    lir.Axiom(1, ref, a, tc, []),
                ],
                [a],
            )
        )
    graph = build_theorem_graph(units=units, origin_table=ot, interner=symbols)
    bundle = build_mm_context_bundle(units=units, origin_table=ot, interner=symbols)
    assert [node.label for node in graph.nodes] == ["same", "same0"]
    for i, node in enumerate(graph.nodes):
        line = bundle.label_to_line[node.label]
        assert bundle.mm_lines[line - 1].startswith(node.label + " $a T")
        assert bundle.line_to_origin_ref[line] == i


def test_real_origin_zero_and_absent_origin_have_distinct_maps() -> None:
    ot, symbols = OriginTable(), SymbolInterner()
    z = ot.intern(OriginRecord("M", "file", 5))
    t = symbols.intern(origin_module_id="M", local_name="T", kind="Const", origin_ref=z)
    a = symbols.intern(origin_module_id="M", local_name="a", kind="Label", origin_ref=z)
    u = ProofUnitIR(
        "M", -1, "M", [lir.Comment(0, -1, "abc\ndef"), lir.Axiom(1, z, a, t, [])], [a]
    )
    result = LinkerV1.link(units=[u], origin_table=ot, interner=symbols)
    assert result.source_map.to_json() == [{"line": 5, "origin_ref": 0}]
    missing = symbols.intern(
        origin_module_id="M", local_name="b", kind="Label", origin_ref=-1
    )
    more = replace(u, lir_stmts=[*u.lir_stmts, lir.Axiom(2, -1, missing, t, [])])
    nodes = build_theorem_graph(units=[more], origin_table=ot, interner=symbols).nodes
    assert [node.origin for node in nodes] == [ot.get(z), None]


def test_cycle_in_unused_slots_precedes_bad_proof() -> None:
    ot, symbols = OriginTable(), SymbolInterner()
    t = symbols.intern(origin_module_id="F", local_name="T", kind="Const", origin_ref=0)
    a, b = [
        symbols.intern(origin_module_id=n, local_name=n, kind="Label", origin_ref=i)
        for i, n in enumerate(("a", "b"))
    ]
    units = [
        ProofUnitIR(
            name,
            i,
            name,
            [lir.Theorem(0, i, x, t, [], [], lir.CompressedProof([y], "B"))],
            [x],
        )
        for i, (name, x, y) in enumerate([("A", a, b), ("B", b, a)])
    ]
    for build in (LinkerV1.link, build_theorem_graph):
        with pytest.raises(LinkerDiagError) as caught:
            build(units=units, origin_table=ot, interner=symbols, conformance_level=1)
        assert caught.value.diag.error_code == "E_DEPENDENCY_CYCLE"
        assert caught.value.diag.details == {"cycle": ["A", "B", "A"]}
        assert caught.value.diag.primary_origin_ref == 0
    for bad, code in (
        ([replace(units[0], kind="foundation"), units[1]], "E_FOUNDATION_DEPENDENCY"),
        ([units[0], replace(units[1], unit_id="A")], "E_DUPLICATE_UNIT"),
    ):
        with pytest.raises(LinkerDiagError) as caught:
            LinkerV1.link(
                units=bad, origin_table=ot, interner=symbols, conformance_level=1
            )
        assert caught.value.diag.error_code == code


def test_foreign_export_cannot_redirect_a_written_dependency(tmp_path: Path) -> None:
    ot, symbols = OriginTable(), SymbolInterner()

    def read(name: str, text: str, deps: dict[str, dict[str, int]]) -> ProofUnitIR:
        path = tmp_path / f"{name}.mm"
        path.write_text(text)
        return read_unit(
            path,
            name=name,
            kind="library",
            interner=symbols,
            origins=ot,
            dependencies=deps,
        )

    a = read("A", "$c T $. ax $a T $.", {})
    imports = {"A": {symbols.symbol_table()[i].local_name: i for i in a.exports}}
    u = read("U", "q $p T $= ax $.", imports)
    ax = imports["A"]["ax"]
    # A second listing of ax in U must not turn the call into a self-edge.
    u = replace(u, exports=[*u.exports, ax])
    c = read("C", "c $p T $= ax $.", imports)
    # C is independent of U. At strict level the false ownership claim is an error.
    for pair in permutations([u, a, c]):
        with pytest.raises(LinkerDiagError) as caught:
            LinkerV1.link(
                units=list(pair), origin_table=ot, interner=symbols, conformance_level=1
            )
        assert caught.value.diag.error_code == "E_FOREIGN_LABEL_EXPORT"
    for pair in permutations([u, a, c]):
        text = LinkerV1.link(
            units=list(pair), origin_table=ot, interner=symbols
        ).mm_text
        assert text.index("ax $a") < min(text.index("c $p"), text.index("q $p"))
