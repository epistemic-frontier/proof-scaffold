"""Global relation controls on small inputs with actual SQLite reuse."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from skfd.analysis import AnalysisCache, Fact, Unavailable, analyze
from skfd.analysis import usage
from skfd.analysis.snapshot import Snapshot
from skfd.cli import main
from skfd.lint import plan


@pytest.fixture(autouse=True)
def graph(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(usage, "_MIN_BYTES", 1)
    monkeypatch.delenv("SKFD_PATH", raising=False)


def compare(path: Path, text: str) -> tuple[Snapshot, AnalysisCache]:
    path.write_text(text)
    cache = AnalysisCache(path.parent / "cache")
    actual = analyze(path, cache=cache)
    q = analyze(path)
    assert actual == q
    names = [k for k, d in q.declarations.items() if d.kind != "$e"]
    if Fact.CALLS in q.unavailable:
        with pytest.raises(Unavailable):
            actual.callers_for(names)
        assert not actual._postings
    else:
        for key in names:
            assert list(actual.callers_for([key])[key].items()) == list(
                q.callers(key).items()
            )
            if q.declarations[key].kind == "$p":
                assert tuple(actual.direct_calls(key).items()) == tuple(
                    q.direct_calls(key).items()
                )
                assert actual.closure(key) == q.closure(key)
        assert plan(targets=["end"]).run(actual) == plan(targets=["end"]).run(q)
    return actual, cache


_BASE = "a $a T $. b $a T $. "
_ONE = "one $p T $= ( a a b ) CABCA $. "
_TWO = "two $p T $= a $. "
_END = "end $p T $= ( b one ) B $. "


def test_no_rebinding_or_transpose_on_hits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = _BASE + _ONE + _TWO + _END
    path = tmp_path / "main.mm"
    first, cold = compare(path, text)
    assert cold.stats.calls_built == 3 and cold.stats.graph_writes > 0

    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("performed fresh work")

    monkeypatch.setattr("skfd.analysis.cache._Session.counts", fail)
    monkeypatch.setattr(usage, "transpose", fail)
    actual, warm = compare(
        path, "\n" + text.replace(_BASE, _BASE + "ghost $f T unused $. ")
    )
    assert warm.stats.calls_reused == 3 and warm.stats.calls_built == 0
    assert warm.stats.hits == warm.stats.misses == 0
    assert warm.stats.graph_reused == cold.stats.graph_built > 0
    assert warm.stats.graph_writes == 0
    assert actual._postings
    assert first.references("end") == actual.references("end")
    assert list(actual.direct_calls("one").items()) == [("b", 2), ("a", 3)]


def test_change_delete_insert_and_reorder_callers(tmp_path: Path) -> None:
    path = tmp_path / "db.mm"
    prior, _ = compare(path, _BASE + _ONE + _TWO + _END)
    replace = _TWO.replace("a $.", "b b $.")
    q, change = compare(path, _BASE + _ONE + replace + _END)
    assert change.stats.calls_built == 1 and change.stats.calls_reused == 2
    assert list(q.callers_for(["b"])["b"].items()) == [("one", 2), ("two", 2)]
    assert prior.callers_for(["a"])["a"] == {"one": 3, "two": 1}
    q, _ = compare(path, _BASE + _ONE + _END)
    assert q.callers_for(["b"])["b"] == {"one": 2}
    more = "more $p T $= a a $. "
    q, _ = compare(path, _BASE + more + _ONE + _END)
    assert tuple(q.callers_for(["a"])["a"]) == ("more", "one")
    q, _ = compare(path, _BASE + _ONE + more + _END)
    assert tuple(q.callers_for(["a"])["a"]) == ("one", "more")


def test_proof_only_float_and_unused_header_are_dependencies(tmp_path: Path) -> None:
    path = tmp_path / "entry.mm"
    body = "end $p T $= ( ghost a b ) AB $."
    q, _ = compare(path, _BASE + "ghost $f T z $. " + body)
    assert q.direct_calls("end") == {"a": 1}
    q, edit = compare(path, _BASE + "ghost $a T $. " + body)
    assert edit.stats.binding_misses == 1
    assert q.direct_calls("end") == {"ghost": 1, "a": 1}
    q, _ = compare(path, _BASE + "ghost $f T z $. " + body)
    assert q.direct_calls("end") == {"a": 1}
    for text, missing in [
        (_BASE + "${ ghost $f T z $. $} " + body, "ghost"),
        ("a $a T $. ghost $f T z $. " + body + " b $a T $.", "b"),
        (_BASE + "${ h $e T $. ghost $f T z $. " + body + " $}", ""),
    ]:
        q, _ = compare(path, text)
        if missing:
            assert missing in q.unavailable[Fact.CALLS]
        else:
            assert not q.direct_calls("end")


def test_live_include_and_incomplete_relation(tmp_path: Path) -> None:
    src = tmp_path / "db.mm"
    child = tmp_path / "part.mm"
    text = _BASE + _ONE + "$[ part.mm $] " + _END
    child.write_text(_TWO)
    compare(src, text)
    child.write_text("two $p T $= b $.")
    q, edit = compare(src, text)
    assert edit.stats.calls_built == 1
    assert q.callers_for(["a"])["a"] == {"one": 3}
    child.write_text("two $p T $= ? $.")
    q, _ = compare(src, text)
    assert "unfinished" in q.unavailable[Fact.CALLS]
    child.write_text(_TWO)
    compare(src, text)
    child.write_text(_TWO + "two $p T $= b $.")
    q, _ = compare(src, text)
    assert not q._postings  # raw analysis permits duplicates, lint rejects them


def test_named_provider_and_ambient_float(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "local.mm"
    for name, declaration in [("p", "f $f T x $."), ("q", "f $a T $.")]:
        Path(f"{name}.mm").write_text("$c T $. $v x $. a $a T $. " + declaration)
        assert main(["install", name + ".mm", "--foundation"]) == 0
    src.write_text("end $p T $= ( a f ) ABA $.")
    for name in ("p", "p", "q", "q", "p"):
        q = analyze(src, cache=AnalysisCache(tmp_path / "data"), imports=[name])
        assert q == analyze(src, imports=[name])
        assert q.provider("a") == name
        assert ("f" in q.direct_calls("end")) == (name == "q")
    src.write_text("end $p T $= p::a p::f $.")
    analyze(src, cache=AnalysisCache(tmp_path / "data"), imports=["p"])
    q = analyze(src, cache=AnalysisCache(tmp_path / "data"), imports=["q"])
    assert Fact.CALLS in q.unavailable


def test_many_pages_and_damaged_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "large.mm"
    text = (
        _BASE
        + "".join(f"p{i} $p T $= a b a $. " for i in range(531))
        + "end $p T $= b $."
    )
    q, cache = compare(src, text)
    assert len(q._postings) >= 3
    with closing(sqlite3.connect(next(cache.directory.glob("*.sqlite3")))) as db:
        db.execute("UPDATE graph_v1 SET value=x'bad0' WHERE length(key)=32")
        db.commit()
    _, repaired = compare(src, text)
    assert repaired.stats.errors == repaired.stats.graph_writes == len(q._postings)
    monkeypatch.setattr("skfd.analysis.cache._GRAPH_BUDGET", 1)
    _, small = compare(src, text.replace("p0 $p T $= a", "p0 $p T $= b"))
    assert small.stats.graph_evictions == len(q._postings) + 1
    _, again = compare(src, text)
    assert again.stats.calls_built == 532


def test_caller_change_updates_unmodified_advice_and_owner(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    text = r"""$( #*#* Mathbox for Ada #*#* $)
a $a T $.
${ h $e |- ( P -> A ) $.
   step $p |- ( P -> ( ( A /\ B ) -> D ) ) $= h a $.
$}
$( #*#* Mathbox for Bob #*#* $)
b $a T $.
use $p T $= step step $.
end $p T $= ( step b ) B $.
"""
    for content, grouped, crossings, rebuilt in [
        (text, 1, 1, 3),
        (text.replace(") B", ") A"), 0, 2, 1),
        (text, 1, 1, 1),
        (text.replace("Bob", "Ada"), 1, 0, 0),
    ]:
        q, session = compare(src, content)
        report = plan(select=["RV005", "RV006"]).run(q)
        codes = [f.code for f in report.findings]
        assert codes.count("RV005") == grouped and codes.count("RV006") == crossings
        assert session.stats.calls_built == rebuilt


def test_graph_rollback_retirement_and_selective_plans(tmp_path: Path) -> None:
    from collections.abc import Generator

    from skfd.analysis.source import Source
    from skfd.interop.mm import IncludeGraph

    src = tmp_path / "entry.mm"
    src.write_text(
        _BASE
        + "".join(f"x{i} $p T $= a $. " for i in range(270))
        + _END.replace("one", "a")
    )
    cache = AnalysisCache(tmp_path / "data")
    frames = analyze(src, cache=cache, requested={Fact.FRAMES})
    assert not frames._postings and cache.stats.graph_writes == 0
    collector = Source(src, {}, cache=cache)
    events = collector.statements(IncludeGraph(tmp_path))
    assert isinstance(events, Generator)
    for _, _, label, _, _ in events:
        if label == "end":
            break
    assert cache.stats.graph_writes > 0
    events.close()
    assert collector._graph is None
    fresh = AnalysisCache(cache.directory)
    collector = Source(src, {}, cache=fresh)
    list(collector.statements(IncludeGraph(tmp_path)))
    assert fresh.stats.calls_built == 271 and not fresh.stats.calls_reused
    first = collector.snapshot()
    assert len(first._postings) >= 2
    collector.release({Fact.CALLS})
    assert not collector.snapshot()._postings
    assert len(first.callers_for(["a"])["a"]) == 271
    with pytest.raises(Unavailable):
        collector.snapshot().callers_for(["a"])


def test_evolving_graph_rebinds_only_current_names(tmp_path: Path) -> None:
    from random import Random

    rng = Random(3307)
    path = tmp_path / "main.mm"
    proofs = ["p0", "p1", "p2", "p3", "p4"]
    for _ in range(100):
        rng.shuffle(proofs)
        graph = [
            _BASE,
            rng.choice(["f $f T z $.", "f $a T $.", "${ f $f T z $. $}", ""]),
        ]
        seen = ["a", "b", "f"]
        for name in [*proofs, "end"]:
            if name != "end" and rng.randrange(8) == 0:
                continue
            refs = " ".join(rng.choices(seen, k=3))
            code = rng.choice([refs, f"( {refs} ) CABAC", f"( {refs} ) A"])
            graph.append(f"{name} $p T $= {code} $.")
            seen.append(name)
        compare(path, " ".join(graph))


def test_relocated_callers_keep_rows_across_page_boundaries(tmp_path: Path) -> None:
    path = tmp_path / "large.mm"
    proofs = [f"item{i} $p T $= a b a $. " for i in range(615)]
    text = _BASE + "".join(proofs) + "end $p T $= b $."
    original, _ = compare(path, text)
    assert len(original._postings) >= 3
    # Move the first and last items in opposite directions. Distinct pages
    # change membership, but the names and all proof inputs are unchanged.
    proofs[0], proofs[-1] = proofs[-1], proofs[0]
    moved, cache = compare(path, _BASE + "".join(proofs) + "end $p T $= b $.")
    assert list(moved.callers_for(["a"])["a"])[0] == "item614"
    assert cache.stats.calls_reused == 616 and cache.stats.calls_built == 0
    assert cache.stats.graph_built > 0
    _, undo = compare(path, text)
    assert undo.stats.calls_reused == 616 and undo.stats.calls_built == 0
