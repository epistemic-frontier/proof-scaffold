"""PR review regression controls. No network, project imports or global store."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from skfd.analysis import Fact, Unavailable, analyze
from skfd.cli import main


def run(c: pytest.CaptureFixture[str], *args: str, rc: int = 0) -> dict[str, Any]:
    c.readouterr()
    assert main(["lint", "--json", *args]) == rc
    out: dict[str, Any] = json.loads(c.readouterr().out)
    assert out["ok"] == (rc == 0)
    return out


def pair(tmp: Path, old: str, new: str) -> tuple[str, str, str]:
    a, b = tmp / "old.mm", tmp / "new.mm"
    a.write_text(old)
    b.write_text(new)
    return "--review-base", str(a), str(b)


def test_impact_and_actual_calls(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Same compressed table in both versions. AZC recalls the first result.
    db = """$c T $. ax-first $a T $. ax-second $a T $.
${ h1 $e T $. h2 $e T $. pair $a T $. $}
step $p T $= ( ax-first ax-second ) A $.
use $p T $= ( step pair ) AZCB $.
tail $p T $= use $.
"""
    args = pair(
        tmp_path, db, db.replace(") A $.", ") B $.") + "\nextra $p T $= step $."
    )
    r = run(capsys, *args)["review"][0]
    delta = {f["label"]: f["evidence"] for f in r["findings"] if f["code"] == "RV010"}
    assert list(delta) == ["step", "use", "tail"]
    assert [v["body_changed"] for v in delta.values()] == [True, False, False]
    assert all(
        v["added"] == ["ax-second"] and v["removed"] == ["ax-first"]
        for v in delta.values()
    )
    assert delta["tail"]["removed_via"] == {"ax-first": "use"}
    assert delta["use"]["added_via"] == {"ax-second": "step"}
    assert delta["step"]["removed_via"] == {"ax-first": "ax-first"}
    callers = {f["label"]: f["evidence"] for f in r["findings"] if f["code"] == "RV011"}
    assert callers["step"]["callers"] == {"use": 1, "extra": 1}
    assert callers["extra"]["callers"] == {}
    assert r["comparison"]["common_theorems"] == 3
    assert r["comparison"]["axiom_delta_edited"] == 1
    assert r["comparison"]["axiom_delta_unchanged_body"] == 2
    assert r["comparison"]["added_theorems"] == ["extra"]
    assert r["comparison"]["changed_bodies"] == ["step"]


def test_distinct_and_scope(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = """$c T $. $v a b c $. fa $f T a $. fb $f T b $. fc $f T c $.
$d a b $.
${ $d b c $. $d a c $.
$d a b c $. ax $a T a $. $}
${ $d a b c $. other $a T b $. $}
"""
    args = pair(tmp_path, db, "\n" + db)
    assert not run(capsys, *args)["review"][0]["findings"]
    r = run(capsys, "--review-rule", "RV009", args[-1])["review"][0]
    (f,) = r["findings"]
    assert (f["label"], f["line"]) == ("ax", 5)
    assert len(f["evidence"]["covered_by"]) == 3
    assert f["evidence"]["variables"] == ["a", "b", "c"]
    q = analyze(Path(args[-1]), requested={Fact.DESCRIPTIONS})
    with pytest.raises(Unavailable):
        q.distinct_clauses()


def test_pair_error_no_partial(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = "$c T $. ax-1 $a T $. g $p T $= ( ax-1 ) A $."
    args = pair(tmp_path, db.replace(") A", ") B"), db)
    r = run(capsys, *args)["review"][0]
    assert "base" in r["skipped"]["RV010"].lower()
    assert "RV011" in r["skipped"] and not r["findings"]
    Path(args[1]).write_text(db.replace("ax-1 )", "unknown )"))
    broken = run(capsys, *args, rc=1)
    assert not broken["review"] and broken["diagnostics"][0]["code"] == "MM005"


def test_essential_permutation_and_axiom_counterexample(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "variants.mm"
    path.write_text("""$c T A B $. ax-one $a T $. ax-two $a T $.
${ a $e T A $. b $e T B $. b2 $e T B $. x $p T $= ax-one $. $}
${ c $e T B $. d $e T A $. e $e T B $. y $p T $= ax-one $. $}
${ f $e T A $. g $e T B $. z $p T $= ax-one $. $}
h $p T $= ax-one $. i $p T $= ax-two $. j $p T $= ax-one $.
""")
    out = run(capsys, "--review-rule", "RV012", str(path))["review"][0]
    y, i = out["findings"]
    assert y["label"] == "y" and y["related"]["label"] == "x"
    assert y["evidence"] == {
        "permutation": [2, 1, 3],
        "only_earlier": [],
        "only_here": [],
    }
    assert i["label"] == "i" and i["related"]["label"] == "h"
    assert i["evidence"] == {
        "permutation": [],
        "only_earlier": ["ax-one"],
        "only_here": ["ax-two"],
    }
    assert not run(capsys, "--review-base", str(path), str(path))["review"][0][
        "findings"
    ]


def test_local_dv_trace_and_replay_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p = tmp_path / "d.mm"
    db = """$c T $. $v x y z $. fx $f T x $. fy $f T y $. fz $f T z $.
${ $d x y $. rule $a T x y $. $}
${ $d x y z $.
goal $p T x y $= ( rule ) ABC $.
other $p T y z $= fy fz rule $.
bad $p T y x $= ( rule ) ABC $.
$}
"""
    p.write_text(db)

    def review(*names: str) -> dict[str, Any]:
        return run(
            capsys, *(word for n in names for word in ("--review-dv", n)), str(p)
        )["review"][0]

    r = review("goal", "other", "bad", "missing")
    assert r["dv_usage"]["goal"] == {
        "used": [[["x", "y"], 3, "rule"]],
        "unused": [["x", "z"], ["y", "z"]],
    }
    assert r["dv_usage"]["other"]["used"] == [[["y", "z"], 3, "rule"]]
    assert [v["label"] for v in r["findings"]] == ["goal", "other"]
    assert set(r["skipped"]) == {"RV017:bad", "RV017:missing"}
    p.write_text(db.replace("$d x y z $.", "$d x z $."))
    failed = review("goal")
    assert "disjoint_violation" in failed["skipped"]["RV017:goal"]
    assert not failed["findings"] and "dv_usage" not in failed
    p.write_text(db.replace("$d x y z $.", "$d x y $."))
    ok = review("goal")
    assert not ok["findings"] and ok["dv_usage"]["goal"]["unused"] == []
    assert not ok["skipped"]
    assert not run(capsys, "--review-rule", "RV017", str(p), rc=1)["review"]


def test_dv_saved_results_and_header(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p = tmp_path / "a.mm"
    p.write_text("""$c T $. ax $a T $.
${ a $e T $. b $e T $. both $a T $. $}
goal $p T $= ( ax both ) AZCB $.
""")
    assert (
        run(capsys, "--review-dv", "goal", str(p))["review"][0]["dv_usage"]["goal"][
            "used"
        ]
        == []
    )
    p.write_text("$c T $. $v x $. f $f T x $. t $p T x $= ( f ) A $.")
    assert (
        "mandatory"
        in run(capsys, "--review-dv", "t", str(p))["review"][0]["skipped"]["RV017:t"]
    )


def test_revision_tags_and_caller_limit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = """$c T $. alt-z $a T $. alt-a $a T $.
$( Example. (Contributed by A, 1-Jan-2000.) $) h $p T $= alt-z $.
a $p T $= h $. b $p T $= h $. c $p T $= h $. gone $p T $= h $.
"""
    change = db.replace("= alt-z", "= alt-a").replace(" gone $p T $= h $.", "")
    args = pair(tmp_path, db, change)
    out = run(capsys, *args, "--review-axiom-prefix", "alt-")["review"][0]
    assert out["comparison"]["caller_deltas"] == 2
    assert out["comparison"]["removed_theorems"] == ["gone"]
    assert [(f["label"], f["code"]) for f in out["findings"]] == [
        ("h", "RV010"),
        ("a", "RV010"),
        ("b", "RV010"),
        ("c", "RV010"),
        ("gone", "RV011"),
    ]
    assert out["findings"][0]["evidence"]["added"] == ["alt-a"]
    allrows = run(
        capsys, *args, "--review-caller-limit", "all", "--review-rule", "RV011"
    )["review"][0]
    assert allrows["findings"][0]["evidence"]["before_caller_count"] == 4
    before = run(capsys, *args, "--review-rule", "RV015")["review"][0]
    assert before["findings"][0]["label"] == "h"
    Path(args[2]).write_text(
        change.replace("2000.)", "2000.) (Revised by B, 3-Feb-2002.)")
    )
    assert not run(capsys, *args, "--review-rule", "RV015")["review"][0]["findings"]


def test_order_and_hypothesis_preferences(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old = """$c T class setvar $. $v A x y $. fA $f class A $. fx $f setvar x $. fy $f setvar y $.
${ $d A x y $. a.1 $e T $. a $a T A $. $}
${ common $e T $. b $a T $. c $a T $. $}
"""
    args = pair(tmp_path, old, old.replace("A x y $. a.1", "y A x $. wrong"))
    out = run(
        capsys,
        *args,
        "--review-rule",
        "RV013",
        "--review-rule",
        "RV014",
        "--review-rule",
        "RV016",
    )["review"][0]
    assert [(f["code"], f["label"]) for f in out["findings"]] == [
        ("RV013", "a"),
        ("RV014", "a"),
        ("RV016", "wrong"),
    ]
    assert not run(capsys, *args)["review"][0]["findings"]


def test_dv_includes_cache_and_baseline_multiplicity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = """$c T $. $v x y z $. a $f T x $. b $f T y $. c $f T z $.
${ $d x y z $. $[ part.mm $] r $a T x y $. $}"""
    for folder in ("old", "new"):
        base = tmp_path / folder
        base.mkdir()
        (base / "root.mm").write_text("$( " + "a " * 9000 + "$)\n" + db)
        (base / "part.mm").write_text("$d y x $.")
    new = tmp_path / "new"
    (new / "part.mm").write_text("\n$d x y $. $d x y $.")
    args = (
        "--review-base",
        str(tmp_path / "old" / "root.mm"),
        str(new / "root.mm"),
        "--review-rule",
        "RV009",
    )
    cached = (*args, "--review-cache", str(tmp_path / "cache"))
    ref = run(capsys, *args)
    assert run(capsys, *cached) == run(capsys, *cached) == ref
    (finding,) = ref["review"][0]["findings"]
    assert (
        finding["label"] == "r"
        and finding["path"].endswith("part.mm")
        and finding["related"]["path"].endswith("root.mm")
    )
    (new / "root.mm").write_text(db.replace("x y z $. $[", "x z $. $["))
    assert not run(capsys, *cached)["review"][0]["findings"]


def test_noisy_header_reflow_and_unavailable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = """$c T $. ax-a $a T $. ax-b $a T $.
${ f $e T $. g $e T $. combine $a T $. $}
goal $p T $= ( ax-a ax-b combine ) AZDC $."""
    args = pair(tmp_path, db, db.replace("AZDC", "AZ\nDC"))
    assert run(capsys, *args)["review"][0]["comparison"]["changed_bodies"] == []
    assert (
        "RV010"
        in run(capsys, "--review-rule", "RV010", args[2])["review"][0]["skipped"]
    )
    assert (
        "RV011"
        in run(capsys, "--review-rule", "RV011", args[2])["review"][0]["skipped"]
    )
    for flags in [
        ("--review-backend", "native"),
        ("--review-rule", "RV002"),
        ("--review-axiom-prefix", ""),
        (args[2],),
    ]:
        assert run(capsys, *args, *flags, rc=1)["diagnostics"]
    assert run(capsys, "--review-base", str(tmp_path), args[2], rc=1)["diagnostics"]
    assert run(capsys, "--review-caller-limit", "all", args[2], rc=1)["diagnostics"]
    assert run(capsys, "--review-axiom-prefix", "other-", args[2], rc=1)["diagnostics"]


def test_sarif_and_console(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    p = Path("test #1.mm")
    p.write_text(
        "$c T $. $v x y $. $d x y $.\n$d y x $. ax-a $a T $. a $p T $= ax-a $."
    )
    assert main(["lint", "--review-rule", "RV009", "--sarif", str(p)]) == 0
    obj = json.loads(capsys.readouterr().out)
    assert obj["version"] == "2.1.0"
    (record,) = obj["runs"][0]["results"]
    assert record["ruleId"] == "RV009" and record["level"] == "note"
    assert (
        record["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
        == "test%20%231.mm"
    )
    assert record["relatedLocations"][0]["physicalLocation"]["region"]["startLine"] == 1
    assert main(["lint", "--review-dv", "missing", "--sarif", str(p)]) == 0
    assert json.loads(capsys.readouterr().out)["runs"][0]["invocations"][0][
        "toolExecutionNotifications"
    ]
    assert main(["lint", "--review-base", str(p), "--review-dv", "a", str(p)]) == 0
    text = capsys.readouterr().out
    assert "Against" in text and "local $d evidence" in text
    p.write_text("a $p T $= ? $.")
    assert main(["lint", "--sarif", str(p)]) == 1
    assert (
        json.loads(capsys.readouterr().out)["runs"][0]["results"][0]["level"] == "error"
    )


def test_axiom_bounds(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    p = tmp_path / "bounds.mm"
    p.write_text("""$c T $. ax-cc $a T $. ax-ac2 $a T $. ax-reg $a T $.
main $p T $= ax-cc $. helper $p T $= ax-ac2 $. alt $p T $= helper $.
""")
    option = "--review-axiom-bound"
    r = run(
        capsys,
        option,
        "alt=@main,-ax-cc,+ax-reg,+ax-ac2",
        option,
        "main=ax-reg",
        str(p),
    )["review"][0]
    good = r["axiom_bounds"]["alt"]
    assert good["allowed"] == ["ax-ac2", "ax-reg"]
    assert good["actual"] == ["ax-ac2"] and good["excess"] == []
    (row,) = r["findings"]
    assert row["code"] == "RV018" and row["label"] == "main"
    assert row["evidence"]["excess"] == ["ax-cc"]
    r = run(capsys, option, "alt=@main", str(p))["review"][0]
    assert r["findings"][0]["evidence"]["via"] == {"ax-ac2": "helper"}
    assert r["findings"][0]["related"]["label"] == "main"
    assert run(capsys, option, "alt=", str(p))["review"][0]["findings"]
    for invalid in [
        "",
        "alt=@main,ax-cc",
        "alt=@main,+ax-cc,-ax-cc",
        "alt=x,,y",
        "alt==ax-cc",
    ]:
        assert run(capsys, option, invalid, str(p), rc=1)["diagnostics"]
    for spec in ["missing=@main", "alt=@missing", "alt=ax-missing", "alt=helper"]:
        result = run(capsys, option, spec, str(p))["review"][0]
        assert (
            result["skipped"]
            and not result["findings"]
            and "axiom_bounds" not in result
        )
    assert run(capsys, option, "main=", option, "main=ax-reg", str(p), rc=1)[
        "diagnostics"
    ]
    assert run(capsys, "--review-rule", "RV018", str(p), rc=1)["diagnostics"]
    assert run(capsys, option, "alt=", "--review-axiom-prefix", "no-", str(p))[
        "review"
    ][0]["skipped"]
    assert run(capsys, option, "alt=", "--review-backend", "native", str(p), rc=1)[
        "diagnostics"
    ]


def test_opt_in_editorial_review(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = """$c T $. ax $a T $. main $p T $= ax $.
$( Alternate proof of ~ main . (Contributed by A, 1-Jan-2001.)
   (Revised by B, 2-Jan-2002.) $) mainALT $p T $= ax $.
$( Alternate version of ~ main . $) otherALT $p T $= ax $.
$( ` https://github.com/metamath/set.mm/issues/12 ` $) math $p T $= ax $."""
    after = (
        db.replace(
            "Alternate proof of ~ main",
            "See https://github.com/metamath/set.mm/issues/123 .",
        )
        .replace("Contributed", "Proof shortened")
        .replace("Revised", "Contributed")
    )
    pair_args = pair(tmp_path, db, after)
    rules = (
        "--review-rule",
        "RV019",
        "--review-rule",
        "RV020",
        "--review-rule",
        "RV021",
    )
    hits = run(capsys, *rules, *pair_args)["review"][0]["findings"]
    hits.sort(key=lambda row: row["code"])
    assert [(h["code"], h["label"]) for h in hits] == [
        ("RV019", "mainALT"),
        ("RV020", "mainALT"),
        ("RV021", "mainALT"),
    ]
    assert hits[0]["related"]["label"] == "main"
    assert hits[-1]["evidence"]["url"].endswith("/123")
    assert not run(capsys, *rules, pair_args[1])["review"][0]["findings"]
    assert not run(capsys, *rules, *pair(tmp_path, after, "\n" + after))["review"][0][
        "findings"
    ]


def test_reused_line_does_not_reintroduce_old_order_findings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # set.mm #5601 added two groups to a line that had two old style issues.
    db = """$c class setvar $. $v r x y R S P $.
vr $f setvar r $. vx $f setvar x $. vy $f setvar y $.
cR $f class R $. cS $f class S $. cP $f class P $.
${ $d r x y R $. $d r x y S $.
ply1val $a class P $. $}"""
    args = pair(tmp_path, db, db.replace("y S $.", "y S $. $d P x y $. $d S x y $."))
    rules = ("--review-rule", "RV009", "--review-rule", "RV013")
    assert [
        r["code"] for r in run(capsys, *rules, args[1])["review"][0]["findings"]
    ] == ["RV013", "RV013"]
    (new,) = run(capsys, *rules, *args)["review"][0]["findings"]
    assert new["code"] == "RV009" and new["evidence"]["variables"] == ["S", "x", "y"]
