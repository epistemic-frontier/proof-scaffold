"""R5 differentials. Force small reproducible boundaries with the real reader."""

from __future__ import annotations

from pathlib import Path

import pytest

from skfd.analysis import AnalysisCache, Fact, analyze, blocks
from skfd.cli import main
from skfd.lint import plan


@pytest.fixture(autouse=True)
def small_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    # An ending after 128 bytes forces the same decision as the large-file cap.
    monkeypatch.setattr(blocks, "_MIN", 1)
    monkeypatch.setattr(blocks, "_WINDOW", 256)
    monkeypatch.delenv("SKFD_PATH", raising=False)


def row(text: str) -> str:
    assert len(text.encode()) < 120
    return text.rjust(142) + "\n"


def test_apparent_cut_inside_comment(tmp_path: Path) -> None:
    path = tmp_path / "main.mm"
    path.write_text(
        " " * 130
        + "$( WIP\nfake $a T $.\n$)\na $a T $.\n"
        + row("g $p T $= ( a ) A $.")
    )
    cache = AnalysisCache(tmp_path / "data")
    expected = analyze(path)
    assert analyze(path, cache=cache) == expected
    assert analyze(path, cache=cache) == expected
    assert cache.stats.block_fallbacks == 0
    assert cache.stats.frames_reused == 2


def compare(path: Path, root: Path | None = None) -> AnalysisCache:
    cache = AnalysisCache((root or path.parent) / "cache")
    actual = analyze(path, root=root, cache=cache)
    expected = analyze(path, root=root)
    assert actual == expected
    assert plan().run(actual) == plan().run(expected)
    return cache


def check_cli(path: Path, capsys: pytest.CaptureFixture[str], code: int = 0) -> str:
    args = ["lint", "--review", "--json", "--review-target", "g", str(path)]
    assert main(args) == code
    uncached = capsys.readouterr()
    assert main([*args, "--review-cache", str(path.parent / "cache")]) == code
    assert capsys.readouterr() == uncached
    return uncached.out


@pytest.mark.parametrize(
    ("original", "change"),
    [
        ("$d x y $.", "$d x z $."),
        ("e $e T x $.", "e $e T z $."),
        ("h $f T z $.", "h $f U z $."),
        ("h $f T z $. e $e T x $.", "e $e T x $. h $f T z $."),
    ],
)
def test_scope_propagates_until_pop(tmp_path: Path, original: str, change: str) -> None:
    path = tmp_path / "main.mm"
    path.write_text(
        row("$c T U $. $v x y z $. fx $f T x $. fy $f T y $. a $a T $.")
        + row("${ " + original)
        + row("p $a T x y z $.")
        + row("${ inner $a T x y z $. $}")
        + row("$}")
        + row("g $p T $= ( a ) A $.")
    )
    first = compare(path)
    assert first.stats.block_misses == 6 and first.stats.frames_built == 4
    warm = compare(path)
    assert warm.stats.frames_reused == 4
    before = analyze(path)
    path.write_text(path.read_text().replace(original, change))
    edit = compare(path)
    assert edit.stats.block_hits == 5 and edit.stats.block_misses == 1
    # The closing block contains no assertions. Only p and inner read the change.
    assert edit.stats.scope_misses == edit.stats.frame_checks == 2
    assert edit.stats.frames_built == 2 and edit.stats.frames_reused == 2
    after = analyze(path)
    assert before.contract("p") != after.contract("p")
    assert before.contract("g") == after.contract("g")
    assert compare(path).stats.scope_misses == 0


def test_unclosed_change_propagates_to_eof_and_slot_count(tmp_path: Path) -> None:
    path = tmp_path / "entry.mm"
    path.write_text(
        row("$c T $. a $a T $.")
        + row("$v x $. fx $f T x $.")
        + row("b $a T $.")
        + row("g $p T x $= ( a ) B $.")
    )
    compare(path)
    path.write_text(path.read_text().replace("fx $f T x", "fx $f T y"))
    changed = compare(path)
    # Only g reads x, and the loss of its mandatory slot breaks its proof.
    assert changed.stats.scope_misses == changed.stats.frames_built == 1
    assert changed.stats.frames_reused == 2
    assert changed.stats.misses == 1
    assert Fact.CALLS in analyze(path, cache=changed).unavailable


def test_global_bindings_are_live_on_local_hits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "main.mm"
    src.write_text(
        row("$c T $. $( #*#* Mathbox for Ada #*#* $) a $a T $.")
        + row("$( #*#* Mathbox for Bob #*#* $) p $p T $= a $.")
        + row("$( See ~ next. ~ next $) g $p T $= ( a ) A $.")
        + row("next $a T $.")
    )
    compare(src)
    original = check_cli(src, capsys)
    assert "RV006" in original and "RV004" in original
    src.write_text(
        src.read_text()
        .replace("Ada", "Bob")
        .replace("p $p T", "p $p K")
        .replace("next $a", "other $a")
    )
    cache = compare(src)
    # a keeps its frame across an owner change. g retains its frame directly.
    assert cache.stats.frames_reused == 2 and cache.stats.frames_rebound == 1
    report = check_cli(src, capsys)
    assert "RV003" in report and "RV006" not in report and "RV004" not in report
    src.write_text(src.read_text().replace("a $a", "b $a"))
    assert "MM005" in check_cli(src, capsys, 1)
    assert Fact.CALLS in analyze(src, cache=cache).unavailable


def test_line_rebasing_and_cache_independent_paths(tmp_path: Path) -> None:
    source = row("a $a T $.") + row("$( See\n\n ` math $) g $p T $= ( a ) A $.")
    p = tmp_path / "x.mm"
    p.write_bytes(source.encode())
    first = compare(p)
    assert first.stats.frames_built == 2
    q = tmp_path / "other.mm"
    q.write_bytes(("\r\n\r\n" + source).encode())
    cache = compare(q)
    assert cache.stats.block_hits == cache.stats.frames_rebound == 1
    assert cache.stats.frames_reused == 2
    facts = analyze(q, cache=cache)
    assert facts.description("g") == ((4, "See"), (6, "`"), (6, "math"))
    assert facts.declarations["g"].site.path == str(q)
    assert facts.declarations["g"].site.line == 6


def test_include_may_export_scope_and_shadow_an_earlier_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "root.mm"
    sub = tmp_path / "sub"
    sub.mkdir()
    root.write_text(
        row("$c T $. a $a T $.")
        + row("$[ sub/ch.mm $] in $a T x $.")
        + row("out $a T x $.")
        + row("$}")
        + row("g $p T $= ( a ) A $.")
    )
    (sub / "ch.mm").write_text("$[ vars.mm $] $[ vars.mm $]")
    (tmp_path / "vars.mm").write_text("${ $v x $. f $f T x $.")
    compare(root)
    check_cli(root, capsys)
    shadow = sub / "vars.mm"
    shadow.write_text("${ $v x $. h $f T x $.")
    cache = compare(root)
    assert cache.stats.scope_misses == 1
    assert cache.stats.frames_built == 2  # in and out see the new float
    assert cache.stats.frames_reused == 2
    assert analyze(root, cache=cache).contract("in").hypotheses[0].label == "h"
    shadow.write_text("$[ ch.mm $]")
    assert "Cyclic include" in check_cli(root, capsys, 1)
    shadow.unlink()
    check_cli(root, capsys)
    (tmp_path / "vars.mm").unlink()
    assert "missing inclusion" in check_cli(root, capsys, 1)


def test_warm_reuse_skips_native_reader_and_projection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "main.mm"
    path.write_text(row("a $a T $.") + row("g $p T $= ( a ) A $."))
    q = analyze(path, cache=AnalysisCache(tmp_path / "data"))

    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("reused work was executed")

    monkeypatch.setattr(blocks, "stream_statements", fail)
    monkeypatch.setattr("skfd.proof.slice.Contract.from_active", fail)
    cache = AnalysisCache(tmp_path / "data")
    assert analyze(path, cache=cache) == q
    assert cache.stats.frames_reused == 2 and cache.stats.block_writes == 0


@pytest.mark.parametrize(
    "tail",
    [
        "$( unfinished comment $.\n",
        "bad $p T $= a",
        "not!valid $a T $.",
        "${ a $a T $.",
        "$[ ./unfinished",
        "g $p T $= ( a ) Z $.",
        "$}",
    ],
)
def test_errors_after_reused_prefix_match_static_diagnostics(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], tail: str
) -> None:
    src = tmp_path / "bad.mm"
    src.write_text(row("a $a T $.") + row("g $p T $= ( a ) A $."))
    check_cli(src, capsys)
    src.write_text(row("a $a T $.") + "\n\n" + tail)
    assert '"review": []' in check_cli(src, capsys, 1)


def test_fallback_at_incomplete_cut_and_large_statement(tmp_path: Path) -> None:
    # The scanner cannot choose a boundary before the lookahead limit.
    path = tmp_path / "broken.mm"
    path.write_text(row("a $a T $.") + "$( " + "w " * 160 + "$)\ng $p T $= a $.")
    cache = compare(path)
    assert cache.stats.block_fallbacks == 1
    assert compare(path).stats.block_hits == 1


def test_corrupt_block_and_eviction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3
    from contextlib import closing

    src = tmp_path / "local.mm"
    src.write_text(row("a $a T $.") + row("g $p T $= ( a ) A $."))
    cache = compare(src)
    db = next(cache.directory.glob("*.sqlite3"))
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("UPDATE blocks_v1 SET value=x'00'")
        conn.commit()
    repaired = compare(src)
    assert repaired.stats.errors == repaired.stats.block_writes == 2
    assert compare(src).stats.block_hits == 2
    monkeypatch.setattr("skfd.analysis.cache._BLOCK_BUDGET", 1)
    src.write_text(src.read_text().replace("g $p", "last $p"))
    evicted = compare(src)
    assert evicted.stats.block_evictions == 3
    assert compare(src).stats.block_hits == 0


def test_projection_keys_and_markers_across_relocated_comments(tmp_path: Path) -> None:
    src = tmp_path / "main.mm"
    first = row("$( #*#* Mathbox for Ada #*#* $) $c T $. a $a T $.")
    second = row("$( #*#* Mathbox for Bob #*#* $) $( See ~ a . $) g $p T $= a $.")
    src.write_bytes((first + second).replace("\n", "\r\n").encode())
    cache = AnalysisCache(tmp_path / "cache")
    for req in ({Fact.CALLS}, {Fact.MATCHES}, {Fact.OWNERS, Fact.FRAMES}, set(Fact)):
        assert analyze(src, cache=cache, requested=req) == analyze(src, requested=req)
    before = analyze(src, cache=cache)
    assert (owned := before.owner("g")) and owned.owner == "Bob"
    assert [f.code for f in plan().run(before).findings][-2:] == ["RV006", "RV007"]
    # Change the first owner, keep the second byte-identical.
    src.write_bytes(
        ("\n" + first.replace("Ada", "Bob") + second).replace("\n", "\r\n").encode()
    )
    reused = compare(src)
    assert reused.stats.frames_reused == 2 and reused.stats.frames_rebound == 1
    after = analyze(src, cache=cache)
    assert not any(f.code in ("RV006", "RV007") for f in plan().run(after).findings)
    assert after.description("g")[0][0] == 3


def test_foundation_rebinds_hits_and_invalidates_ambient_hypotheses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "local.mm"
    src.write_text(row("g $p T x $= ( a ) B $."))
    for name, hyp in [("p", "fx"), ("q", "fy")]:
        Path(f"{name}.mm").write_text(f"$c T $. $v x $. {hyp} $f T x $. a $a T x $.")
        assert main(["install", name + ".mm", "--foundation"]) == 0
    cache = AnalysisCache(tmp_path / "cache")
    first = analyze(src, imports=["p"], cache=cache)
    second = analyze(src, imports=["q"], cache=cache)
    assert cache.stats.block_hits == cache.stats.scope_misses == 1
    assert cache.stats.hits == 1
    assert first.provider("a") == "p" and second.provider("a") == "q"
    assert first.contract("g").hypotheses[0].label == "fx"
    assert second.contract("g").hypotheses[0].label == "fy"
    assert second == analyze(src, imports=["q"])


def test_same_stack_content_different_scope_partition(tmp_path: Path) -> None:
    src = tmp_path / "local.mm"
    src.write_text(
        row("$v x $. ${ fx $f T x $.") + row("$} g $a T x $.") + row("a $a T x $.")
    )
    compare(src)
    assert not analyze(src).contract("g").hypotheses
    src.write_text(
        src.read_text().replace("${ fx $f T x $.", "fx $f T x $. ${ $v y $.")
    )
    assert compare(src).stats.scope_misses == 2
    assert (
        analyze(src, cache=AnalysisCache(tmp_path / "cache")).contract("g").hypotheses
    )


def test_abort_rolls_back_prior_blocks_and_counts(tmp_path: Path) -> None:
    from collections.abc import Generator

    from skfd.analysis.source import Source
    from skfd.interop.mm import IncludeGraph

    src = tmp_path / "entry.mm"
    src.write_text(row("a $a T $.") + row("g $p T $= ( a ) A $.") + row("last $a T $."))
    cache = AnalysisCache(tmp_path / "cache")
    source = Source(src, {}, cache=cache)
    it = source.statements(IncludeGraph(tmp_path))
    assert isinstance(it, Generator)
    for _, _, label, _, _ in it:
        if label == "last":
            break
    assert cache.stats.block_writes == 2 and cache.stats.writes == 1
    it.close()
    assert source._blocks is None
    with pytest.raises(RuntimeError, match="Incomplete"):
        source.snapshot()
    fresh = compare(src)
    assert fresh.stats.block_misses == 3
    assert fresh.stats.hits == 0


def test_repeated_bytes_use_current_parent_and_recover_on_undo(
    tmp_path: Path,
) -> None:
    # Both edits are already on disk. Neither edit needs to lex any bytes
    # after the first pass, but the middle block must change its projection.
    src = tmp_path / "a.mm"
    other = tmp_path / "b.mm"
    tail = row("g $a T x $. $}") + row("end $a T $.")
    src.write_text(row("${ fx $f T x $.") + tail)
    other.write_text(row("${ fy $f U x $.") + tail)
    compare(src)
    assert compare(other).stats.scope_misses == 1
    back = compare(src)
    assert back.stats.block_hits == 3 and back.stats.block_misses == 0
    assert back.stats.scope_misses == 1
    assert back.stats.frames_reused == back.stats.frames_built == 1
    assert compare(src).stats.frames_reused == 2
