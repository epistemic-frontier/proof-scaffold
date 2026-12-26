"""Source-preserving, opt-in advice. Small anonymous databases stand in for set.mm."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from skfd.analysis import Fact, analyze
from skfd.analysis.advice import Advice, advise
from skfd.cli import main

DIAMOND = """$c T $.
clean $a T $. banned $a T $. outside $a T $.
${
  left $e T $. right $e T $. join $a T $.
$}
core $p T $= clean banned join $.
consumer $p T $= core $.
$( $j usage 'consumer' avoids 'banned'; $)
fork $p T $= core banned join $.
$( $j usage 'fork' avoids 'banned' 'outside'; $)
"""
# Only the donor has 'shortcut'. A typed renaming y/x, x/y supplies an extra
# premise in the receiving database. The donor saves, then reuses that result.
TARGET = """$c wff |- F P Q B $.
$v x y $. fx $f wff x $. fy $f wff y $.
${ $d x y $. free $a |- F x y $. $}
${ need $e |- F y x $. make $a |- P x y $. $}
${ p1 $e |- P x y $. p2 $e |- P x y $. build $a |- Q x y $. $}
bad $a |- B $.
${ q1 $e |- Q x y $. b1 $e |- B $. old $a |- Q x y $. $}
${ $d x y $.
core $p |- Q x y $= fx fy fx fy fx fy fy fx free make fx fy fy fx free make build bad old $.
first $p |- Q x y $= fx fy core $.
$( $j usage 'first' avoids 'bad'; $)
second $p |- Q x y $= fx fy first $.
$( $j usage 'second' avoids 'bad'; $)
$}
"""
DONOR = """$c wff |- F P Q $.
$v x y $. a $f wff x $. b $f wff y $.
shortcut $a |- P x y $.
${ l $e |- P x y $. r $e |- P x y $. build $a |- Q x y $. $}
core $p |- Q x y $= ( shortcut build ) ABABCZED $.
"""


def advice(path: Path, donor: Path | None = None) -> Advice:
    return advise(
        analyze(path, requested={Fact.CALLS, Fact.DIRECTIVES, Fact.DESCRIPTIONS}), donor
    )


def test_all_paths_and_earlier_only(tmp_path: Path) -> None:
    source = tmp_path / "tiny.mm"
    source.write_text(DIAMOND + "future $p T $= clean $.\n")
    info = advice(source)
    assert info.checked_pairs == 3
    assert info.conflicts[1].first_hops == ("core", "banned")
    assert any(p.site.label == "core" for p in info.proposals)
    assert all(p.origin != "future" for p in info.proposals)
    for p in info.proposals:
        if p.site.label == "core":
            assert p.resolves == (("consumer", "banned"),)
        assert "outside" not in p.proof and "banned" in p.removes
    assert any(
        r.origin == "outside" and r.forbidden == ("outside",) for r in info.rejected
    )
    assert not info.truncated
    source.write_text(DIAMOND.replace("$( $j usage 'consumer' avoids 'banned'; $)", ""))
    info = advice(source)
    assert not any(p.site.label == "core" for p in info.proposals)
    assert any(r.reason == "No net repair across all paths" for r in info.rejected)


def test_transplant_replays_encoded_body_and_fixes_both(tmp_path: Path) -> None:
    path, hint = tmp_path / "target.mm", tmp_path / "hint.mm"
    path.write_text(TARGET)
    hint.write_text(DONOR)
    assert not advice(path).proposals
    info = advice(path, hint)
    (p,) = info.proposals
    assert p.site.label == "core" and p.origin == "donor"
    assert p.bridge == ("shortcut", "a", "b", "b", "a", "free", "make")
    assert p.resolves == (("first", "bad"), ("second", "bad"))
    assert "Z" in p.proof and "shortcut" not in p.proof
    assert path.read_text() == TARGET and hint.read_text() == DONOR
    start = TARGET.index("$=") + 2
    path.write_text(
        TARGET[:start] + " " + p.proof + " " + TARGET[TARGET.index("$.", start) :]
    )
    clean = advice(path)
    assert not clean.conflicts and not clean.proposals and clean.checked_pairs == 2


@pytest.mark.parametrize(
    "edit,expected",
    [
        ("no-dv", "disjoint_violation"),
        ("wrong", "Replay did not reach"),
        ("self", "Unknown donor operand"),
        ("multiple", "Several missing"),
        ("empty", "No local bridge"),
        ("discouraged", "discouraged"),
        ("budget", "expansion budget"),
        ("underflow", "stack underflow"),
    ],
)
def test_donor_never_authoritative(tmp_path: Path, edit: str, expected: str) -> None:
    path, hint = tmp_path / "target.mm", tmp_path / "hint.mm"
    s, d = TARGET, DONOR
    if edit == "no-dv":
        s = s.replace("$d x y $.\ncore", "\ncore")
    if edit == "wrong":
        d = d.replace("ABABCZED", "ABC")
    if edit == "self":
        d = d.replace("( shortcut build ) ABABCZED", "a b core")
    if edit == "multiple":
        s = s.replace("build $a", "different $a").replace(
            "make build bad", "make different bad"
        )
    if edit == "empty":
        s = s.replace("F y x", "P x x")
    if edit == "discouraged":
        s = s.replace("free $a", "$( (New usage is discouraged.) $) free $a")
    if edit == "budget":
        # Doubling a saved subtree at each step does not require a huge input.
        d = d.replace(
            "ABABCZED", "ABCZ" + "".join("AB" + c + c + "DZ" for c in "EFGHIJKLMNOP")
        )
    if edit == "underflow":
        d = d.replace("ABABCZED", "C")
    path.write_text(s)
    hint.write_text(d)
    info = advice(path, hint)
    assert not info.proposals
    assert any(expected in r.reason for r in info.rejected), info


def test_cli_sarif_cache_and_opt_in(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, hint = tmp_path / "target.mm", tmp_path / "hint.mm"
    path.write_text(TARGET)
    hint.write_text(DONOR)
    assert main(["lint", "--review-usage", str(path), "--json"]) == 0
    assert "advice" not in json.loads(capsys.readouterr().out)["review"][0]
    args = ["lint", "--review-donor", str(hint), str(path)]
    assert main([*args, "--json", "--show-backend"]) == 0
    out = capsys.readouterr()
    assert "python" in out.err
    r = json.loads(out.out)["review"][0]
    assert r["usage_checks"]["violations"] == 2 and len(r["advice"]["proposals"]) == 1
    for _ in range(2):
        assert main([*args, "--json", "--review-cache", str(tmp_path / "cache")]) == 0
        assert json.loads(capsys.readouterr().out)["review"][0] == r
    assert main([*args, "--sarif"]) == 0
    results = json.loads(capsys.readouterr().out)["runs"][0]["results"]
    assert len(results) == 2 and all(
        f["properties"]["proposals"] == r["advice"]["proposals"] for f in results
    )
    assert main(args) == 0
    assert r["advice"]["proposals"][0]["proof"] in capsys.readouterr().out
    assert path.read_text() == TARGET and hint.read_text() == DONOR
    for opt in (
        ["--review-backend", "native"],
        [str(path)],
        ["--review-donor", str(tmp_path / "absent.mm")],
    ):
        assert main([*args, *opt, "--json"]) != 0
        assert json.loads(capsys.readouterr().out)["diagnostics"][0]["code"] == "SK001"


def test_incomplete_advice(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "target.mm"
    path.write_text(DIAMOND.replace("clean banned join", "( clean ) T"))
    assert main(["lint", "--review-advice", str(path), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)["review"][0]
    assert "advice" in report["skipped"] and "advice" not in report


def test_satisfied_guard_on_helper_is_evidence_only(tmp_path: Path) -> None:
    path = tmp_path / "one.mm"
    path.write_text(
        DIAMOND.replace(
            "core $p T $= clean",
            """base $p T $= clean $.
$( $j usage 'base' avoids 'banned'; $)
core $p T $= base""",
        ).replace(
            "$( $j usage 'consumer'",
            """$( $j usage 'core' avoids 'banned'; $)
$( $j usage 'consumer'""",
        )
    )
    info = advice(path)
    c = next(c for c in info.conflicts if c.target == "core")
    assert c.guarded_helpers == ("base",) and c.first_hops == ("banned",)


def test_preserve_existing_findings_in_paired_advice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "same.mm"
    path.write_text(DIAMOND)
    assert (
        main(
            ["lint", "--review-advice", "--review-base", str(path), str(path), "--json"]
        )
        == 0
    )
    r = json.loads(capsys.readouterr().out)["review"][0]
    assert r["usage_checks"]["existing_violations"] == 2
    assert not r["findings"] and len(r["advice"]["conflicts"]) == 2


def test_donor_is_optional_and_unsupported_hints_are_reported(tmp_path: Path) -> None:
    path, hint = tmp_path / "target.mm", tmp_path / "donor.mm"
    path.write_text(TARGET)
    for proof, error in [("( shortcut ) T", "Unsupported"), ("a " * 4097, "budget")]:
        hint.write_text(DONOR.replace("( shortcut build ) ABABCZED", proof))
        report = advice(path, hint)
        assert not report.proposals and any(
            error in r.reason for r in report.rejected if r.site == "core"
        )
        assert report.truncated == (error == "budget")
    hint.write_text(DONOR.replace("Q x y $= ", "Q y x $= "))
    assert any(
        "Different donor conclusion" in r.reason for r in advice(path, hint).rejected
    )


def test_extra_alternatives_mark_search_limited(tmp_path: Path) -> None:
    path = tmp_path / "entry.mm"
    path.write_text(
        DIAMOND.replace(
            "core $p",
            "".join(f"peer{i} $p T $= clean $. " for i in range(22)) + "core $p",
        )
    )
    assert advice(path).truncated
