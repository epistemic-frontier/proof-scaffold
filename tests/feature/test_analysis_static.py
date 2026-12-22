"""R9. Keep the original static checks as the fresh reference for every edit."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from skfd.analysis import AnalysisCache, blocks
from skfd.cli import main
from skfd.interop import style


@pytest.fixture(autouse=True)
def small(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(blocks, "_MIN", 1)
    monkeypatch.setattr(blocks, "_WINDOW", 512)
    monkeypatch.delenv("SKFD_PATH", raising=False)


def block(text: str) -> str:
    assert len(text.encode()) < 245
    return text.rjust(270) + "\n"


def check(
    path: Path, text: str, *imports: str, rules: tuple[str, ...] = ()
) -> style.Analysis:
    path.write_text(text)

    def run(cache: AnalysisCache | None) -> style.Analysis:
        result = style.Analysis(
            path.parent, review=True, review_rules=rules, cache=cache
        )
        result.metamath(path, path.parent, list(imports), {}, True)
        return result

    old = run(None)
    now = run(AnalysisCache(path.parent / "cache"))
    assert (now.issues, now.reports, now.files) == (old.issues, old.reports, old.files)
    assert bool(now.reports) == (not now.issues)
    return now


def test_only_comment_or_line_change_never_rescans_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "entry.mm"
    src = block("$c T $. a $a T $.") + block("$( See ~ a . $) p $p T $= ( a ) A $.")
    first = check(path, src)
    assert first.cache and first.cache.stats.static_proofs_checked == 1
    assert first.cache.stats.static_writes == 3

    def fail(code: str) -> bool:
        raise AssertionError(f"unexpected validation of {code}")

    monkeypatch.setattr(style, "_valid_encoding", fail)
    path.write_text("\n" + src.replace("See ~ a", "See ~ future"))
    cache = AnalysisCache(tmp_path / "cache")
    updated = style.Analysis(tmp_path, review=True, cache=cache)
    updated.metamath(path, tmp_path, [], {}, True)
    assert not updated.issues
    assert [
        (f.label, f.line) for f in updated.reports[0].findings if f.code == "RV003"
    ] == [("p", 3)]
    assert cache.stats.static_proofs_reused == 1
    assert cache.stats.static_proofs_checked == 0
    assert cache.stats.static_blocks_reused == 2 and not cache.stats.static_writes


@pytest.mark.parametrize("proof", ["a b", "( b a ) A", "( a b ) B"])
def test_removed_name_even_in_unused_header_slot(tmp_path: Path, proof: str) -> None:
    src = tmp_path / "t.mm"
    lead = block("$c T $. a $a T $. b $a T $.")
    tail = (
        block("f $p T $= b $.")
        + block(f"p $p T $= {proof} $.")
        + block("q $p T $= p $.")
    )
    check(src, lead + tail)
    changed = check(src, lead.replace("a $a", "z $a") + tail)
    (issue,) = changed.issues
    assert (issue.code, issue.line, issue.message) == (
        "MM005",
        3,
        "p uses unknown or inactive label 'a'",
    )
    assert changed.cache and changed.cache.stats.static_guard_misses == 1
    assert changed.cache.stats.static_proofs_checked == 0
    assert changed.cache.stats.static_proofs_rebound == 1
    assert changed.cache.stats.static_proofs_reused == 3
    assert not check(src, lead + tail).issues
    assert (
        check(src, lead.replace("a $a T $.", "") + tail + block("a $a T $."))
        .issues[0]
        .code
        == "MM005"
    )


def test_crossing_scopes_drop_only_incoming_hypotheses(tmp_path: Path) -> None:
    src = tmp_path / "t.mm"
    tail = block("x $p T $= i $. $} y $p T $= o $. $} z $p T $= a $.")
    start = block("$c T $. a $a T $. ${ o $e T $. ${ i $e T $.")
    check(src, start + tail)
    warm = check(src, start + tail)
    assert warm.cache and warm.cache.stats.static_proofs_reused == 3
    bad = check(src, block("$c T $. a $a T $. ${ ${ o $e T $. i $e T $.") + tail)
    assert [i.message for i in bad.issues] == ["y uses unknown or inactive label 'o'"]
    assert bad.cache and bad.cache.stats.static_guard_misses == 1
    broken = check(src, block("$c T $. a $a T $. ${ o $e T $. i $e T $.") + tail)
    assert [i.code for i in broken.issues] == ["MM005", "MM003"]
    assert check(src, "\n" + start + tail).reports


def test_scope_effects_duplicates_and_early_error_order(tmp_path: Path) -> None:
    src = tmp_path / "t.mm"
    tail = block("$c T $. a $a T $. ${ h $e T $. b $p T $= h a $. $}")
    check(src, tail)
    bad = check(src, block("${ a $a T $.") + tail)
    assert [(i.code, i.line) for i in bad.issues] == [
        ("MM003", 2),
        ("MM002", 2),
        ("MM003", 1),
    ]
    for broken in ("p $p T $.", "p $p T $= ? $.", "p $p T $= ( a $."):
        issues = check(src, block(broken) + block("q $p T $= p $.")).issues
        assert len(issues) == 2 and issues[1].code == "MM005"
    invalid = block("bad $p T $= ( unknown ) Z $. bad $a T $. $d t t $. f $f T $.")
    for _ in range(2):
        result = check(src, invalid)
        assert [i.code for i in result.issues] == [
            "MM006",
            "MM005",
            "MM002",
            "MM001",
            "MM001",
        ]
        assert result.cache and not result.cache.stats.static_writes


def test_includes_change_prefix_and_paths(tmp_path: Path) -> None:
    src = tmp_path / "t.mm"
    prefix = tmp_path / "base.mm"
    prefix.write_text(block("a $a T $."))
    text = block("$c T $. $[ base.mm $] $v x $.") + block("r $p T $= ( a ) A $.")
    check(src, text)
    prefix.write_text(block("a $e T $."))
    assert not check(src, text).issues
    prefix.write_text(block("${ a $e T $. $}"))
    bad = check(src, "\n" + text)
    assert [(i.path, i.code, i.line) for i in bad.issues] == [(str(src), "MM005", 3)]
    assert bad.cache and bad.cache.stats.static_guard_misses == 1
    prefix.unlink()
    assert "missing inclusion" in check(src, text).issues[0].message


def test_import_and_local_collision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("lib.mm").write_text("$c T $. a $a T $.")
    assert main(["install", "lib.mm"]) == 0
    path = tmp_path / "entry.mm"
    tail = block("p $p T $= ( a lib::a ) A $.")
    check(path, tail, "lib")
    assert check(path, tail).issues[0].code == "MM005"
    local = block("a $a T $. b $p T $= a $.")
    check(path, local)
    assert check(path, local, "lib").issues[0].code == "MM002"


def test_cli_skip_one_entry_repair_and_same_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "a.mm"
    other = tmp_path / "b.mm"
    other.write_text(block("$c T $. q $a T $."))
    keep = block("x $p T $= ( a ) A $.")
    base = block("a $a T $.")
    for text, rc in [(base + keep, 0), (keep, 1), ("\n" + keep, 1), (base + keep, 0)]:
        src.write_text(text)
        args = ["lint", "--json", "--review", str(src), str(other)]
        assert main(args) == rc
        expected = capsys.readouterr()
        assert main([*args, "--review-cache", str(tmp_path / "cache")]) == rc
        assert capsys.readouterr() == expected
        report = json.loads(expected.out)
        assert report["ok"] == (not rc)
        assert [r["entry"] for r in report["review"]] == (
            [str(other)] if rc else [str(src), str(other)]
        )


def test_damage_eviction_and_lexical_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "p.mm"
    text = block("a $a T $.") + block("g $p T $= ( a ) A $.")
    check(path, text)
    db = next((tmp_path / "cache").glob("*.sqlite3"))
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("UPDATE static_v1 SET value=x'00'")
        conn.commit()
    repaired = check(path, text)
    assert (
        repaired.cache
        and repaired.cache.stats.errors >= 2
        and repaired.cache.stats.static_proofs_checked == 1
    )
    monkeypatch.setattr("skfd.analysis.cache._STATIC_BUDGET", 1)
    small = check(path, text.replace("g $p", "z $p"))
    assert small.cache and small.cache.stats.static_evictions
    fallback = check(path, " " * 600 + text)
    assert fallback.cache and fallback.cache.stats.block_fallbacks
    assert fallback.cache.stats.static_proofs_checked == 1


def test_dynamic_provider_never_certifies_unknown_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("builder.py").write_text("raise AssertionError('must not execute')\n")
    assert main(["install", "builder.py"]) == 0
    path = tmp_path / "entry.mm"
    use = block("p $p T $= ( maybe ) A $.")
    lead = block("maybe $a T $.")
    check(path, lead + use)
    opaque = check(path, use, "builder")
    assert not opaque.issues
    assert (
        opaque.cache
        and not opaque.cache.stats.static_writes
        and opaque.cache.stats.static_proofs_checked == 1
    )
    shadow = check(path, block("${ maybe $e T $. $}") + use, "builder")
    assert shadow.issues[0].code == "MM005"
    assert check(path, use).issues[0].code == "MM005"


def test_unchanged_local_syntax_still_checks_ambient_slot_numbers(
    tmp_path: Path,
) -> None:
    src = tmp_path / "main.mm"
    use = block("p $p T $= ( a ) B $.")
    check(src, block("a $a T $. h $e T $.") + use)
    changed = check(src, block("a $a T $.") + use)
    assert not changed.issues
    assert changed.cache and changed.cache.stats.static_proofs_reused == 1
    assert "unknown compressed" in changed.reports[0].skipped["RV005"]


def test_live_scope_depth_local_constant_and_plan_switch(tmp_path: Path) -> None:
    src = tmp_path / "main.mm"
    text = block("$c T $. a $a T $.") + block("p $p T $= a $.")
    check(src, text)
    for code in ["RV007", "RV003", "RV005", "RV002"]:
        selected = check(src, text, rules=(code,))
        assert selected.cache and selected.cache.stats.static_blocks_reused == 2
    changed = check(src, block("${ h $e T $.") + text + block("$}"))
    assert [(i.line, i.code) for i in changed.issues] == [(2, "MM003")]
    assert changed.cache and changed.cache.stats.static_blocks_reused >= 2


def test_bad_proof_never_publishes_the_label(tmp_path: Path) -> None:
    src = tmp_path / "main.mm"
    rest = block("q $p T $= ( p ) A $.")
    original = block("a $a T $. p $p T $= ( a ) A $.")
    check(src, original + rest)
    for value, expected in [
        ("?", "MM004"),
        ("Z", "MM006"),
        ("A $x", "MM006"),
        ("A $=", "MM001"),
    ]:
        bad = original.replace(") A $.", f") {value} $.")
        first = check(src, bad + rest)
        assert first.issues[0].code == expected
        if value in ("?", "A $="):
            assert first.issues[-1].code == "MM005"
        assert check(src, original + rest).reports


def test_error_inside_late_parse_is_not_concealed(tmp_path: Path) -> None:
    src = tmp_path / "main.mm"
    text = block("a $a T $.") + block("p $p T $= a $.")
    check(src, text)
    bad = check(src, text + "$( unfinished")
    assert bad.issues and not bad.reports
    assert bad.cache and bad.cache.stats.static_proofs_reused == 1
    assert check(src, text).reports


def test_edited_block_rechecks_only_changed_proof_syntax(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "main.mm"
    lead = block("a $a T $. b $a T $.")
    use = block("p $p T $= ( a b ) A $. q $p T $= ( a b ) B $.")
    check(src, lead + use)
    original = style._valid_encoding
    seen: list[str] = []

    def validate(code: str) -> bool:
        seen.append(code)
        return original(code)

    monkeypatch.setattr(style, "_valid_encoding", validate)
    changed = lead + use.replace(") B $.", ") AB $.")
    src.write_text(changed)
    cache = AnalysisCache(tmp_path / "cache")
    result = style.Analysis(tmp_path, review=True, cache=cache)
    result.metamath(src, tmp_path, [], {}, True)
    assert not result.issues and seen == ["AB"]
    assert cache.stats.static_proofs_rebound == 1
    assert cache.stats.static_proofs_checked == 1
    broken = check(src, changed.replace("a $a", "x $a"))
    assert [x.code for x in broken.issues] == ["MM005", "MM005"]
    assert broken.cache and broken.cache.stats.static_proofs_rebound == 2
    assert not broken.cache.stats.static_proofs_checked


def test_all_125_placements_at_two_incoming_scope_exits(tmp_path: Path) -> None:
    from itertools import product

    path = tmp_path / "matrix.mm"
    tail = block(
        "p $p T $= ( a x ) A $. $} q $p T $= ( a y ) A $. $} r $p T $= ( a z ) A $."
    )
    for kinds in product(range(5), repeat=3):
        # 0 is global, 1 through 3 expire at increasing depths, 4 absent.
        levels = [["$c T $. a $a T $."], [], []]
        failed = []
        for i, (label, kind) in enumerate(zip("xyz", kinds, strict=True)):
            if kind < 4:
                levels[max(0, kind - 1)].append(
                    f"{label} {'$a' if kind==0 else '$e'} T $."
                )
            if kind > 3 - i:
                failed.append(f"{'pqr'[i]} uses unknown or inactive label {label!r}")
        lead = block(" ${ ".join(" ".join(row) for row in levels) + " $v v $.")
        current = check(path, lead + tail, rules=("RV003",))
        assert [issue.message for issue in current.issues] == failed
        assert current.cache
        if kinds != (0, 0, 0):
            assert current.cache.stats.static_proofs_checked == 0
            assert current.cache.stats.static_proofs_rebound == (3 if failed else 0)
            assert current.cache.stats.static_guard_misses == int(bool(failed))
