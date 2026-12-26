"""Patch review must match a semantic before/after review, including unchanged callers."""

from __future__ import annotations

import difflib
import io
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from skfd.cli import main

DB = """$c T $.
$( Good. $) good $a T $.
$( Other. $) bad $a T $.
$( Old ~ missing $) legacy $p T $= bad $.
$( $j usage 'legacy' avoids 'bad'; $)
$( One. $) leaf $p T $= ( good bad ) A $.
$( Two. $) caller $p T $= leaf $.
$( $j usage 'caller' avoids 'bad'; $)
"""
AFTER = "\n" + DB.replace(") A $.", ") B $.").replace(
    "Old ~ missing", "Revised ~ missing ~ newer"
)


def diff(old: str, new: str, name: str = "db.mm", n: int = 3) -> str:
    return "".join(
        difflib.unified_diff(
            old.splitlines(True), new.splitlines(True), "a/" + name, "b/" + name, n=n
        )
    )


def run(capsys: pytest.CaptureFixture[str], *args: str, rc: int = 0) -> dict[str, Any]:
    capsys.readouterr()
    assert main(["lint", "--json", *args]) == rc
    data: dict[str, Any] = json.loads(capsys.readouterr().out)
    assert data["ok"] == (rc == 0)
    return data


def test_patch_and_file_delta(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    db = tmp_path / "db.mm"
    db.write_text(DB)
    Path("head.mm").write_text(AFTER)
    patch = diff(DB, AFTER)
    Path("pr.diff").write_text(patch)
    for args in [
        ("--review-patch", "pr.diff"),
        ("--review-delta", "db.mm", "head.mm"),
        ("--review-patch", "-", "db.mm"),
    ]:
        monkeypatch.setattr(sys, "stdin", io.StringIO(patch))
        r = run(capsys, *args)["review"][0]
        assert [(f["code"], f["label"]) for f in r["findings"]] == [
            ("RV003", "legacy"),
            ("RV026", "caller"),
        ]
        assert r["findings"][0]["message"].endswith("~ newer")
        assert r["findings"][1]["evidence"]["path"] == ["caller", "leaf", "bad"]
        change = r["findings"][1]["evidence"]["first_change"]
        assert change["kind"] == "new-call" and change["callee"] == "bad"
        assert change["site"]["label"] == "leaf" and change["site"]["line"] == 7
        assert r["usage_checks"]["violations"] == 1
        assert not r.get("axiomatic_statements") and not r["skipped"]
    assert db.read_text() == DB
    db.write_text(AFTER)
    r = run(capsys, "--review-patch", "pr.diff", "--patch-head", "--review-advice")[
        "review"
    ][0]
    assert [c["target"] for c in r["advice"]["conflicts"]] == ["caller"]
    # Existing lemmas remain valid proof inputs, never new repair targets.
    assert all(row["site"] != "legacy" for row in r["advice"]["rejected"])
    assert db.read_text() == AFTER


def test_only_new_issues_or_ci_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before, after = tmp_path / "old.mm", tmp_path / "new.mm"
    before.write_text(DB)
    args = "--review-delta", str(before), str(after), "--fail-on-new"
    for text in [
        DB,
        "\n" + DB,
        DB.replace("Old", "Reworded"),
        DB.replace("legacy $p T $= bad", "legacy $p T $= good"),
    ]:
        after.write_text(text)
        r = run(capsys, *args, "--review-advice")["review"][0]
        assert not r["findings"] and not r["advice"]["conflicts"]
    after.write_text(AFTER)
    assert run(capsys, *args, rc=1)["review"][0]["findings"]
    assert main(["lint", "--sarif", *args]) == 1
    results = json.loads(capsys.readouterr().out)["runs"][0]["results"]
    assert [r["ruleId"] for r in results] == ["RV003", "RV026"]
    assert all(r["baselineState"] == "new" for r in results)
    assert results[1]["properties"]["firstChange"]["site"]["label"] == "leaf"


def test_only_copies_added_or_made_invalid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a, b = tmp_path / "old.mm", tmp_path / "new.mm"
    base = """$c T $.
gone $a T $.
$( See ~ gone ~ absent $) here $a T $.
"""
    a.write_text(base)
    b.write_text(
        base.replace("gone $a T $.", "").replace("~ absent", "~ absent ~ absent")
    )
    r = run(capsys, "--review-rule", "RV003", "--review-delta", str(a), str(b))[
        "review"
    ][0]
    assert [f["message"].split()[-1] for f in r["findings"]] == ["gone", "absent"]


def test_unchanged_incomplete_directive_and_changed_witness(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a, b = tmp_path / "before.mm", tmp_path / "after.mm"
    start = DB + "$( $j usage 'caller' avoids 'unknown'; $)\n"
    a.write_text(start)
    b.write_text(
        "\n"
        + start.replace(
            "legacy $p T $= bad $.",
            "middle $p T $= bad $.\n$( Old ~ missing $) legacy $p T $= middle $.",
        )
    )
    r = run(
        capsys,
        "--review-delta",
        str(a),
        str(b),
        "--review-rule",
        "RV026",
        "--review-advice",
        "--fail-on-new",
    )["review"][0]
    assert not r["findings"] and not r["skipped"] and not r["advice"]["conflicts"]
    b.write_text(start.replace("'unknown'", "'otherMissing'"))
    r = run(capsys, "--review-delta", str(a), str(b), "--fail-on-new", rc=1)["review"][
        0
    ]
    assert r["usage_checks"]["new_incomplete"] == 1
    assert [f["code"] for f in r["findings"]] == ["RV025"]


def test_delta_members(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a, b = tmp_path / "before.mm", tmp_path / "after.mm"
    start = """$c T $. $v x y z $. vx $f T x $. vy $f T y $. vz $f T z $.
ax-a $a T $. ax-b $a T $. ax-c $a T $.
${ e1 $e T $. e2 $e T $. join $a T $. $}
$d x y $.
main $p T $= ax-a ax-b join $.
"""
    a.write_text(start)
    b.write_text(
        start.replace("$d x y $.", "$d x z $.").replace(
            "ax-a ax-b join", "ax-a ax-c join"
        )
    )
    r = run(
        capsys,
        "--review-delta",
        str(a),
        str(b),
        "--review-dv",
        "main",
        "--review-axiom-bound",
        "main=",
    )["review"][0]
    d = {
        f["code"]: f["evidence"]
        for f in r["findings"]
        if f["code"] in {"RV017", "RV018"}
    }
    assert d["RV017"]["unused"] == [["x", "z"]]
    assert d["RV018"] == {"excess": ["ax-c"], "via": {"ax-c": "ax-c"}}
    assert "dv_usage" not in r and "axiom_bounds" not in r


def test_validated_patch_in_include_and_cache(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    main_file = Path("main.mm")
    inc = Path("book/lemmas.mm")
    inc.parent.mkdir()
    start, rest = DB.split("$( Two. $)")
    main_file.write_text("$[ book/lemmas.mm $]\n$( Two. $)" + rest)
    inc.write_text(start)
    Path("test.patch").write_text(
        diff(start, start.replace(") A $.", ") B $."), inc.as_posix(), 0)
    )
    args = "--review-patch", "test.patch", "main.mm"
    result = run(capsys, *args)["review"][0]
    assert [r["code"] for r in result["findings"]] == ["RV026"]
    (r,) = result["findings"]
    assert r["path"] == str(main_file.resolve()) and r["line"] == 3
    assert r["evidence"]["path_sites"][1]["path"] == str(inc.resolve())
    for _ in range(2):
        assert run(capsys, *args, "--review-cache", "cache")["review"][0] == result
    assert inc.read_text() == start
    assert main(["lint", *args, "--sarif"]) == 0
    log = json.loads(capsys.readouterr().out)
    assert "skfd-review-" not in json.dumps(log)
    assert "book/lemmas.mm" in json.dumps(log)


def test_hunk_and_file_lifecycle(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    f = Path("add file.mm")
    content = "$c T $.\nnew $a T $.\n"
    patch = Path("added.diff")
    patch.write_text(
        diff("", content, f.name).replace("--- a/add file.mm", "--- /dev/null")
    )
    r = run(capsys, "--review-patch", str(patch))["review"][0]
    assert [(i["code"], i["label"]) for i in r["findings"]] == [("RV001", "new")]
    assert not f.exists()
    f.write_text(content)
    r2 = run(capsys, "--review-patch", str(patch), "--patch-head")["review"][0]
    assert r2["findings"] == r["findings"]
    patch.write_text(
        diff(content, "", f.name).replace("+++ b/add file.mm", "+++ /dev/null")
    )
    assert not run(capsys, "--review-patch", str(patch))["review"][0]["findings"]
    assert f.read_text() == content


def test_multi_file_no_newline_and_changes_table(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("more.mm").write_text("$c T $.")
    no_newline = "--- a/more.mm\n+++ b/more.mm\n@@ -1 +1 @@\n-$c T $.\n\\ No newline at end of file\n+$c T $. another $a T $.\n\\ No newline at end of file\n"
    db = "$c T $.\n$( Old. $) gone $a T $.\n"
    Path("set.mm").write_text(db)
    Path("changes-set.txt").write_text("DONE:\n")
    part = diff(db, db.replace("gone", "replaced"), "set.mm")
    Path("pr.patch").write_text(no_newline + part + diff("x\n", "y\n", "README.md"))
    r = run(capsys, "--review-patch", "pr.patch")["review"]
    assert [[f["code"] for f in entry["findings"]] for entry in r] == [
        ["RV001"],
        ["RV029"],
    ]
    assert r[0]["comparison"]["ignored_files"] == ["README.md"]
    changes = diff("DONE:\n", "DONE:\n1-Feb-2026 gone replaced\n", "changes-set.txt")
    Path("pr.patch").write_text(part + changes)
    r = run(capsys, "--review-patch", "pr.patch")["review"]
    assert not r[0]["findings"] and r[0]["comparison"]["changes"]["added_rows"] == 1
    r = run(capsys, "--review-patch", "pr.patch", "--review-rule", "RV001")["review"]
    assert not r[0]["findings"]
    assert Path("changes-set.txt").read_text() == "DONE:\n"


@pytest.mark.parametrize(
    "broken",
    [
        "old-context",
        "bad-index",
        "git-paths",
        "no-eol",
        "range",
        "short",
        "outside",
        "absolute",
        "symlink",
        "rename",
        "duplicate",
        "binary",
        "bad-encoding",
    ],
)
def test_fail_closed(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    broken: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("db.mm").write_text(DB)
    patch = diff(DB, AFTER)
    if broken == "old-context":
        patch = patch.replace("Good.", "Bad.")
    if broken == "bad-index":
        patch = "diff --git a/db.mm b/db.mm\nindex ddddddd..fffffff 100644\n" + patch
    if broken == "git-paths":
        patch = "diff --git a/other.mm b/other.mm\n" + patch
    if broken == "no-eol":
        patch = patch.replace("+\n", "+\n\\ No newline at end of file\n", 1)
    if broken == "range":
        patch = patch.replace("@@ -1,", "@@ -2,")
    if broken == "short":
        patch = patch[: patch.rstrip().rindex("\n") + 1]
    if broken == "outside":
        patch = patch.replace("db.mm", "../db.mm")
    if broken == "absolute":
        patch = patch.replace("a/db.mm", "/db.mm")
    if broken == "symlink":
        Path("link.mm").symlink_to("db.mm")
        patch = patch.replace("db.mm", "link.mm")
    if broken == "rename":
        patch = patch.replace("b/db.mm", "b/other.mm")
    if broken == "duplicate":
        patch += patch
    if broken == "binary":
        patch = "diff --git a/db.mm b/db.mm\nGIT binary patch\n"
    Path("bad.patch").write_bytes(
        patch.encode() if broken != "bad-encoding" else b"--- a/\xff\n+++ b/\xff\n"
    )
    result = run(capsys, "--review-patch", "bad.patch", rc=1)
    assert not result["review"] and result["diagnostics"][0]["code"] == "SK001"
    assert Path("db.mm").read_text() == DB


def test_invalid_head_has_real_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("db.mm").write_text(DB)
    Path("bad.diff").write_text(
        diff(DB, DB.replace("caller $p T $= leaf", "caller $p T $= unknown"))
    )
    result = run(capsys, "--review-patch", "bad.diff", rc=1)
    (d,) = result["diagnostics"]
    assert d["code"] == "MM005" and d["path"] == str(Path("db.mm").resolve())
    assert not result["review"]


def test_empty_and_unrelated_patch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    patch = tmp_path / "pr.diff"
    for content in ("", diff("before\n", "after\n", "README.md")):
        patch.write_text(content)
        result = run(capsys, "--review-patch", str(patch), "--fail-on-new")
        assert result["review"] == [] and result["files"] == 0


def test_new_obligation_without_proof_change(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a, b = tmp_path / "base.mm", tmp_path / "head.mm"
    a.write_text(DB.replace("$( $j usage 'legacy' avoids 'bad'; $)", ""))
    b.write_text(DB)
    r = run(capsys, "--review-delta", str(a), str(b))["review"][0]
    (f,) = r["findings"]
    assert f["label"] == "legacy" and f["code"] == "RV026"
    assert f["evidence"]["first_change"]["kind"] == "new-obligation"


def test_partial_guard_edits_only_report_added_members(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a, b = tmp_path / "base.mm", tmp_path / "head.mm"
    args = "--review-delta", str(a), str(b), "--fail-on-new"

    def db(members: str) -> str:
        return DB.replace("'caller' avoids 'bad'", f"'caller' avoids {members}")

    a.write_text(db("'bad' 'bad' 'stale' 'unknown'"))
    b.write_text(db("'bad' 'bad' 'unknown'"))
    r = run(capsys, *args)["review"][0]
    assert not r["findings"] and not r["skipped"]
    b.write_text(db("'bad' 'bad' 'unknown' 'new' 'new'"))
    r = run(capsys, *args, rc=1)["review"][0]
    assert [(f["code"], f["evidence"]) for f in r["findings"]] == [
        ("RV024", {"duplicates": ["new"]}),
        ("RV025", {"unknown": ["new"]}),
    ]
    assert r["usage_checks"]["new_incomplete"] == 1


def test_invalid_base_blocks_delta(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a, b = tmp_path / "base.mm", tmp_path / "head.mm"
    a.write_text(DB.replace("= leaf", "= undefined"))
    b.write_text(DB)
    result = run(capsys, "--review-delta", str(a), str(b), rc=1)
    assert "baseline" in result["diagnostics"][0]["message"]
    assert not result["review"]


def test_api_uses_same_delta_defaults(tmp_path: Path) -> None:
    from skfd.analysis import analyze
    from skfd.lint import plan

    a, b = tmp_path / "base.mm", tmp_path / "head.mm"
    a.write_text(DB)
    b.write_text(AFTER)
    checks = plan(delta=True)
    base = analyze(a, requested=checks.requires)
    head = analyze(b, requested=checks.requires)
    with pytest.raises(ValueError, match="baseline"):
        checks.run(head)
    report = checks.run(head, base=base)
    assert not report.skipped and report.delta
    assert [(f.code, f.label) for f in report.findings] == [
        ("RV003", "legacy"),
        ("RV026", "caller"),
    ]
