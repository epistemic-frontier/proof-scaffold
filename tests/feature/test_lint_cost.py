"""R17 experiments must never answer a different request with old conclusions."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from benchmarks.project033.lint_resident import Anchor, Trial
from benchmarks.project033.lint_summary import Row, ceilings, report
from skfd.analysis import AnalysisCache, analyze
from skfd.interop.style import Analysis

_INPUT = b"$c A $.\n" + b" " * 20000 + b"$( ~ abc $)\nabc $a A $.\n"


def check(
    trial: Trial,
    path: Path,
    data: bytes,
    expected: str,
    rules: tuple[str, ...] = (),
) -> Analysis:
    root = path.parent
    path.write_bytes(data)
    os.utime(path, ns=(1234567890, 1234567890))
    actual = Analysis(
        root, review=True, review_rules=rules, cache=AnalysisCache(root / "cache")
    )
    trial.dispatch(actual, path, root, [], {}, True)
    reference = Analysis(root, review=True, review_rules=rules)
    reference.metamath(path, root, [], {}, True)
    assert trial.route == expected
    assert actual.files == reference.files
    assert actual.issues == reference.issues
    assert [r.to_dict() for r in actual.reports] == [
        r.to_dict() for r in reference.reports
    ]
    return actual


def test_resident_recomputes_reports_and_syntax(tmp_path: Path) -> None:
    entry = tmp_path / "file.mm"
    trial = Trial()
    first = check(trial, entry, _INPUT, "fill")
    first.reports[0].theorems = 77
    check(trial, entry, _INPUT, "exact")
    changed = check(trial, entry, _INPUT.replace(b"~ abc", b"~ xxx"), "note")
    assert [x.code for x in changed.reports[0].findings] == ["RV003"]
    check(trial, entry, _INPUT, "exact")
    # The available facts differ, so the subset is evaluated through R16.
    check(trial, entry, _INPUT, "native", ("RV003",))
    check(trial, tmp_path / "other.mm", _INPUT, "native")
    assert trial.anchor is not None
    assert trial.anchor.facts._cache is None


@pytest.mark.parametrize(
    "new",
    [
        _INPUT.replace(b"abc $a", b"def $a"),
        _INPUT.replace(b"$a A", b"$a B"),
        _INPUT.replace(b"$a A", b"$p A"),
        _INPUT.replace(b"~ abc", b"~ `bc"),
        _INPUT.replace(b"~ abc", b"\n abc"),
        _INPUT.replace(b"~ abc", b"~ longer"),
        _INPUT + b"$}\n",
    ],
)
def test_other_changes_and_undo(tmp_path: Path, new: bytes) -> None:
    entry = tmp_path / "file.mm"
    trial = Trial()
    check(trial, entry, _INPUT, "fill")
    check(trial, entry, new, "native")
    check(trial, entry, _INPUT, "exact")


def test_no_incomplete_or_included_anchor(tmp_path: Path) -> None:
    entry = tmp_path / "file.mm"
    trial = Trial()
    check(trial, entry, b"$c A $.\n", "native")
    check(trial, entry, _INPUT + b"$}\n", "native")
    child = tmp_path / "included.mm"
    child.write_bytes(b"$c B $.\n")
    including = _INPUT + b"$[ included.mm $]\n"
    check(trial, entry, including, "native")
    child.write_bytes(b"$}\n")
    assert check(trial, entry, including, "native").issues
    assert trial.anchor is None


def test_marker_and_multiple_notes_fall_back(tmp_path: Path) -> None:
    entry = tmp_path / "file.mm"
    trial = Trial()
    data = (
        b"$( #*#* Mathbox for Alice #*#* $)\n" + _INPUT + b"$( ~ abc $)\ndef $a A $.\n"
    )
    check(trial, entry, data, "fill")
    check(trial, entry, data.replace(b"Alice", b"Carol"), "native")
    check(trial, entry, data.replace(b"~ abc", b"~ xxx"), "native")


def test_anchor_checks_the_consumed_revision(tmp_path: Path) -> None:
    entry = tmp_path / "file.mm"
    trial = Trial()
    actual = check(trial, entry, _INPUT, "fill")
    assert trial.anchor is not None
    plan = actual.review_plan()
    facts = analyze(entry, requested=plan.requires, cache=actual.cache)
    assert Anchor.promote(entry, plan, facts, _INPUT) is not None
    assert (
        Anchor.promote(entry, plan, facts, _INPUT.replace(b"~ abc", b"~ xxx")) is None
    )
    # The detached view carries no certificate and may not promote another entry.
    assert (
        Anchor.promote(entry, actual.review_plan(), trial.anchor.facts, _INPUT) is None
    )


@pytest.mark.skipif(
    sys.platform != "linux", reason="Linux process clocks and ITIMER_PROF"
)
@pytest.mark.parametrize("mode", ["clock", "sample", "defer"])
def test_probe_clocks_are_nested(tmp_path: Path, mode: str) -> None:
    script = (
        Path(__file__).resolve().parents[2] / "benchmarks/project033/lint_profile.py"
    )
    entry = tmp_path / "file.mm"
    trace = tmp_path / "clocks.json"
    entry.write_bytes(_INPUT)
    child = subprocess.run(
        [
            sys.executable,
            str(script),
            mode,
            str(trace),
            "lint",
            "--json",
            "--review",
            str(entry),
        ],
        capture_output=True,
        check=True,
    )
    assert json.loads(child.stdout)["review"][0]["findings"] == []
    record = json.loads(trace.read_text())
    assert set(record["rule_s"]) == {f"RV00{i}" for i in range(1, 8)}
    assert sum(record["rule_s"].values()) <= record["phases"]["review"] + 1e-6
    assert all(t >= 0 for t in record["phases"].values())
    assert ("deferred" in record["phases"]) == (mode == "defer")


def test_limits_use_exclusive_cpu_and_reject_bad_traces(tmp_path: Path) -> None:
    row: Row = dict(
        case="warm",
        mode="clock",
        run=1,
        wall_s=13.0,
        cpu_s=10.0,
        peak_kib=1,
        input_sha256="input",
        normalized_stdout_sha256="output",
        status=0,
        phases=dict(start=0.5, walk=8.0, review=1.0, cleanup=0.1, output=0.2, exit=0.2),
        rule_s={"RV001": 0.8},
        gc_wall_s={"walk": 2.0},
    )
    assert ceilings(row)["walk_free"] == pytest.approx(5.0)
    assert ceilings(row)["review_free"] == pytest.approx(10 / 9)
    row["phases"]["exit"] = 0.1
    with pytest.raises(ValueError, match="timers"):
        ceilings(row)
    row["phases"]["exit"] = 0.2
    row["rule_s"]["RV001"] = 1.1
    with pytest.raises(ValueError, match="timers"):
        ceilings(row)
    row["rule_s"]["RV001"] = 0.8
    log = tmp_path / "rows.jsonl"
    log.write_text(json.dumps(row) + "\n")
    assert "warm/clock" in report(log)
    row["normalized_stdout_sha256"] = "mismatch"
    with log.open("a") as stream:
        print(json.dumps(row), file=stream)
    with pytest.raises(ValueError, match="Result changed"):
        report(log)


def test_resident_replans_for_new_proof_target(tmp_path: Path) -> None:
    entry = tmp_path / "file.mm"
    trial = Trial()
    data = _INPUT + b"proof $p A $= abc $.\nother $p A $= abc $.\n"
    original = check(trial, entry, data, "fill")
    assert original.reports[0].usage is None
    for name in ("proof", "other", "proof"):
        current = Analysis(
            tmp_path,
            review=True,
            cache=AnalysisCache(tmp_path / "cache"),
            review_targets=(name,),
        )
        trial.dispatch(current, entry, tmp_path, [], {}, True)
        direct = Analysis(tmp_path, review=True, review_targets=(name,))
        direct.metamath(entry, tmp_path, [], {}, True)
        assert trial.route == "exact"
        assert current.reports[0].usage is not None
        assert current.reports[0].to_dict() == direct.reports[0].to_dict()
