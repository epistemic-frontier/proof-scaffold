from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from skfd.analysis import Fact, Queries, Unavailable, analyze
from skfd.analysis.source import Source
from skfd.core.lir import Theorem
from skfd.core.origin import OriginTable
from skfd.core.symbols import SymbolInterner
from skfd.interop.mm import IncludeGraph, read_unit
from skfd.knowledge.build import build
from skfd.linker.passes import stage2_contracts, stage3_disjoint


@pytest.mark.parametrize("step,chosen", [("A", "a"), ("B", "b")])
def test_observations_agree_with_linker_and_verified_index(
    tmp_path: Path,
    step: str,
    chosen: str,
) -> None:
    src = tmp_path / "mini.mm"
    src.write_text(
        "$c T $. b $a T $. a $a T $.\n"
        "$( Goal. $) goal $p T $= ( a b ) " + step + " $.\n"
    )
    q: Queries = analyze(src)
    assert not q.unavailable
    assert q.references("goal").labels == ("a", "b")
    assert q.direct_calls("goal") == {chosen: 1}
    assert q.closure("goal") == {"goal", chosen}
    assert q.callers(chosen) == {"goal": 1}
    assert q.description("goal") == ((2, "Goal."),)
    assert not hasattr(q.direct_calls("goal"), "clear")
    interner = SymbolInterner()
    unit = read_unit(
        src,
        name="mini",
        kind="library",
        interner=interner,
        origins=OriginTable(),
        dependencies={},
    )
    tab = interner.symbol_table()
    info = stage2_contracts.run([unit], tab)
    (theorem,) = (s for s in unit.lir_stmts if isinstance(s, Theorem))
    assert [tab[t].local_name for t in theorem.references] == ["a", "b"]
    assert {
        tab[t].local_name for t in info.details[theorem.label].direct_dependencies
    } == {chosen}
    db = tmp_path / "index.sqlite"
    build(src.read_bytes(), db, source=src.name)
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute(
            "SELECT n.label FROM dependency d JOIN node n ON n.sid=d.dst"
        ).fetchall() == [(chosen,)]


def test_interleaved_frame_dv_and_literal_comparison(tmp_path: Path) -> None:
    src = tmp_path / "frame.mm"
    src.write_text("""$c T $. $v x y z $. fx $f T x $.
${ e $e T x $. fy $f T y $. fz $f T z $. $d x y z $.
   ax $a T y $. result $p T y $= ( ax ) ABCD $.
$}
${ e2 $e T x $. gy $f T y $. $d x y $.
   second $p T y $= fx e2 gy ax $.
$}
""")
    q = analyze(src)
    f = q.contract("result")
    assert [h.label for h in f.hypotheses] == ["fx", "e", "fy"]
    assert f.disjoint == {("x", "y")}
    assert q.contract("ax") == f
    assert q.contract("second") != f
    assert q.earlier("second") == q.declarations["result"].site
    assert q.direct_calls("result") == q.direct_calls("second") == {"ax": 1}
    assert not q.has_assertion("e")
    interner = SymbolInterner()
    unit = read_unit(
        src,
        name="frame",
        kind="library",
        interner=interner,
        origins=OriginTable(),
        dependencies={},
    )
    tab = interner.symbol_table()
    ix = stage3_disjoint.run([unit], tab, stage2_contracts.run([unit], tab))
    for c in ix.contracts.values():
        assert {
            (tab[x].local_name, tab[y].local_name) for x, y in c.distinct_vars
        } == f.disjoint
    build(src.read_bytes(), tmp_path / "checked.sqlite", source=src.name)


@pytest.mark.parametrize("proof", ["( ax ) B", "?", "unknown"])
def test_incomplete_calls_never_look_like_an_empty_graph(
    tmp_path: Path, proof: str
) -> None:
    src = tmp_path / "bad.mm"
    src.write_text("$c T $. ax $a T $. $( Draft. $) g $p T $= " + proof + " $.")
    q = analyze(src)
    assert q.description("g")
    assert Fact.CALLS in q.unavailable
    with pytest.raises(Unavailable):
        q.callers("ax")
    with pytest.raises(Unavailable):
        q.closure("g")


def test_explicit_query_capabilities_and_no_partial_snapshot(tmp_path: Path) -> None:
    src = tmp_path / "src.mm"
    src.write_text("$c T $. ax $a T $. g $p T $= ( ax ) B $.")
    q = analyze(src, requested={Fact.DESCRIPTIONS})
    assert q.unavailable[Fact.CALLS] == "Not requested"
    with pytest.raises(Unavailable):
        q.contract("g")
    with pytest.raises(Unavailable):
        q.owner("ax")
    source = Source(src, {})
    stream = source.statements(IncludeGraph(tmp_path))
    next(stream)
    with pytest.raises(RuntimeError, match="Incomplete"):
        source.snapshot()
    list(stream)
    with pytest.raises(RuntimeError, match="only once"):
        list(source.statements(IncludeGraph(tmp_path)))


def test_rules_plan_only_requested_relations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    from skfd.cli import main
    from skfd.lint import RULES, plan

    src = tmp_path / "local.mm"
    src.write_text("$c T $. ax $a T $. $( Unclosed ` $) g $p T $= ( ax ) B $.")
    assert [r.code for r in RULES] == [f"RV{i:03d}" for i in range(1, 9)]
    docs = plan(select=["RV001", "RV002"])
    assert docs.requires == {Fact.DESCRIPTIONS}
    assert Fact.MATCHES not in plan(select=["RV006"]).requires
    assert Fact.REFERENCES not in plan().requires
    with pytest.raises(ValueError, match="Unknown review rule"):
        plan(select=["UNKNOWN"])
    with pytest.raises(ValueError, match="review-target"):
        plan(select=["RV008"])

    def unexpected(*args: object) -> None:
        raise AssertionError("A comment-only rule decoded a proof")

    monkeypatch.setattr("skfd.analysis.source.named_steps", unexpected)
    snapshot = analyze(src, requested=docs.requires)
    findings = docs.run(snapshot).findings
    assert [f.code for f in findings] == ["RV001", "RV002"]
    unavailable = plan(select=["RV004", "RV006"]).run(snapshot)
    assert not unavailable.findings and set(unavailable.skipped) == {"RV004", "RV006"}
    assert main(["lint", "--review-rule", "RV002", "--json", str(src)]) == 0
    review = json.loads(capsys.readouterr().out)["review"][0]
    assert [f["code"] for f in review["findings"]] == ["RV002"]
    assert not review["skipped"]


def test_regular_caller_can_supply_a_trusted_check(tmp_path: Path) -> None:
    from skfd.lint import Context, Plan, Rule

    src = tmp_path / "test.mm"
    src.write_text("$c T $. ax $a T $. a $p T $= ax $.")

    def custom(ctx: Context) -> None:
        for site in ctx.theorems():
            if ctx.facts.direct_calls(site.site.label).get("ax"):
                ctx.emit(site.site, "Uses ax")

    selection = Plan((Rule("example", "example", (Fact.CALLS,), custom),))
    report = selection.run(analyze(src, requested=selection.requires))
    assert [(f.code, f.label) for f in report.findings] == [("example", "a")]


def test_description_lines_and_scope_caches(tmp_path: Path) -> None:
    src = tmp_path / "scope.mm"
    src.write_text(
        "$c T $. $v x y $. fx $f T x $.\n"
        "${ fy $f T y $. hyp $e T x $. ax $a T y $. $}\n"
        "$( α   beta\n\n  delta. $) res $p T x $= fx $.\n"
        "after $p T x $= ( fy ) B $.\n"
    )
    q = analyze(src)
    assert q.description("res") == ((3, "α"), (3, "beta"), (5, "delta."))
    assert [h.label for h in q.contract("ax").hypotheses] == ["fx", "fy", "hyp"]
    assert [h.label for h in q.contract("res").hypotheses] == ["fx"]
    assert "inactive" in q.unavailable[Fact.CALLS]
    assert q.references("after").labels == ("fy",)
