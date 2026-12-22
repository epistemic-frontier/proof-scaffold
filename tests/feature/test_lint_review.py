from __future__ import annotations

import json
from pathlib import Path

import pytest

from skfd.cli import main


@pytest.fixture(autouse=True)
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SKFD_PATH", raising=False)


def test_advisory_only_stable_and_read_only(capsys: pytest.CaptureFixture[str]) -> None:
    path = Path("proof.mm")
    data = b"$c T $.\nax $a T $.\n$( Use ~ ax . $) a $p T $= ax $.\n$( Other proof. $) b $p T $= ( ax ) A $.\n"
    path.write_bytes(data)
    assert main(["lint", "proof.mm", "--json"]) == 0
    base = capsys.readouterr().out
    assert json.loads(base) == {
        "ok": True,
        "files": 1,
        "changed": [],
        "diagnostics": [],
    }
    cmd = ["lint", "proof.mm", "--review"]
    assert main([*cmd, "--json"]) == 0
    result = capsys.readouterr()
    assert not result.err
    record = json.loads(result.out)
    (report,) = record.pop("review")
    assert record == json.loads(base)
    assert report["theorems"] == 2
    assert report["axiomatic_statements"] == [
        {"label": "ax", "line": 2, "path": str(path.resolve())}
    ]
    missing, match = report["findings"]
    assert (missing["code"], missing["label"], missing["line"]) == ("RV001", "ax", 2)
    assert (match["code"], match["label"], match["line"]) == ("RV004", "b", 4)
    assert match["related"] == {"label": "a", "path": str(path.resolve()), "line": 3}
    assert main([*cmd, "--json"]) == 0
    assert capsys.readouterr() == result
    assert main(cmd) == 0
    text = capsys.readouterr().out
    assert "$a ax" in text and "RV004 b" in text and "verify" in text
    assert path.read_bytes() == data
    assert main(["verify", str(path), "--level", "1"]) == 0


def test_description_boundaries_and_forward_links(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Path("pyproject.toml").write_text('[tool.skfd]\nentry="main.mm"\n')
    Path("main.mm").write_text(
        "$c T $.\n$( Header $) $[ sub.mm $] $[ sub.mm $]\n"
        "$( Final ~ a . $) end $a T $.\n"
    )
    Path("ignored.mm").write_text("broken")
    Path("sub.mm").write_text(
        "$( Older ~ bad $) $( Later ~ end . ~~ no ` ~ fake `` T ` . "
        "~ https://example.org/demo . $) a $a T $.\n"
        "$( Multiline\n~ absent and\n` T $) b $p T $= a $( ~ ignored ` $) $.\n"
        "c $( Not a leading comment. $) $a T $.\n"
        "$( $j usage 'b' avoids 'no' ; $) d $a T $.\n"
        "$( $t ` ~ fake $) e $a T $.\n"
        "$( #### Chapter $) f $a T $.\n"
        "$( Empty link ~ $) g $a T $.\n"
        "$( $) h $a T $.\n"
    )
    assert main(["lint", "--review", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["files"] == 2
    findings = data["review"][0]["findings"]
    assert all(f["path"] == str(Path("sub.mm").resolve()) for f in findings)
    assert [(f["code"], f["label"], f["line"]) for f in findings] == [
        ("RV003", "b", 3),
        ("RV002", "b", 4),
        ("RV001", "c", 5),
        ("RV001", "d", 6),
        ("RV001", "e", 7),
        ("RV001", "f", 8),
        ("RV003", "g", 9),
        ("RV001", "h", 10),
    ]
    assert "absent" in findings[0]["message"]


def test_frames_keep_order_types_and_mandatory_disjointness(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Path("frame.mm").write_text(
        """$c T U $. $v x y z $.
${ fx $f T x $. fy $f T y $. fz $f T z $.
   h $e T y $. k $e T x $.
   ${ $d x y $. first $p T x $= k $. $}
   plain $p T x $= k $.
   ${ $d z y x $. same $p T x $= k $. $}
$}
${ gx $f T x $. gy $f T y $.
   i $e T x $. j $e T y $. reordered $p T x $= i $.
$}
${ gy2 $f T y $. gx2 $f T x $.
   j2 $e T y $. i2 $e T x $. reversed $p T x $= i2 $.
$}
${ fx2 $f U x $. fy2 $f T y $.
   j3 $e T y $. i3 $e T x $. typed $p T x $= i3 $.
$}
${ a $f T x $. b $f T y $.
   q $e T y $. r $e T x $. renamed $p T x $= r $.
$}
"""
    )
    assert main(["lint", "--review", "frame.mm", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)["review"][0]
    assert [
        (f["label"], f["related"]["label"])
        for f in report["findings"]
        if f["code"] == "RV004"
    ] == [("same", "first"), ("renamed", "plain")]


def test_installed_import_and_foundation_frame(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Path("f.mm").write_text(
        "$c T $. $v x $. fx $f T x $. ax $a T x $. prev $p T x $= fx ax $."
    )
    assert main(["install", "f.mm", "--foundation"]) == 0
    digest = json.loads(capsys.readouterr().out)["sha256"]
    Path("u.mm").write_text("$( See ~ prev . $) result $p T x $= fx prev $.")
    assert main(["install", "u.mm", "--require", "f"]) == 0
    capsys.readouterr()
    assert main(["lint", "--review", "--json", "u"]) == 0
    report = json.loads(capsys.readouterr().out)["review"][0]
    assert report["imports"] == {"f": digest}
    assert report["compared_imports"] == ["f"]
    assert not report["axiomatic_statements"]
    (finding,) = report["findings"]
    assert finding["code"] == "RV004" and finding["related"]["label"] == "prev"
    Path("other.mm").write_text("$( See ~ result . $) ok $p T $= result $.")
    assert main(["lint", "--review", "--json", "other.mm", "--require", "u"]) == 0
    report = json.loads(capsys.readouterr().out)["review"][0]
    assert not report["compared_imports"] and not report["findings"]


def test_no_execution_or_speculative_python_links(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Path("builder.py").write_text("raise RuntimeError('do not run')\n")
    assert main(["install", "builder.py"]) == 0
    capsys.readouterr()
    Path("x.mm").write_text("$( See ~ maybe . ` $) x $p T $= maybe $.")
    cmd = ["lint", "--review", "x.mm", "--require", "builder"]
    assert main([*cmd, "--json"]) == 0
    report = json.loads(capsys.readouterr().out)["review"][0]
    assert list(report["skipped"]) == ["RV003", "RV004"]
    assert [f["code"] for f in report["findings"]] == ["RV002"]
    assert main(cmd) == 0
    assert "Skipped" in capsys.readouterr().out
    assert main(["lint", "--review", "builder.py"]) == 0
    assert "no Metamath" in capsys.readouterr().out


@pytest.mark.parametrize(
    "source",
    [
        "a $p T $= ? $.",
        "$( ~ nowhere $) a $a T $. ${",
        "a $a T $. $( unclosed",
        "$} a $a T $.",
        "f $f T $.",
        "$[ missing.mm $]",
        "a $p T $= missing $.",
    ],
)
def test_no_partial_report_on_lint_failure(
    capsys: pytest.CaptureFixture[str],
    source: str,
) -> None:
    Path("bad.mm").write_text(source)
    assert main(["lint", "--json", "bad.mm"]) == 1
    baseline = json.loads(capsys.readouterr().out)
    assert main(["lint", "--json", "--review", "bad.mm"]) == 1
    record = json.loads(capsys.readouterr().out)
    assert record.pop("review") == []
    assert record == baseline


def test_mpe_links_exclude_pages_and_hypotheses(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Path("base.mm").write_text("$c T $. $v x $. fx $f T x $. a $a T x $.")
    assert main(["install", "base.mm", "--foundation"]) == 0
    capsys.readouterr()
    Path("app.mm").write_text(
        "${ h $e T x $.\n"
        "$( ~ mmdeduction.html ~ mmnotes.txt ~ http://example.org ~a\n"
        "   ~ fx ~ h ~no-such ~~literal ` ~ not-a-link ` $)\n"
        "b $p T x $= h $. $}\n"
    )
    assert main(["lint", "app.mm", "--require", "base", "--review", "--json"]) == 0
    findings = json.loads(capsys.readouterr().out)["review"][0]["findings"]
    assert [(f["line"], f["code"], f["message"].split()[-1]) for f in findings] == [
        (3, "RV003", "fx"),
        (3, "RV003", "h"),
        (3, "RV003", "no-such"),
    ]


def test_text_is_bounded_json_is_complete_and_entries_are_isolated(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name in ("left", "right"):
        Path(f"{name}.mm").write_text(
            "$c T $.\n"
            + "".join(f"a{i} $a T $.\n" for i in range(6))
            + f"$( Theorem. $) {name} $p T $= a1 $.\n"
        )
    cmd = ["lint", "--review", "left.mm", "right.mm"]
    assert main(cmd) == 0
    text = capsys.readouterr().out
    assert text.count("RV001 (6)") == 2 and "a5" not in text and "--json" in text
    assert main([*cmd, "--json"]) == 0
    reports = json.loads(capsys.readouterr().out)["review"]
    assert len(reports) == 2
    for report in reports:
        assert len(report["axiomatic_statements"]) == 6
        assert [f["label"] for f in report["findings"]] == [f"a{i}" for i in range(6)]


def test_clean_review_does_not_verify_a_proof(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Path("bad-proof.mm").write_text(
        "$c T U $. $( A. $) ax $a T $. $( B. $) bad $p U $= ax $."
    )
    assert main(["lint", "--review", "--json", "bad-proof.mm"]) == 0
    assert json.loads(capsys.readouterr().out)["review"][0]["findings"] == []
    assert main(["verify", "bad-proof.mm", "--level", "1"]) != 0
