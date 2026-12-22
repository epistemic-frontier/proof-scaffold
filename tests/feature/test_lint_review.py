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
    assert list(report["skipped"]) == ["RV003", "RV004", "RV005", "RV006", "RV007"]
    assert main([*cmd, "--review-target", "x", "--json"]) == 0
    unavailable = json.loads(capsys.readouterr().out)["review"][0]
    assert unavailable["usage"] is None
    assert unavailable["skipped"]["RV008"] == "Python exports unknown"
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


_GRAPH = """$c T $. $v x $. fx $f T x $.
seed $a T x $. stray $a T x $.
${ one $e T x $. two $e T x $. join $a T x $. $}
start $p T x $= ( seed stray join ) AABZED $.
left $p T x $= fx fx start fx start join $.
right $p T x $= ( start ) AB $.
${ h $e T x $. extra $p T x $= ( stray seed ) AD $. $}
leaf $p T x $= fx stray $.
"""


def test_closures_count_calls_not_header_entries_or_saved_results(
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = Path("graph.mm")
    path.write_text(_GRAPH)
    assert main(["verify", str(path), "--level", "1"]) == 0
    capsys.readouterr()
    assert main(["lint", "--review", "--json", str(path)]) == 0
    plain = json.loads(capsys.readouterr().out)["review"][0]
    assert plain["usage"] is None
    assert not any(f["code"] == "RV008" for f in plain["findings"])
    cmd = ["lint", "graph.mm", "--review-target", "left", "--review-target", "right"]
    assert main([*cmd, "--review-target", "left", "--json"]) == 0
    raw = capsys.readouterr().out
    assert main([*cmd, "--json"]) == 0
    assert capsys.readouterr().out == raw
    report = json.loads(raw)["review"][0]
    assert report["usage"]["targets"] == [
        {"label": "left", "theorems": 2, "axiomatic_statements": 2, "additional": 4},
        {"label": "right", "theorems": 2, "axiomatic_statements": 2, "additional": 1},
    ]
    assert report["usage"]["callers"] == {
        "seed": {"start": 1, "extra": 1},
        "stray": {"leaf": 1},
        "join": {"start": 1, "left": 1},
        "start": {"left": 2, "right": 1},
        "left": {},
        "right": {},
        "leaf": {},
        "extra": {},
    }
    outside = [f for f in report["findings"] if f["code"] == "RV008"]
    assert [f["label"] for f in outside] == ["stray", "extra", "leaf"]
    assert outside[0]["related"]["label"] == "leaf"
    assert main(cmd) == 0
    assert "reach 5 of 8" in capsys.readouterr().out
    assert main([*cmd, "--review-target", "leaf", "--json"]) == 0
    more = json.loads(capsys.readouterr().out)["review"][0]
    assert [f["label"] for f in more["findings"] if f["code"] == "RV008"] == ["extra"]
    assert path.read_text() == _GRAPH


@pytest.mark.parametrize("label", ["absent", "seed", "fx"])
def test_bad_target_never_reports_a_partial_complement(
    capsys: pytest.CaptureFixture[str], label: str
) -> None:
    Path("x.mm").write_text(_GRAPH)
    assert (
        main(
            [
                "lint",
                "--review-target",
                "left",
                "--review-target",
                label,
                "x.mm",
                "--json",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)["review"][0]
    assert label in report["skipped"]["RV008"] and report["usage"] is None
    assert not any(f["code"] == "RV008" for f in report["findings"])


def test_out_of_range_reference_preserves_ordinary_lint_result(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Path("x.mm").write_text("$c T $. a $a T $. b $p T $= ( a ) B $.")
    assert main(["lint", "--json", "x.mm"]) == 0
    baseline = json.loads(capsys.readouterr().out)
    assert main(["lint", "--review-target", "b", "--json", "x.mm"]) == 0
    actual = json.loads(capsys.readouterr().out)
    (report,) = actual.pop("review")
    assert actual == baseline
    assert set(report["skipped"]) == {"RV005", "RV006", "RV008"}
    assert report["usage"] is None
    assert "unknown compressed proof reference" in report["skipped"]["RV008"]


_GROUPED = r"""$c |- ( ) -> /\ P A B C D $.
prem $a |- ( P -> A ) $.
${ h $e |- ( P -> A ) $.
  law $a |- ( P -> ( ( A /\ B ) -> ( C -> D ) ) ) $.
  step $p |- ( P -> ( ( A /\ B ) -> ( C -> D ) ) ) $= h law $.
$}
${ j $e |- ( P -> ( ( A /\ B ) -> ( C -> D ) ) ) $.
   k $e |- ( P -> ( ( A /\ B ) -> ( C -> D ) ) ) $.
   pair $a |- D $.
$}
result $p |- D $= ( prem step pair ) ABABC $.
unrelated $p |- ( P -> A ) $= ( prem step ) A $.
"""


def test_grouped_helper_asks_only_with_one_actual_caller(
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = Path("x.mm")
    path.write_text(_GROUPED)
    assert main(["verify", str(path), "--level", "1"]) == 0
    capsys.readouterr()
    cmd = ["lint", "--review", "--json", "x.mm"]
    assert main(cmd) == 0
    report = json.loads(capsys.readouterr().out)["review"][0]
    (notice,) = (f for f in report["findings"] if f["code"] == "RV005")
    assert notice["label"] == "step" and notice["related"]["label"] == "result"
    assert "2 calls" in notice["message"] and "$e" in notice["message"]
    for source in (
        _GROUPED + "other $p |- D $= prem step prem step pair $.",
        _GROUPED.split("result $p")[0],
        _GROUPED.replace("P -> A", "D -> A"),
        _GROUPED.replace(r"( A /\ B ) -> ( C -> D )", r"A -> ( ( B /\ C ) -> D )"),
        _GROUPED.replace(r"( ( A /\ B ) -> ( C -> D ) )", "D")
        .replace("prem $a", "pb $a |- ( P -> B ) $. pc $a |- ( P -> C ) $. prem $a")
        .replace("h $e", "s $e |- ( P -> B ) $. t $e |- ( P -> C ) $. h $e")
        .replace("h law", "s t h law")
        .replace("prem step pair ) ABABC", "pb pc prem step pair ) ABCDABCDE"),
    ):
        path.write_text(source)
        assert main(["verify", str(path), "--level", "1"]) == 0
        capsys.readouterr()
        assert main(cmd) == 0
        negative = json.loads(capsys.readouterr().out)["review"][0]
        assert not negative["skipped"]
        assert not any(f["code"] == "RV005" for f in negative["findings"])


def test_box_evidence_for_labels_and_literal_constants(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Path("main.mm").write_text(
        "$c T $. $( #*#* Mathbox for Ada One #*#* $) $[ first.mm $]\n"
        "$( #*#* Mathbox for Bob Two #*#* $) $( Documentation. $) $[ second.mm $]\n"
        "$( (End of Bob Two's mathbox.) $) unmarked $p T $= ax $.\n"
    )
    Path("first.mm").write_text(
        "$c K $. ax $a T $. unused $a T $. local $p T $= ax $.\n"
    )
    Path("second.mm").write_text(
        "$( ~ unused . $) use $p T $= ( ax unused ) A $.\n"
        "other $a T K $.\n${ h $e T K $.\ncopy $p T K $= h $. $}\n"
        "again $p T $= $( #*#* Mathbox for Ada One #*#* $) local $.\n"
        "$( Mathbox for Ada One $) same $p T $= use $.\n"
    )
    assert main(["verify", "main.mm", "--level", "1"]) == 0
    capsys.readouterr()
    assert main(["lint", "--review", "--json", "main.mm"]) == 0
    report = json.loads(capsys.readouterr().out)["review"][0]
    matches = {
        f["label"]: f["message"] for f in report["findings"] if f["code"] == "RV004"
    }
    assert "Ada One's mathbox" in matches["same"] and "would cross" in matches["same"]
    assert "would cross" not in matches["unmarked"]
    cases = [f for f in report["findings"] if f["code"] in ("RV006", "RV007")]
    assert [(f["label"], f["code"], f["related"]["label"]) for f in cases] == [
        ("use", "RV006", "ax"),
        ("other", "RV007", "K"),
        ("h", "RV007", "K"),
        ("copy", "RV007", "K"),
        ("again", "RV006", "local"),
    ]
    for f in cases:
        assert f["path"].endswith("second.mm")
        assert f["related"]["path"].endswith("first.mm")
        assert "Ada One" in f["message"] and "Bob Two" in f["message"]


def test_box_foundation_qualified_names_and_local_graph(
    capsys: pytest.CaptureFixture[str],
) -> None:
    Path("f.mm").write_text(
        "$c T $. $v x $. fx $f T x $.\n"
        "$( #*#* Mathbox for Ada #*#* $) $c K $. seed $a T x $. other $a T x $.\n"
    )
    assert main(["install", "f.mm", "--foundation"]) == 0
    capsys.readouterr()
    Path("g.mm").write_text(
        "$( #*#* Mathbox for Ada #*#* $) same $p T x $= fx seed $.\n"
        "$( #*#* Mathbox for Bob #*#* $) $( A. $) local $a T K $.\n"
        "diff $p T x $= ( other f::seed ) AC $.\n"
        "goal $p T x $= fx diff $.\n"
    )
    assert (
        main(["lint", "g.mm", "--require", "f", "--review-target", "goal", "--json"])
        == 0
    )
    report = json.loads(capsys.readouterr().out)["review"][0]
    pairs = [
        (f["label"], f["related"]["label"])
        for f in report["findings"]
        if f["code"] in ("RV006", "RV007")
    ]
    assert pairs == [("local", "K"), ("diff", "seed")]
    assert report["usage"]["callers"] == {
        "same": {},
        "local": {},
        "diff": {"goal": 1},
        "goal": {},
    }
    assert report["usage"]["targets"][0]["additional"] == 2
