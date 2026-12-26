"""Opt-in set.mm usage, revision and changes-set evidence. No upstream checkout required."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from skfd.analysis import AnalysisCache, ChangeLog, Fact, Unavailable, analyze, blocks
from skfd.cli import main
from skfd.lint import plan

BASE = """$c T $. ax-1 $a T $. ax-2 $a T $. df-clel $a T $.
$( Original. (Contributed by A, 1-Jan-2000.) $)
lemma $p T $= ( ax-1 ax-2 df-clel ) A $.
goal $p T $= lemma $.
"""
NOTE = "$( $j usage 'goal' avoids 'df-clel'; $)\n"


def run(c: pytest.CaptureFixture[str], *args: str, rc: int = 0) -> dict[str, Any]:
    c.readouterr()
    assert main(["lint", "--json", *args]) == rc
    data: dict[str, Any] = json.loads(c.readouterr().out)
    assert data["ok"] == (rc == 0)
    return data


def pair(folder: Path, old: str, new: str) -> tuple[str, ...]:
    a, b = folder / "old.mm", folder / "new.mm"
    a.write_text(old)
    b.write_text(new)
    return "--review-base", str(a), str(b)


def test_usage_label_does_not_need_a_decoder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p = tmp_path / "example.mm"
    # Like #5392 and #4559, both labels exist. A valid target name alone is insufficient.
    p.write_text(BASE + "goalALT $p T $= goal $.\n" + NOTE)
    r = run(capsys, "--review-usage", str(p))["review"][0]
    (f,) = r["findings"]
    assert f["code"] == "RV022" and f["line"] == 6 and f["related"]["line"] == 5
    assert f["evidence"] == {"target": "goal", "preceding": "goalALT"}
    assert r["usage_checks"]["checked_pairs"] == 1 and not r["skipped"]
    select = plan(select=["RV022"])
    assert select.requires == {Fact.DIRECTIVES}
    q = analyze(p, requested=select.requires)
    assert select.run(q).findings[0].code == "RV022"
    with pytest.raises(Unavailable):
        q.direct_calls("goal")
    limited = analyze(p, requested={Fact.NAMES})
    assert select.run(limited).skipped == {"RV022": "Not requested"}
    with pytest.raises(Unavailable):
        limited.directives()
    assert "usage_checks" not in run(capsys, "--review", str(p))["review"][0]


@pytest.mark.parametrize(
    "bad", ["'ax-1 'ax-2';", "'ax-1''ax-2';", "'ax-1'", ";", "ax-1;"]
)
def test_usage_malformed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], bad: str
) -> None:
    # Missing spaces and quotes were seen together in #4521.
    p = tmp_path / "bad.mm"
    p.write_text(BASE + "$( $j usage 'goal' avoids " + bad + " $)")
    r = run(capsys, "--review-usage", str(p))["review"][0]
    assert [f["code"] for f in r["findings"]] == ["RV023"]
    assert r["usage_checks"]["incomplete"][0]["label"] == "goal"
    assert r["usage_checks"]["checked_pairs"] == 0


def test_duplicate_unknown_and_delta(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Two consecutive reviews in #5011. An initially misspelled label was
    # replaced by two copies of the corrected annotation.
    wrong = NOTE.replace("df-clel", "ax-ref")
    a, b, c = pair(tmp_path, BASE + wrong, BASE + NOTE + NOTE)
    old = run(capsys, "--review-usage", b)["review"][0]
    (issue,) = old["findings"]
    assert issue["code"] == "RV025" and issue["evidence"]["unknown"] == ["ax-ref"]
    r = run(capsys, "--review-usage", a, b, c)["review"][0]
    (d,) = r["findings"]
    assert (d["code"], d["line"], d["related"]["line"]) == ("RV024", 6, 5)
    assert r["usage_checks"]["checked_pairs"] == 1
    src = Path(c).read_text()
    more = src + NOTE.replace("df-clel", "df-clel' 'df-clel")
    same = run(capsys, "--review-usage", *pair(tmp_path, src, "\n" + src))["review"][0]
    assert not same["findings"]
    larger = run(capsys, "--review-usage", *pair(tmp_path, src, more))["review"][0]
    assert [f["code"] for f in larger["findings"]] == ["RV024", "RV024"]
    assert larger["findings"][1]["evidence"]["duplicates"] == ["df-clel"]


def test_real_edges_and_history(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Same compressed header. Use A or C. goal never changes its own proof.
    orig = BASE + NOTE
    changed = orig.replace(") A $.", ") C $.")
    a, b, c = pair(tmp_path, orig, changed)
    good = run(capsys, "--review-usage", b)["review"][0]
    assert not good["findings"] and not good["skipped"]
    r = run(capsys, "--review-usage", a, b, c)["review"][0]
    assert not r["skipped"]
    assert r["usage_checks"] == {
        "commands": 1,
        "checked_pairs": 1,
        "violations": 1,
        "existing_violations": 0,
        "incomplete": [],
    }
    assert [(f["code"], f["label"]) for f in r["findings"]] == [
        ("RV030", "lemma"),
        ("RV031", "lemma"),
        ("RV026", "goal"),
    ]
    loss, guard, broken = r["findings"]
    assert loss["evidence"]["removed_via"] == {"ax-1": "ax-1"}
    assert guard["evidence"]["unguarded"] == ["ax-1"]
    assert broken["evidence"]["forbidden"] == "df-clel"
    assert broken["evidence"]["path"] == ["goal", "lemma", "df-clel"]
    assert [v["line"] for v in broken["evidence"]["path_sites"]] == [4, 3, 1]
    assert broken["related"]["label"] == "df-clel"
    r = run(capsys, "--review-usage", a, c, c)["review"][0]
    assert not r["findings"] and r["usage_checks"]["existing_violations"] == 1
    # The selector for history never narrows an explicit avoids command.
    r = run(capsys, "--review-usage", "--review-axiom-prefix", "ax-2", a, b, c)[
        "review"
    ][0]
    assert [f["code"] for f in r["findings"]] == ["RV026"]
    assert main(["lint", "--review-usage", "--sarif", c]) == 0
    (result,) = json.loads(capsys.readouterr().out)["runs"][0]["results"]
    assert result["ruleId"] == "RV026" and result["level"] == "note"
    assert result["relatedLocations"][0]["physicalLocation"]["region"]["startLine"] == 1
    flow = result["codeFlows"][0]["threadFlows"][0]["locations"]
    assert [x["location"]["message"]["text"] for x in flow] == [
        "goal",
        "lemma",
        "df-clel",
    ]
    assert [x["location"]["physicalLocation"]["region"]["startLine"] for x in flow] == [
        4,
        3,
        1,
    ]


@pytest.mark.parametrize("tag", ["Revised", "Proof shortened"])
def test_record_and_avoidance_are_independent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], tag: str
) -> None:
    after = BASE.replace(") A $.", ") B $.").replace(
        "2000.)", "2000.) (" + tag + " by B, 1-Jan-2001.)"
    )
    r = run(capsys, "--review-usage", *pair(tmp_path, BASE, after))["review"][0]
    (guard,) = r["findings"]
    assert guard["code"] == "RV031"
    assert guard["evidence"]["new_records"] == ["(" + tag + " by B, 1-Jan-2001.)"]
    recorded = after.replace(
        "goal $p", "$( $j usage 'lemma' avoids\n  'ax-1' ; $)\ngoal $p"
    )
    r = run(capsys, "--review-usage", *pair(tmp_path, BASE, recorded))["review"][0]
    assert not r["findings"] and not r["skipped"]
    # No new tag if an old revision is merely rewrapped. A deleted axiom
    # cannot be named by a new command.
    old = BASE.replace("Original.", "Original. (Revised by C, 1-Jan-2002.)")
    new = (
        old.replace("ax-1 $a T $. ", "")
        .replace("ax-1 ax-2", "ax-2")
        .replace("by C", "by\nC")
    )
    r = run(capsys, "--review-usage", *pair(tmp_path, old, new))["review"][0]
    assert [f["code"] for f in r["findings"]] == ["RV030"]


@pytest.mark.parametrize("now_used", [False, True])
def test_lost_guard(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], now_used: bool
) -> None:
    after = BASE.replace(") A $.", ") C $.") if now_used else BASE
    r = run(capsys, "--review-rule", "RV032", *pair(tmp_path, BASE + NOTE, after))[
        "review"
    ][0]
    (f,) = r["findings"]
    assert f["evidence"]["currently_used"] is now_used
    assert f["evidence"]["path"] == (["goal", "lemma", "df-clel"] if now_used else [])
    assert f["related"]["line"] == 5 and f["line"] == 4
    assert bool(f["evidence"]["path_sites"]) is now_used
    assert not run(
        capsys, "--review-rule", "RV032", *pair(tmp_path, BASE + NOTE, BASE + NOTE)
    )["review"][0]["findings"]


def test_invalid_graph_and_local_rules(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = BASE.replace(") A $.", ") D $.")
    args = pair(tmp_path, bad, BASE + NOTE + NOTE)
    r = run(capsys, "--review-usage", *args)["review"][0]
    assert [f["code"] for f in r["findings"]] == ["RV024"]
    assert set(r["skipped"]) == {"RV026", "RV030", "RV031", "RV032"}
    assert "usage_checks" not in r
    q = analyze(Path(args[2]))
    single = plan(select=["RV030", "RV031", "RV032", "RV029"]).run(q)
    assert len(single.skipped) == 4 and not single.findings
    assert main(["lint", "--review-usage", args[2]]) == 0
    assert "checked pairs=1" in capsys.readouterr().out
    r = run(capsys, "--review-usage", "--review-backend", "native", args[2], rc=1)
    assert "configuration" in r["diagnostics"][0]["message"]


def test_cache_boundaries_includes_and_inner_comments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(blocks, "_MIN", 1)
    monkeypatch.setattr(blocks, "_WINDOW", 256)

    def row(text: str) -> str:
        return text.rjust(139) + "\n"

    root = tmp_path / "db.mm"
    inc = tmp_path / "inc.mm"
    inc.write_text(row("inner $p T $= ax-1 $.") + NOTE.replace("goal", "inner"))
    root.write_text(
        row("ax-1 $a T $. df-clel $a T $.")
        + row("goal $p T $= $( $j usage 'bogus' avoids 'ax-1'; $) ax-1 $.")
        + NOTE
        + "$( Example $j usage 'bogus' avoids 'ax-1'; $)\n$[ inc.mm $]\n"
        + NOTE
        + "$[ inc.mm $]\n"
        + NOTE
        + "${ $}\n"
        + NOTE
    )
    cache = AnalysisCache(tmp_path / "cache")
    # Prime a different lexical projection first.
    analyze(root, requested={Fact.OWNERS, Fact.FRAMES}, cache=cache)
    original = analyze(root)
    cold = analyze(root, cache=cache)
    warm = analyze(root, cache=cache)
    assert cache.stats.block_hits > 0 and original == cold == warm
    rows = warm.directives()
    assert [r.preceding.label if r.preceding else None for r in rows] == [
        "goal",
        "inner",
        None,
        None,
        None,
    ]
    assert rows[1].path == str(inc) and rows[1].line == 2
    root.write_text("\n" + root.read_text().replace("goal $p", "other $p"))
    new = analyze(root, cache=cache)
    assert new == analyze(root)
    assert new.directives()[0].line == rows[0].line + 1
    assert new.directives()[0].preceding == new.declarations["other"].site
    assert original.directives() == rows


def test_nonadjacent_still_checks_the_named_theorem(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p = tmp_path / "named.mm"
    p.write_text(BASE + "other $p T $= df-clel $.\n" + NOTE.replace("df-clel", "ax-1"))
    r = run(capsys, "--review-usage", str(p))["review"][0]
    assert not r["skipped"]
    misplaced, broken = r["findings"]
    assert misplaced["code"] == "RV022" and misplaced["related"]["label"] == "other"
    assert broken["code"] == "RV026"
    assert broken["evidence"]["path"] == ["goal", "lemma", "ax-1"]


def test_partly_resolved_and_unsupported_members(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p = tmp_path / "partial.mm"
    p.write_text(
        BASE
        + NOTE.replace("df-clel", "lemma' 'ax-1' 'absent")
        + NOTE.replace("goal", "df-clel")
        + "$( $j syntax 'T'; $)\n"
    )
    r = run(capsys, "--review-usage", str(p))["review"][0]
    stats = r["usage_checks"]
    assert stats["commands"] == 2 and stats["checked_pairs"] == stats["violations"] == 1
    assert [s["label"] for s in stats["incomplete"]] == ["goal", "df-clel"]
    assert "RV026:current" in r["skipped"]
    assert [x["code"] for x in r["findings"]] == ["RV025", "RV026", "RV022"]


OLD_DB = """$c T $.
keep $a T $.
old $p T $= keep $.
gone $p T $= keep $.
removed $p T $= keep $.
$( #*#* Mathbox for Bea #*#* $)
promoted $p T $= keep $.
private $p T $= keep $.
"""
NEW_DB = """$c T $.
keep $a T $.
next1 $p T $= keep $.
next2 $p T $= keep $.
promoted $p T $= keep $.
"""
OLD_LOG = """DONE:
1-Jan-26 ancient [same] Some old note
1-Jan-26 old next2
"""
NEW_LOG = """2-Feb-26 old ghost
DONE:
 1-Jan-26 ancient    [same] Edited note
1-Jan-26 old next2
2-Feb-26 old next1
2-Feb-26 old next1 only repeats the target
2-Feb-26 old next2
2-Feb-26 removed ---
2-Feb-26 keep [--same--]
2-Feb-26 wrong next2
2-Feb-26 keep typo
2-Feb-26 ---- placeholder
3-Feb-26 old next1
"""


def logs(folder: Path) -> tuple[str, str, str]:
    old, new = folder / "before.txt", folder / "after.txt"
    old.write_text(OLD_LOG)
    new.write_text(NEW_LOG)
    return "--review-changes", str(old), str(new)


def test_table_targets_and_database_coverage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = (*logs(tmp_path), *pair(tmp_path, OLD_DB, NEW_DB))
    r = run(capsys, *args)["review"][0]
    assert r["comparison"]["changes"]["added_rows"] == 8 and not r["skipped"]
    assert "usage_checks" not in r
    found = {f["label"]: f for f in r["findings"]}
    assert len(found) == len(r["findings"]) == 5
    conflict = found["old"]
    assert conflict["code"] == "RV027" and conflict["path"] == args[2]
    assert conflict["evidence"]["targets"] == ["next1", "next2"]
    assert (conflict["line"], conflict["related"]["line"]) == (7, 5)
    assert found["wrong"]["code"] == found["keep"]["code"] == "RV028"
    assert found["wrong"]["evidence"]["missing"] == ["base"]
    assert found["keep"]["evidence"]["missing"] == ["current"]
    assert found["gone"]["code"] == found["promoted"]["code"] == "RV029"
    assert found["gone"]["path"] == args[-2] and found["promoted"]["path"] == args[-1]
    assert found["promoted"]["evidence"]["from"] == "Bea"
    r = run(capsys, "--review-rule", "RV028", *args)["review"][0]
    assert [f["label"] for f in r["findings"]] == ["wrong", "keep"]
    assert main(["lint", "--sarif", "--review-rule", "RV027", *args]) == 0
    (result,) = json.loads(capsys.readouterr().out)["runs"][0]["results"]
    assert result["ruleId"] == "RV027"
    assert result["locations"][0]["physicalLocation"]["artifactLocation"][
        "uri"
    ].endswith("after.txt")
    Path(args[2]).write_text(
        OLD_LOG + "2-Feb-26 old next1\n2-Feb-26 removed ---\n"
        "2-Feb-26 gone ---\n2-Feb-26 promoted [same]\n"
    )
    r = run(capsys, *args)["review"][0]
    assert not r["findings"] and not r["skipped"]


def test_log_snapshot_and_multiplicity(tmp_path: Path) -> None:
    _, a, b = logs(tmp_path)
    Path(b).write_text(OLD_LOG + "1-Jan-26 old next2\n")
    snapshot = ChangeLog.compare(Path(a), Path(b))
    Path(b).unlink()
    (added,) = snapshot.added
    assert added.new == "next2" and added.site.line == 4
    checks = plan(select=["RV027", "RV028", "RV029"], changes=snapshot)
    assert checks.requires == {Fact.OWNERS}
    _, old, new = pair(tmp_path, OLD_DB, NEW_DB)
    report = checks.run(
        analyze(Path(new), requested=checks.requires),
        base=analyze(Path(old), requested=checks.requires),
    )
    assert not report.skipped and {f.label for f in report.findings} == {
        "gone",
        "removed",
        "promoted",
    }


def test_log_configuration_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inputs = pair(tmp_path, OLD_DB, NEW_DB)
    tables = logs(tmp_path)
    for args in [(*tables, inputs[-1]), ("--review-rule", "RV028", *inputs)]:
        error = run(capsys, *args, rc=1)["diagnostics"][0]
        assert error["code"] == "SK001" and "--review-changes" in error["message"]
    new = Path(tables[-1])
    new.write_text("Only proposed changes.\n")
    assert "DONE:" in run(capsys, *tables, *inputs, rc=1)["diagnostics"][0]["message"]
    new.unlink()
    new.symlink_to(tables[1])
    assert "regular" in run(capsys, *tables, *inputs, rc=1)["diagnostics"][0]["message"]


def test_collective_move_entries_only_cover_their_scope(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # #5492 uses a wildcard. #5367 records a range. #5613 gives just a
    # section note, without a machine-readable set of members.
    start = "$c T $. ax $a T $.\n"
    box = "$( #*#* Mathbox for Bea #*#* $)\n"
    names = ["x1", "x2", "y", "z", "last", "extra", "more"]
    labels = "".join(f"{k} $p T $= ax $.\n" for k in names)
    args = (*logs(tmp_path), *pair(tmp_path, start + box + labels, start + labels))
    table = Path(args[2])
    entries = OLD_LOG + "1-Mar-26 x* [same]\n1-Mar-26 ~ y to ~ last : Moved\n"
    table.write_text(entries)
    r = run(capsys, *args)["review"][0]
    assert [(f["code"], f["label"]) for f in r["findings"]] == [
        ("RV029", "extra"),
        ("RV029", "more"),
    ]
    table.write_text(entries + "1-Mar-26 --- --- Moved section from Bea's mathbox\n")
    r = run(capsys, *args)["review"][0]
    (note,) = r["findings"]
    assert note["code"] == "RV029" and note["evidence"]["change"] == "group-review"
    assert note["evidence"]["labels"] == ["extra", "more"]
    assert note["related"]["path"] == str(table)
    # A pre-existing section note cannot group newly uncovered moves.
    Path(args[1]).write_text(
        OLD_LOG + "1-Mar-26 --- --- Moved section from Bea's mathbox\n"
    )
    r = run(capsys, *args)["review"][0]
    assert [f["label"] for f in r["findings"]] == ["extra", "more"]
    # Do not infer coverage when a range is reversed, or extends outside
    # the box. Never accept bare '*' as full coverage.
    table.write_text(
        OLD_LOG + "1-Mar-26 * [same]\n1-Mar-26 ~ z to ~ y\n1-Mar-26 ~ ax to ~ more\n"
    )
    r = run(capsys, *args)["review"][0]
    assert [f["label"] for f in r["findings"]] == names


def test_malformed_keyword_spacing_is_visible(tmp_path: Path) -> None:
    p = tmp_path / "keyword.mm"
    p.write_text(
        BASE + NOTE.replace("usage '", "usage'") + "$( $j usage-other 'goal'; $)"
    )
    checks = plan(select=["RV023"])
    r = checks.run(analyze(p, requested=checks.requires))
    assert [f.line for f in r.findings] == [5]


def test_table_date_width_and_prefix_dont_hide_deletions(tmp_path: Path) -> None:
    _, old, new = logs(tmp_path)
    Path(new).write_text(
        "DONE:\n01-Jan-26 ancient [same]\n01-Jan-26 old next2\n"
        "02-Feb-26 gone keep\n2-Feb-26 gone next2\n3-Feb-26 rem* [same]\n"
    )
    log = ChangeLog.compare(Path(old), Path(new))
    assert len(log.added) == 2
    _, a, b = pair(tmp_path, OLD_DB, NEW_DB)
    checks = plan(select=["RV027", "RV029"], changes=log)
    report = checks.run(
        analyze(Path(b), requested=checks.requires),
        base=analyze(Path(a), requested=checks.requires),
    )
    assert ("RV027", "gone") in {(f.code, f.label) for f in report.findings}
    assert ("RV029", "removed") in {(f.code, f.label) for f in report.findings}


def test_old_cleanup_does_not_fill_the_text_sample(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # #5082 removed dozens of OLD labels. Keep all sites available for
    # machine consumers, but show other removals in the bounded text output.
    start = "$c T $. ax $a T $.\n"
    labels = [f"stmt{n}OLD" for n in range(7)] + ["unrelated"]
    before = start + "".join(k + " $p T $= ax $.\n" for k in labels)
    flag, old, _ = logs(tmp_path)
    args = (flag, old, old, *pair(tmp_path, before, start))
    findings = run(capsys, *args)["review"][0]["findings"]
    assert [f["label"] for f in findings] == labels
    assert main(["lint", *args]) == 0
    output = capsys.readouterr().out
    assert "7 removals ending in OLD" in output
    assert "RV029 unrelated" in output
