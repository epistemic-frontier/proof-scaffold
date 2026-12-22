"""R9 through R16. Keep the original static checks as the fresh reference for every edit."""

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
    # Two guards, one view, one column, one locator bucket and no successor.
    assert first.cache.stats.static_writes == 5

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
    assert cache.stats.static_proofs_rebound == 0
    assert cache.stats.static_proofs_guarded == 1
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
            assert current.cache.stats.static_proofs_rebound == len(failed)
            assert current.cache.stats.static_guard_misses == int(bool(failed))


def test_single_reader_same_and_distant_blocks(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    lead = block("a $a T $. b $a T $. nearby $p T $= b $.")
    rest = block("before $p T $= b $. p $p T $= ( b a ) A $. after $p T $= b $.")
    check(src, lead + rest)
    for prefix, line in [("", 2), ("\n\n", 4)]:
        result = check(src, prefix + lead.replace("a $a T $.", "") + rest)
        assert [(i.line, i.message) for i in result.issues] == [
            (line, "p uses unknown or inactive label 'a'")
        ]
        assert result.cache
        stats = result.cache.stats
        assert stats.static_proofs_checked == 0
        assert stats.static_proofs_rebound == 1
        # A clean declaration block was published on the first deletion.
        assert stats.static_proofs_guarded == (2 if prefix else 3)
        assert stats.static_reader_hits == (1 if prefix else 2)
        assert stats.static_proofs_indexed == 0
        assert stats.static_name_checks == 1
        assert stats.static_layout_hits == int(not prefix)
    assert not check(src, lead + rest).issues


def test_same_name_live_then_expired_even_across_repeated_pops(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    rest = block("p $p T $= h $. $} q $p T $= h h $. $} r $p T $= h $. s $p T $= a $.")
    check(src, block("a $a T $. h $a T $. ${ ${ $v x $.") + rest)
    for lead, missed in [
        ("${ h $e T $. ${", "r"),
        ("${ ${ h $e T $.", "qr"),
        ("${ ${", "pqr"),
    ]:
        result = check(src, block("a $a T $. " + lead + " $v x $.") + rest)
        assert [i.message for i in result.issues] == [
            f"{name} uses unknown or inactive label 'h'" for name in missed
        ]
        assert result.cache
        assert result.cache.stats.static_proofs_rebound == len(missed)
        assert result.cache.stats.static_reader_hits == 1


def test_declaration_between_readers_and_early_exits(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    start = "a $a T $. h $a T $. "
    p = "p $p T $= h $. "
    q = "q $p T $= ( a h ) A $. "
    r = "r $p T $= p $. "
    check(src, block(start + p + q + r))
    # Forward reference is invalid. The next use succeeds after declaration.
    moved = check(src, block(p + start + q + r))
    assert [i.message for i in moved.issues] == ["p uses unknown or inactive label 'h'"]
    assert moved.cache and moved.cache.stats.static_proofs_rebound == 1
    assert moved.cache.stats.static_reader_hits == 1
    for bad in ("p $p T $= ? $. ", "p $p T $. ", "p $p T $= ( h $. "):
        broken = check(src, block(start + bad + q + r))
        assert broken.issues[-1].message == "r uses unknown or inactive label 'p'"
        assert broken.cache and broken.cache.stats.static_proofs_checked == 1
        assert broken.cache.stats.static_proofs_rebound == 1
        assert broken.cache.stats.static_proofs_guarded == 1


def test_order_and_multiple_missing_refs_per_proof(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    head = block("a $a T $. b $a T $. c $a T $.")
    tail = block(
        "p $p T $= b a b $. q $p T $= ( c a b ) A $. r $p T $= c $. s $p T $= b $."
    )
    check(src, head + tail)
    result = check(src, block("c $a T $.") + tail)
    assert [i.message for i in result.issues] == [
        f"{label} uses unknown or inactive label '{name}'"
        for label, name in [("p", "b"), ("q", "a"), ("s", "b")]
    ]
    assert result.cache and result.cache.stats.static_proofs_rebound == 3
    assert result.cache.stats.static_proofs_guarded == 1
    assert not check(src, head + tail).issues


def test_split_block_mixed_syntax_and_postings(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    lead = block("a $a T $. b $a T $.")
    p = "p $p T $= a $. "
    q = "q $p T $= b $. "
    r = "r $p T $= p $. "
    check(src, lead + block(p + q + r))
    mixed = block(p + "x $p T $= a $. " + q) + block(r)
    result = check(src, lead + mixed)
    assert result.cache
    s = result.cache.stats
    assert (
        s.static_proofs_checked,
        s.static_proofs_rebound,
        s.static_proofs_guarded,
    ) == (1, 0, 3)
    assert s.static_proofs_indexed == 1 and s.static_rows_reused == 3
    again = check(src, block("b $a T $.") + mixed)
    assert [i.message.split()[0] for i in again.issues] == ["p", "x"]
    assert again.cache and again.cache.stats.static_proofs_rebound == 2
    assert again.cache.stats.static_reader_hits == 1


def test_rebuild_evicted_reader_data_under_failed_guard(tmp_path: Path) -> None:
    from skfd.interop.static_blocks import _reader_key

    src = tmp_path / "entry.mm"
    lead = block("a $a T $. b $a T $.")
    tail = block("p $p T $= a $. q $p T $= ( b a ) A $. r $p T $= b $.")
    check(src, lead + tail)
    key = _reader_key([("p", "T $= a"), ("q", "T $= ( b a ) A"), ("r", "T $= b")])
    db = next((tmp_path / "cache").glob("*.sqlite3"))
    with closing(sqlite3.connect(db)) as conn:
        assert (
            conn.execute(
                "UPDATE static_v1 SET value=x'00' WHERE key=?", (key,)
            ).rowcount
            == 1
        )
        conn.commit()
    result = check(src, block("b $a T $.") + tail)
    assert [x.message.split()[0] for x in result.issues] == ["p", "q"]
    assert result.cache
    stats = result.cache.stats
    assert stats.errors and not stats.static_reader_hits
    assert stats.static_proofs_indexed == 0 and stats.static_rows_reused == 3
    assert stats.static_proofs_checked == 0
    assert stats.static_proofs_rebound == 2
    assert stats.static_proofs_guarded == 1
    # A partial walk must not replace a bad record with plausible evidence.
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute(
            "SELECT value FROM static_v1 WHERE key=?", (key,)
        ).fetchone() == (b"\x00",)


def test_guard_does_not_recheck_unrelated_names(tmp_path: Path) -> None:
    path = tmp_path / "entry.mm"
    lead = block("a $a T $. b $a T $. c $a T $. d $a T $. e $a T $.")
    tail = block("p $p T $= b c d e $. q $p T $= ( e c a ) A $. r $p T $= b c $.")
    check(path, lead + tail)
    result = check(path, lead.replace("a $a", "x $a") + tail)
    assert result.cache and len(result.issues) == 1
    stats = result.cache.stats
    assert stats.static_guard_misses == 1 and stats.static_name_checks == 1
    assert stats.static_proofs_rebound == 1 and stats.static_reader_hits == 1


def test_nonconsecutive_mixed_positions_survive_cache_publication(
    tmp_path: Path,
) -> None:
    path = tmp_path / "entry.mm"
    # The first read after the next change is in a newly inserted proof.
    lead = block("a $a T $. b $a T $.")
    old = "p $p T $= a $. q $p T $= b $. r $p T $= a $."
    check(path, lead + block(old))
    updated = block("x $p T $= a $. " + old)
    check(path, lead + updated)
    moved = block("x $p T $= a $. a $a T $. " + old)
    result = check(path, block("b $a T $.") + moved)
    assert [i.message for i in result.issues] == [
        "x uses unknown or inactive label 'a'"
    ]
    assert result.cache and result.cache.stats.static_proofs_rebound == 1


def test_local_hypothesis_expires_in_changed_block(tmp_path: Path) -> None:
    path = tmp_path / "entry.mm"
    p, q, r = ("p $p T $= h $.", "q $p T $= h $.", "r $p T $= a $.")
    root = "a $a T $. "
    check(path, block(root + "h $a T $. " + p + " " + q + " " + r))
    result = check(path, block(root + "${ h $e T $. " + p + " $} " + q + " " + r))
    assert [i.message for i in result.issues] == [
        "q uses unknown or inactive label 'h'"
    ]
    assert result.cache and result.cache.stats.static_proofs_rebound == 1
    assert result.cache.stats.static_reader_hits == 1


def test_layout_match_still_checks_external_names_and_local_errors(
    tmp_path: Path,
) -> None:
    src = tmp_path / "entry.mm"
    lead = block("a $a T $. b $a T $.")
    proofs = "p $p T $= b $. q $p T $= ( b a ) A $."
    check(src, lead + block("x $a T $. " + proofs))
    result = check(src, block("b $a T $.") + block("x $f T $. " + proofs))
    assert [i.code for i in result.issues] == ["MM001", "MM005"]
    assert result.cache
    assert result.cache.stats.static_layout_hits == 1
    assert result.cache.stats.static_proofs_rebound == 1
    assert result.cache.stats.static_name_checks == 1
    assert result.cache.stats.static_proofs_indexed == 0


def test_layout_moves_incoming_pop_across_identical_proofs(tmp_path: Path) -> None:
    path = tmp_path / "entry.mm"
    lead = block("a $a T $. ${ h $e T $.")
    first = "p $p T $= a $. "
    second = "q $p T $= h $. "
    check(path, lead + block(first + second + "$}"))
    result = check(path, lead + block(first + "$} " + second))
    assert [i.message for i in result.issues] == [
        "q uses unknown or inactive label 'h'"
    ]
    assert result.cache
    assert result.cache.stats.static_reader_hits == 1
    assert not result.cache.stats.static_layout_hits
    assert result.cache.stats.static_proofs_rebound == 1


def test_layout_lost_guard_falls_back_to_scheduled_checks(tmp_path: Path) -> None:
    from skfd.interop.static_blocks import _reader_key

    path = tmp_path / "entry.mm"
    lead = block("a $a T $.")
    tail = "p $p T $= a $. q $p T $= p $."
    check(path, lead + block("x $a T $. " + tail))
    key = _reader_key([("p", "T $= a"), ("q", "T $= p")])
    db = next((tmp_path / "cache").glob("*.sqlite3"))
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("DELETE FROM static_v1 WHERE key != ?", (key,))
        conn.commit()
    result = check(path, block("y $a T $. " + tail))
    assert [i.message for i in result.issues] == [
        "p uses unknown or inactive label 'a'"
    ]
    assert result.cache
    assert not result.cache.stats.static_layout_hits
    assert result.cache.stats.static_reader_hits == 1
    assert result.cache.stats.static_proofs_rebound == 1


def test_only_requested_column_across_several_blocks(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    lead = block("b $a T $. c $a T $.")
    tail = block("a $a T $. p $p T $= b a a $. q $p T $= c $.") + block(
        "r $p T $= ( b a ) A $. s $p T $= c $. t $p T $= a b $."
    )
    first = check(src, lead + tail)
    assert first.cache and first.cache.stats.static_proofs_indexed == 5
    changed = check(src, lead + tail.replace("a $a T $.", ""))
    assert [i.message.split()[0] for i in changed.issues] == ["p", "r", "t"]
    assert changed.cache
    stats = changed.cache.stats
    assert stats.static_column_reads == 1
    assert stats.static_column_pairs == stats.static_name_checks == 3
    assert stats.static_column_bytes > 0
    assert not stats.static_row_pages and not stats.static_proofs_indexed
    warm = check(src, lead + tail)
    assert warm.cache and not warm.cache.stats.static_column_reads
    assert not warm.cache.stats.static_row_pages


def test_move_split_then_delete_with_old_and_new_rows(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    lead = block("a $a T $. b $a T $. c $a T $.")
    p, q, r, s = (
        "p $p T $= a $. ",
        "q $p T $= b $. ",
        "r $p T $= a b $. ",
        "s $p T $= c $. ",
    )
    initial = block(p + q) + block(r + s)
    check(src, lead + initial)
    mixed = block(s + "x $p T $= a c $. " + p + r) + block(q)
    result = check(src, lead + mixed)
    assert result.cache
    stats = result.cache.stats
    assert stats.static_proofs_indexed == 1 and stats.static_rows_reused == 4
    assert stats.static_pairs_indexed == 2 and stats.static_row_pairs == 5
    assert not stats.static_column_reads
    changed = check(src, block("b $a T $. c $a T $.") + mixed)
    assert [i.message.split()[0] for i in changed.issues] == ["x", "p", "r"]
    assert changed.cache
    stats = changed.cache.stats
    assert stats.static_column_reads == 2 and stats.static_column_pairs == 3
    assert not stats.static_row_pages and not stats.static_proofs_indexed
    for body in [initial, mixed]:
        again = check(src, lead + body)
        assert again.cache and not again.cache.stats.static_writes


@pytest.mark.parametrize("damage", ["column", "both", "unused"])
def test_eviction_or_damage_never_implies_absence(tmp_path: Path, damage: str) -> None:
    from skfd.interop.static_blocks import _reader_key
    from skfd.interop.static_index import View, _column_key, _digest_key

    src = tmp_path / "entry.mm"
    lead = block("a $a T $. b $a T $.")
    tail = block("p $p T $= a $. q $p T $= ( b a ) A $. r $p T $= b $.")
    check(src, lead + tail)
    key = _reader_key([("p", "T $= a"), ("q", "T $= ( b a ) A"), ("r", "T $= b")])
    cache = AnalysisCache(tmp_path / "cache")
    with cache.session() as db:
        data = db.read_block(key, table="static_v1")
        assert data is not None
        segment, _ = View.load(data).rows()[0]
    with closing(sqlite3.connect(next(cache.directory.glob("*.sqlite3")))) as conn:
        name = "b" if damage == "unused" else "a"
        assert (
            conn.execute(
                "UPDATE static_v1 SET value=x'00' WHERE key=?",
                (_column_key(segment, name),),
            ).rowcount
            == 1
        )
        if damage == "both":
            assert (
                conn.execute(
                    "DELETE FROM static_v1 WHERE key=?", (_digest_key(segment, 0),)
                ).rowcount
                == 1
            )
        conn.commit()
    missing = check(src, block("b $a T $.") + tail)
    assert [i.message.split()[0] for i in missing.issues] == ["p", "q"]
    assert missing.cache
    stats = missing.cache.stats
    assert stats.errors == int(damage != "unused")
    assert stats.static_column_reads == int(damage == "unused")
    assert stats.static_rows_reused == stats.static_replayed_rows == 0
    assert stats.static_projection_rows == (0 if damage == "unused" else 3)
    assert stats.static_projection_pairs == (0 if damage == "unused" else 2)
    assert not stats.static_digest_pages and not stats.static_row_pages
    assert not stats.static_proofs_checked and not stats.static_proofs_indexed
    assert not check(src, lead + tail).issues


def test_selected_column_filters_removed_and_superseded_rows(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    lead = block("a $a T $. b $a T $.")
    old = block("p $p T $= a $. q $p T $= a $. r $p T $= a $. s $p T $= a $.")
    check(src, lead + old)
    new = block("s $p T $= a $. p $p T $= b $. q $p T $= a $.")
    check(src, lead + new)
    result = check(src, block("b $a T $.") + new)
    assert [i.message.split()[0] for i in result.issues] == ["s", "q"]
    assert result.cache
    stats = result.cache.stats
    # The immutable old column still contains p and r. No new row reads a.
    assert stats.static_column_reads == 1 and stats.static_column_pairs == 4
    assert stats.static_proofs_rebound == stats.static_name_checks == 2
    assert not stats.static_row_pages and not stats.static_proofs_indexed
    assert not check(src, lead + old).issues


def test_mixed_segment_lost_column_needs_complete_fallback(tmp_path: Path) -> None:
    from skfd.interop.static_blocks import _reader_key
    from skfd.interop.static_index import View, _column_key

    src = tmp_path / "entry.mm"
    lead = block("a $a T $. b $a T $.")
    check(src, lead + block("p $p T $= a $."))
    tail = block("p $p T $= a $. q $p T $= ( b a ) A $.")
    check(src, lead + tail)
    cache = AnalysisCache(tmp_path / "cache")
    with cache.session() as db:
        data = db.read_block(
            _reader_key([("p", "T $= a"), ("q", "T $= ( b a ) A")]), table="static_v1"
        )
        assert data is not None
        first, second = View.load(data).rows()
        assert first[0] != second[0]
    with closing(sqlite3.connect(next(cache.directory.glob("*.sqlite3")))) as conn:
        assert (
            conn.execute(
                "DELETE FROM static_v1 WHERE key=?", (_column_key(second[0], "a"),)
            ).rowcount
            == 1
        )
        conn.commit()
    missing = check(src, block("b $a T $.") + tail)
    assert [i.message.split()[0] for i in missing.issues] == ["p", "q"]
    assert missing.cache
    assert missing.cache.stats.static_column_reads == 1
    assert missing.cache.stats.static_rows_reused == 0
    assert missing.cache.stats.static_projection_rows == 2
    assert missing.cache.stats.static_projection_pairs == 2
    assert missing.cache.stats.static_proofs_rebound == 2


def test_local_becomes_external_then_expires_in_republished_guard(
    tmp_path: Path,
) -> None:
    src = tmp_path / "entry.mm"
    lead = block("a $a T $. ${ $v v $.")
    local = block("h $a T $. p $p T $= h $. $} q $p T $= h $.")
    tail = block("p $p T $= h $. $} q $p T $= h $.")
    check(src, lead + local)
    moved = check(src, block("a $a T $. h $a T $. ${ $v v $.") + tail)
    assert moved.cache and moved.cache.stats.static_column_pairs == 2
    expired = check(src, block("a $a T $. ${ h $e T $.") + tail)
    assert [i.message.split()[0] for i in expired.issues] == ["q"]
    assert expired.cache and expired.cache.stats.static_column_pairs == 2
    assert not check(src, lead + local).issues


def test_batch_boundary_and_empty_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from skfd.interop import static_index

    monkeypatch.setattr(static_index, "_LIMIT", 2)
    monkeypatch.setattr(static_index, "_PAGE", 1)
    src = tmp_path / "entry.mm"
    lead = block("a $a T $. b $a T $.")
    first = block("p $p T $= ( ) A $. q $p T $= a $.")
    second = block("r $p T $= b $. s $p T $= a $.")
    result = check(src, lead + first + second)
    assert result.cache and result.cache.stats.static_segments_written == 2
    reordered = block("s $p T $= a $. q $p T $= a $.") + block(
        "p $p T $= ( ) A $. r $p T $= b $."
    )
    rearranged = check(src, lead + reordered)
    assert rearranged.cache and rearranged.cache.stats.static_rows_reused == 4
    assert not rearranged.cache.stats.static_proofs_indexed
    missing = check(src, block("b $a T $.") + reordered)
    assert [i.message.split()[0] for i in missing.issues] == ["s", "q"]
    assert missing.cache and missing.cache.stats.static_column_reads == 2


@pytest.mark.parametrize("width", [1, 2, 3, 4, 5, 8])
def test_sparse_and_broad_deletions_agree_with_ordered_loop(
    tmp_path: Path, width: int
) -> None:
    src = tmp_path / "entry.mm"
    names = "abcdefgh"
    lead = "".join(f"{name} $a T $. " for name in names)
    tail = block("p $p T $= h g f e d c b a $. q $p T $= a z $. r $p T $= z $.")
    check(src, block("z $a T $. " + lead) + tail)
    reduced = "".join(f"{n} $a T $. " for n in names[width:])
    changed = check(src, block("z $a T $. " + reduced) + tail)
    assert [i.message for i in changed.issues] == [
        f"p uses unknown or inactive label {names[width-1]!r}",
        "q uses unknown or inactive label 'a'",
    ]
    assert changed.cache
    stats = changed.cache.stats
    assert stats.static_proofs_rebound == 2 and stats.static_proofs_guarded == 1
    assert stats.static_name_checks == width + 1
    assert stats.static_column_reads == int(width == 1)
    assert stats.static_pair_streams == int(width == 2)
    assert stats.static_pair_rows == 3 * int(width == 2)
    assert not stats.static_replayed_rows
    assert stats.static_joint_rows == 3 * int(width >= 2)
    assert stats.static_joint_names == (width if width >= 2 else 0)
    assert not stats.static_row_pages
    assert stats.static_dense_scans == int(width > 2)
    assert not stats.static_proofs_indexed


@pytest.mark.parametrize("damage", ["none", "missing", "corrupt"])
def test_predict_only_exact_successors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    from skfd.interop import static_index
    from skfd.interop.static_blocks import _reader_key

    monkeypatch.setattr(static_index, "_PAGE", 3)
    path = tmp_path / "edit.mm"
    lead = block("a $a T $. b $a T $.")
    proofs = [(f"p{i}", "T $= a") for i in range(9)]

    def tail(rows: list[tuple[str, str]]) -> str:
        return block(" ".join(f"{label} $p {body} $." for label, body in rows))

    cold = check(path, lead + tail(proofs))
    assert cold.cache
    if damage != "none":
        with cold.cache.session() as db:
            data = db.read_block(_reader_key(proofs), table="static_v1")
            assert data is not None
            segment, _ = static_index.View.load(data).rows()[0]
        key = static_index._digest_key(segment, 1)
        with closing(
            sqlite3.connect(next(cold.cache.directory.glob("*.sqlite3")))
        ) as conn:
            sql = (
                "DELETE FROM static_v1"
                if damage == "missing"
                else "UPDATE static_v1 SET value=x'00'"
            )
            assert conn.execute(sql + " WHERE key=?", (key,)).rowcount == 1
            conn.commit()
    # Same label in the expected slot, different body. The miss must
    # validate syntax and the new reference even when the page was intact.
    bad = proofs[:6] + [("p6", "T $= ( b ) ?")] + proofs[7:]
    invalid = check(path, lead + tail(bad))
    assert [d.code for d in invalid.issues] == ["MM004"]
    assert invalid.cache and not invalid.cache.stats.static_writes
    updated = proofs[:6] + [("p6", "T $= ( b ) A")] + proofs[7:]
    ok = check(path, lead + tail(updated))
    assert ok.cache and not ok.issues
    stats = ok.cache.stats
    assert stats.static_proofs_checked == stats.static_proofs_indexed == 1
    assert stats.static_rows_reused == stats.static_replayed_rows == 8
    assert stats.static_predicted_rows == (6 if damage == "none" else 3)
    assert stats.static_digest_pages == (3 if damage == "none" else 2)
    assert stats.errors == int(damage == "corrupt")
    missing = check(path, block("a $a T $.") + tail(updated))
    assert [d.message for d in missing.issues] == [
        "p6 uses unknown or inactive label 'b'"
    ]
    assert not check(path, lead + tail(proofs)).issues


def test_random_order_suspends_prediction_until_an_adjacent_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from skfd.interop import static_index

    monkeypatch.setattr(static_index, "_PAGE", 1)
    path = tmp_path / "move.mm"

    def source(order: list[int]) -> str:
        return block("a $a T $. " + " ".join(f"p{i} $p T $= a $." for i in order))

    check(path, source(list(range(10))))
    result = check(path, source([1, 3, 0, 2, 5, 4, 6, 7, 8, 9]))
    assert result.cache
    stats = result.cache.stats
    assert stats.static_replayed_rows == stats.static_rows_reused == 10
    assert stats.static_digest_pages == 4
    assert stats.static_predicted_rows == 2
    assert not stats.static_proofs_checked and not stats.static_proofs_indexed


@pytest.mark.parametrize("drop", [False, True])
@pytest.mark.parametrize("persist", [False, True])
def test_packed_recovery_preserves_the_first_bad_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drop: bool, persist: bool
) -> None:
    from skfd.analysis import cache
    from skfd.interop import static_blocks, static_index, static_storage

    if persist:
        monkeypatch.setattr(static_blocks, "_MIN_PROJECTION", 2)

    monkeypatch.setattr(static_index, "_LARGE", 2)
    monkeypatch.setattr(static_storage, "_LARGE", 2)
    entry = tmp_path / "example.mm"
    prefix = block("$c T $. a $a T $. b $a T $. c $a T $.")
    proof = block("x $p T $= c $. y $p T $= ( b a c ) C $.")
    first = check(entry, prefix + proof)
    assert first.cache and first.cache.stats.static_columns_packed == 3
    if drop:
        with closing(sqlite3.connect(tmp_path / "cache" / cache._DATABASE)) as db:
            assert db.execute("DELETE FROM static_v1 WHERE length(key)>32").rowcount > 0
            db.commit()
    broken = check(entry, block("$c T $. c $a T $.") + proof)
    assert [i.message for i in broken.issues] == [
        "y uses unknown or inactive label 'b'"
    ]
    assert broken.cache and not broken.cache.stats.static_replayed_rows
    assert not broken.cache.stats.static_pack_reads
    assert broken.cache.stats.static_pair_rows == 2
    assert broken.cache.stats.static_joint_pairs == 2
    assert broken.cache.stats.static_projection_writes == (2 if persist else 0)
    assert not broken.cache.stats.static_projection_rows
    assert broken.cache.stats.static_proofs_rebound == 1
    assert not check(entry, prefix + proof).issues
    moved = check(entry, prefix + block("y $p T $= ( b a c ) C $. x $p T $= c $."))
    assert moved.cache and moved.cache.stats.static_route_hits == 2
    assert not moved.cache.stats.static_proofs_checked
