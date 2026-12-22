"""R4 lifetime, cache and incremental equivalence controls for Project 033."""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Generator
from contextlib import closing
from itertools import product
from pathlib import Path

import pytest

from skfd.analysis import AnalysisCache, Fact, Unavailable, analyze, callers_for
from skfd.analysis.source import Source
from skfd.cli import main
from skfd.interop.mm import IncludeGraph
from skfd.interop.style import _valid_encoding
from skfd.lint import plan

_DB = "$c T $. a $a T $. b $a T $.\n"
_GOAL = "goal $p T $= ( a b ) AZCB $.\n"


def test_snapshot_lifetime_and_last_reader(tmp_path: Path) -> None:
    src = tmp_path / "source.mm"
    src.write_text(_DB + "$( Goal. $)\n" + _GOAL)
    selection = plan(targets=["goal"])
    source = Source(src, {}, selection.requires, retain=selection.reads)
    with pytest.raises(RuntimeError, match="Incomplete"):
        source.release({Fact.CALLS})
    list(source.statements(IncludeGraph(tmp_path)))
    prior = source.snapshot()
    assert not source.first and not source.frames.labels
    assert callers_for(prior, ["a"]) == {"a": {"goal": 1}}
    assert "_incoming" not in vars(prior)
    assert selection.consume(source) == selection.run(prior)
    assert not source.notes and not source.calls and not source.contracts
    assert prior.description("goal") == ((2, "Goal."),)
    assert prior.contract("goal").conclusion == ("T",)
    assert prior.direct_calls("goal") == {"a": 1, "b": 1}
    assert prior.closure("goal") == {"goal", "a", "b"}
    with pytest.raises(Unavailable, match="Released"):
        source.snapshot().direct_calls("goal")
    with pytest.raises(KeyError):
        callers_for(prior, ["unknown"])


def test_build_only_frames_and_sparse_callers(tmp_path: Path) -> None:
    src = tmp_path / "local.mm"
    src.write_text(_DB + _GOAL)
    selection = plan(select=["RV006"])
    assert selection.requires - selection.reads == {Fact.FRAMES, Fact.NAMES}
    source = Source(src, {}, selection.requires, retain=selection.reads)
    list(source.statements(IncludeGraph(tmp_path)))
    assert not source.contracts
    q = source.snapshot()
    with pytest.raises(Unavailable, match="Released"):
        q.contract("goal")
    assert q.direct_calls("goal") == {"a": 1, "b": 1}
    public = analyze(src)
    assert selection.consume(source) == selection.run(public)
    plan().run(public)
    assert "_incoming" not in vars(public)
    assert public.callers("a") == {"goal": 1}


def test_reuse_slot_order_rebind_and_change_one_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "entry.mm"
    cache = AnalysisCache(tmp_path / "private")
    src.write_text(_DB + _GOAL + "next $p T $= ( a a b ) CABCA $.")
    first = analyze(src, cache=cache)
    assert list(first.direct_calls("next").items()) == [("b", 2), ("a", 3)]
    assert (cache.stats.hits, cache.stats.misses) == (0, 2)
    # Same byte length and timestamp. Both the table and the proof change.
    before = src.stat()
    src.write_text(
        _DB + _GOAL.replace("a b", "b a") + "next $p T $= ( a a b ) CCBAA $."
    )
    os.utime(src, ns=(before.st_atime_ns, before.st_mtime_ns))
    fresh = AnalysisCache(cache.directory)
    second = analyze(src, cache=fresh)
    assert first.direct_calls("goal") != {} and tuple(first.direct_calls("goal")) == (
        "a",
        "b",
    )
    assert tuple(second.direct_calls("goal")) == ("b", "a")
    assert (fresh.stats.hits, fresh.stats.misses) == (1, 1)
    assert second == analyze(src)

    def fail(*args: object) -> None:
        raise AssertionError("decoded a cache hit")

    monkeypatch.setattr("skfd.analysis.cache.named_steps", fail)
    src.write_text("\n" + src.read_text().replace("AZCB", "A $( inert $. $) Z CB"))
    third = analyze(src, cache=cache)
    assert cache.stats.hits == 2
    assert third.declarations["goal"].site.line == 3
    assert third.direct_calls("goal") == second.direct_calls("goal")


def test_change_mandatory_count_and_unknown_reference(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    cache = AnalysisCache(tmp_path / "private")
    proof = "goal $p T $= ( a ) B $."
    src.write_text(_DB + "${ h $e T $. " + proof + " $}")
    assert analyze(src, cache=cache).direct_calls("goal") == {"a": 1}
    src.write_text(_DB + proof)
    for _ in range(2):
        bad = analyze(src, cache=cache)
        assert "unknown compressed" in bad.unavailable[Fact.CALLS]
        with pytest.raises(Unavailable):
            bad.direct_calls("goal")
    assert cache.stats.misses == 3 and cache.stats.writes == 1
    src.write_text(_DB + "${ h $e T $. " + proof.replace("( a )", "( ghost )") + " $}")
    assert "unknown or inactive" in analyze(src, cache=cache).unavailable[Fact.CALLS]
    assert cache.stats.hits == 0


def test_include_edit_shadow_and_target_order(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "main.mm"
    sub = tmp_path / "sub"
    sub.mkdir()
    src.write_text(
        "$[ sub/chapter.mm $]\n$[ sub/chapter.mm $]\n" + _GOAL + "other $p T $= a $."
    )
    (sub / "chapter.mm").write_text("$[ base.mm $]")
    (tmp_path / "base.mm").write_text(_DB)
    cache = ["--review-cache", str(tmp_path / "cache")]

    def check(a: str, b: str, rc: int = 0) -> str:
        args = ["lint", "--json", "--review-target", a, "--review-target", b, str(src)]
        assert main(args) == rc
        expected = capsys.readouterr().out
        assert main([*args, *cache]) == rc
        assert capsys.readouterr().out == expected
        return expected

    old = check("goal", "other")
    assert old != check("other", "goal")
    shadow = sub / "base.mm"
    shadow.write_text("\n" + _DB + "$( Forward ~ goal . $) local $p T $= b $.")
    assert check("goal", "other") != old
    shadow.write_text(_DB.replace("b $a", "c $a"))
    assert "MM005" in check("goal", "other", 1)
    shadow.write_text("$[ chapter.mm $]")
    assert "Cyclic include" in check("goal", "other", 1)
    shadow.unlink()
    assert check("goal", "other") == old


def test_corruption_no_cache_and_bounded_retention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "entry.mm"
    src.write_text(_DB + _GOAL)
    cache = AnalysisCache(tmp_path / "private")
    expected = analyze(src)
    analyze(src, requested={Fact.DESCRIPTIONS}, cache=cache)
    assert not cache.directory.exists()
    assert analyze(src, cache=cache) == expected
    db = next(cache.directory.glob("*.sqlite3"))
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("UPDATE slots SET value=x'FF'")
        conn.commit()
    assert analyze(src, cache=cache) == expected
    assert cache.stats.errors == 1 and cache.stats.writes == 2
    monkeypatch.setattr("skfd.analysis.cache._LIMIT", 1)
    src.write_text(_DB + _GOAL + "next $p T $= ( a ) A $.")
    assert analyze(src, cache=cache) == analyze(src)
    assert cache.stats.evictions == 1
    db.write_bytes(b"damaged sqlite file" * 10)
    assert analyze(src, cache=cache) == analyze(src)
    blocked = AnalysisCache(db)
    assert analyze(src, cache=blocked) == analyze(src)
    assert blocked.stats.errors and not blocked.stats.hits


def test_batched_lexer_and_static_alphabet(tmp_path: Path) -> None:
    # Each token class and all adjacent class combinations, including bad Z.
    for length in range(6):
        for parts in product(("A", "T", "U", "Y", "Z", "?", "α"), repeat=length):
            code = "".join(parts)
            assert _valid_encoding(code) == bool(
                re.fullmatch(r"(?:[U-Y]*[A-T]Z?)+", code)
            )
    src = tmp_path / "entry.mm"
    src.write_text(
        "$c T $( $. $) K $. a $a T $. $( Hello $)\n"
        "g $p T $( ignored $) $= ( a ) A $. h $p T $= a $."
    )
    facts = analyze(src)
    assert facts.description("g") == ((1, "Hello"),)
    assert facts.description("h") == ()
    assert facts.direct_calls("h") == facts.direct_calls("g") == {"a": 1}


def test_frame_index_matches_full_active_projection(tmp_path: Path) -> None:
    from skfd.proof.slice import Contract, Hypothesis

    # Floating hypotheses can occur after essential hypotheses. Inactive
    # locals must disappear on pop, including an inner duplicate variable.
    src = tmp_path / "entry.mm"
    outer = tuple(Hypothesis("$f", f"f{i}", ("T", f"x{i}")) for i in range(150))
    lines = [f"{h.label} $f T {h.formula[1]} $." for h in outer]
    lines += [
        "$d x1 x8 y x112 $.",
        "${ base $e T x1 $. fy $f T y $.",
        "${ shadow $f T x1 $. extra $e T x112 y $. in $a T x8 $. $}",
        "out $a T x8 $. $}",
        "last $a T x8 $.",
    ]
    src.write_text("\n".join(lines))
    q = analyze(src)
    mid = (Hypothesis("$e", "base", ("T", "x1")), Hypothesis("$f", "fy", ("T", "y")))
    nested = (
        Hypothesis("$f", "shadow", ("T", "x1")),
        Hypothesis("$e", "extra", ("T", "x112", "y")),
    )
    for label, active in [
        ("in", outer + mid + nested),
        ("out", outer + mid),
        ("last", outer),
    ]:
        expected = Contract.from_active(
            active,
            ("T", "x8"),
            frozenset(h.formula[1] for h in active if h.kind == "$f"),
            frozenset(),
            groups=[frozenset(("x1", "x8", "y", "x112"))],
        )
        assert q.contract(label) == expected


def test_local_frame_edit_refreshes_matches_but_reuses_calls(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    cache = AnalysisCache(tmp_path / "private")
    src.write_text(
        "$c T $. $v x y $. fx $f T x $. fy $f T y $. a $a T x y $.\n"
        "one $p T x y $= ( a ) ABC $.\n"
        "${ $d x y $. two $p T x y $= ( a ) ABC $. $}"
    )
    original = analyze(src, cache=cache)
    assert original.earlier("two") is None
    src.write_text(src.read_text().replace("$d x y $.", ""))
    changed = analyze(src, cache=cache)
    assert changed.earlier("two") == changed.declarations["one"].site
    assert changed.direct_calls("two") == original.direct_calls("two")
    assert cache.stats.hits == 3 and cache.stats.misses == 1


def test_transaction_aborted_or_locked(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    src.write_text(_DB + _GOAL)
    cache = AnalysisCache(tmp_path / "private")
    collector = Source(src, {}, cache=cache)
    it = collector.statements(IncludeGraph(tmp_path))
    for _, _, label, _, _ in it:
        if label == "goal":
            break
    assert isinstance(it, Generator)
    it.close()
    with pytest.raises(RuntimeError, match="Incomplete"):
        collector.snapshot()
    fresh = AnalysisCache(cache.directory)
    assert analyze(src, cache=fresh) == analyze(src)
    assert fresh.stats.hits == 0
    with closing(sqlite3.connect(next(cache.directory.glob("*.sqlite3")))) as conn:
        conn.execute("BEGIN EXCLUSIVE")
        assert analyze(src, cache=fresh) == analyze(src)
        assert fresh.stats.errors > 0
