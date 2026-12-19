from __future__ import annotations

import json
from pathlib import Path

import pytest

from skfd.cli import main
from skfd.proof.cost import CostIndex
from skfd.proof.cost_advice import RuleFamily, advise, impact, reuse_rule
from skfd.proof.extract import extract
from skfd.proof.integration import compress_committed
from skfd.proof.multiplicity import trace

SEED = b"""
$c |- t $.
a $a |- t $. unused $a |- t $.
${ x $e |- t $. bump $a |- t $. $}
${ u $e |- t $. v $e |- t $. pair $a |- t $. $}
leaf $p |- t $= a bump $.
${ h $e |- t $.
 dup $p |- t $= h h pair $.
 once $p |- t $= h a bump pair $.
 ignored $p |- t $= a $.
 T $p |- t $= h dup $.
 tall $p |- t $= h h pair a pair bump bump bump $.
$}
${ l $e |- t $. r $e |- t $.
 left $p |- t $= l l pair r pair $.
 right $p |- t $= l r r pair pair $.
$}
${ h1 $e |- t $. h2 $e |- t $.
 mix $p |- t $= h1 dup h2 left $.
$}
zero $p |- t $= leaf ignored $.
end $p |- t $= ( leaf dup pair ) ABZDC $.
last $p |- t $= leaf tall $.
"""


def test_body_counts_cross_boundaries_saves_and_unused_inputs() -> None:
    labels = ["leaf", "dup", "pair", "unused"]
    report = trace(SEED, "end", labels=labels)
    assert report["expanded_work"] == 11
    leaf, dup, pair, unused = report["rows"]
    assert [v["expanded_calls"] for v in (leaf, dup, pair, unused)] == [4, 2, 3, 0]
    assert leaf["via"] == [
        {"caller": "end", "caller_count": 1, "uses_per_body": 4, "contribution": 4}
    ]
    assert leaf["repeated_body_work"] == 6
    assert leaf["stored_calls"] == 1
    assert trace(SEED, "end", single_reference=True)["rows"] == [leaf, dup]
    with pytest.raises(ValueError, match="explicit"):
        trace(SEED, "end", labels=["dup"], single_reference=True)
    assert pair["slots"] == ("u", "v") and pair["uses"] == (1, 1)
    assert trace(SEED, "zero", labels=["leaf"])["rows"][0]["expanded_calls"] == 0
    assert trace(SEED, "end", limit=1)["rows"] == [leaf]
    normal = SEED.replace(b"( leaf dup pair ) ABZDC", b"leaf dup leaf dup pair")
    expanded = trace(normal, "end", labels=labels)["rows"]
    assert [r["stored_calls"] for r in expanded] == [2, 2, 2, 0]
    assert trace(normal, "end", single_reference=True)["rows"] == []
    # Z recalls and named calls have different storage but the same unfolding.
    for a, b in zip(expanded, report["rows"], strict=True):
        assert {**a, "stored_calls": b["stored_calls"]} == b
    with pytest.raises(ValueError, match="logical"):
        trace(SEED, "a")
    with pytest.raises(ValueError, match="assertion"):
        trace(SEED, "end", labels=["missing"])
    with pytest.raises(ValueError, match="digest"):
        trace(SEED, "end", sha256="0" * 64)
    with pytest.raises(ValueError, match="positive"):
        trace(SEED, "end", limit=0)


def test_multiplicity_rank_and_composed_slot_costs() -> None:
    index = CostIndex.read(SEED)
    rules = ("dup", "once")
    family = RuleFamily(index, rules)
    assert family.rank() == rules
    assert family.rank(objective="multiplicity") == ("once", "dup")
    assert advise(index, SEED, "T", rules, objective="multiplicity")[
        "selected"
    ].rpn == ("h", "once")
    # Equal formulas at distinct positions. The left input already duplicates
    # its outer premise, so the cheaper choice duplicates the right input.
    proposed = advise(
        index,
        SEED,
        "mix",
        ("left", "right"),
        sketch=("h1", "dup", "h2", "left"),
        objective="multiplicity",
    )
    assert proposed["sketch"].cost.profile.uses == (4, 1)
    assert proposed["selected"].cost.profile.uses == (2, 2)
    assert proposed["selected"].rpn[-1] == "right"
    with pytest.raises(ValueError, match="objective"):
        family.rank(objective="bad")


def test_reuse_and_guard_keep_the_strict_default(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    index = CostIndex.read(SEED)
    assert reuse_rule(index, "tall", allowed={"once"}) is None
    assert (
        reuse_rule(index, "tall", allowed={"once", "dup"}, nonincrease=True) == "once"
    )
    # Lower multiplicity alone cannot excuse an increased height.
    assert reuse_rule(index, "dup", allowed={"once"}, nonincrease=True) is None
    before, after = (tmp_path / f"{p}.mm" for p in ("before", "after"))
    before.write_bytes(SEED)
    after.write_bytes(SEED.replace(b"h h pair a pair bump bump bump", b"h once"))
    args = ["proof-cost", "diff", str(before), str(after), "--guard"]
    capsys.readouterr()
    assert main(args) == 2
    d = json.loads(capsys.readouterr().out)
    assert d["uniform_risks"] == ["tall"] and not d["regressions"]
    assert d["affected"]["tall"]["uses_delta"] == [-1]
    assert d["affected"]["last"]["work_zero_delta"] < 0
    assert main(args + ["--nonincrease"]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "proof-cost",
                "reuse",
                str(before),
                "tall",
                "--rules",
                "once",
                "--nonincrease",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["rpn"] == ["h", "once"]
    assert main(["proof-cost", "trace", str(before), "end", "--labels", "leaf"]) == 0
    assert json.loads(capsys.readouterr().out)["rows"][0]["expanded_calls"] == 4
    assert main(["proof-cost", "trace", str(before), "end", "--single-reference"]) == 0
    assert json.loads(capsys.readouterr().out)["rows"][0]["stored_calls"] == 1
    assert (
        main(
            [
                "proof-cost",
                "rank",
                str(before),
                "--rules",
                "dup",
                "once",
                "--objective",
                "multiplicity",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["ranking"][0]["uses"] == [1]
    after.write_bytes(SEED.replace(b"T $p |- t $= h dup", b"T $p |- t $= h once"))
    assert main(args + ["--nonincrease"]) == 2
    assert "T" in json.loads(capsys.readouterr().out)["regressions"]


def chains() -> tuple[bytes, list[str]]:
    lines = [
        """$c |- wff ~ ! $. $v x $. fx $f wff x $.
    neg $a wff ~ x $. bang $a wff ! x $. seed $a |- x $.
    ${ h $e |- x $. up $a |- ~ x $. $}
    ${ p $e |- x $. q $e |- x $. join $a |- ! x $. $}
    ${ a $e |- x $. twice $p |- ! x $= fx a a join $. $}
    """
    ]
    labels = []
    assumptions = []
    args = []
    for i in range(14):
        symbol, syntax_op, rule = (
            ("~", "neg", "up") if i < 8 else ("!", "bang", "twice")
        )
        syntax, proof, goal = "fx", f"h{i}", "x"
        for _ in range(3):
            proof = f"{syntax} {proof} {rule}"
            syntax += " " + syntax_op
            goal = f"{symbol} {goal}"
        labels.append(f"c{i}")
        lines.append("${ " + f"h{i} $e |- x $. c{i} $p |- {goal} $= {proof} $. " + "$}")
        if i != 13:
            assumptions.append(f"m{i} $e |- {goal} $.")
            args.append(f"fx fx seed c{i}")
    lines.extend(
        [
            "${",
            *assumptions,
            "group $a |- x $. $}",
            "bundle $p |- x $= fx",
            *args,
            "group $.",
            "root $p |- ! x $= fx fx bundle twice $.",
        ]
    )
    return "\n".join(lines).encode(), labels


@pytest.mark.parametrize("compressed", [False, True])
def test_weighted_mining_counts_live_calls_only(compressed: bool) -> None:
    data, labels = chains()
    if compressed:
        data = compress_committed(data)
    result = extract(
        data, depth=2, only=labels, root="root", priority="multiplicity", limit=1
    )
    assert result.report["eligible_proofs"] == 13
    (helper,) = result.report["helpers"]
    assert helper["premise_uses"] == (4,)
    assert helper["callers"] == 5
    # The outer match absorbs a nested one. Each surviving call is used twice.
    assert helper["expanded_calls"] == 10
    assert helper["repeated_inputs"] == 30
    assert (
        trace(result.data, "root", labels=[helper["label"]])["rows"][0][
            "expanded_calls"
        ]
        == 10
    )
    assert (
        impact(CostIndex.read(data), CostIndex.read(result.data))["uniform_risks"] == []
    )
    original = extract(data, only=labels, root="root", depth=2, limit=1)
    assert original.report["helpers"][0]["premise_uses"] == (1,)
    assert original.report["operations_saved"] > result.report["operations_saved"]
    filtered = extract(
        data,
        depth=2,
        only=labels,
        root="root",
        priority="multiplicity",
        max_premise_uses=1,
    )
    assert filtered.report["skipped"]["premise use limit"] == 1
    assert filtered.report["helpers"][0]["premise_uses"] == (1,)
    assert (
        extract(data, depth=2, only=labels, root="root", max_premise_uses=0).data
        == data
    )


def test_extract_command_and_protection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data, labels = chains()
    path = tmp_path / "input.mm"
    path.write_bytes(data)
    assert (
        main(
            [
                "proof-cost",
                "extract",
                str(path),
                "--endpoint",
                "root",
                "--priority",
                "multiplicity",
                "--max-premise-uses",
                "4",
                "--depth",
                "2",
                "--only",
                *labels,
                "--protect",
                "c9",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["constraints"]["root"] == "root"
    assert report["helpers"][0]["expanded_calls"] == 8
    assert extract(data, only=labels, root="root", protect=["root"]).data == data
    with pytest.raises(ValueError, match="priority"):
        extract(data, priority="bad")
    with pytest.raises(ValueError, match="nonnegative"):
        extract(data, max_premise_uses=-1)


def test_discovery_respects_prefix_frame_and_guard() -> None:
    index = CostIndex.read(SEED)
    assert RuleFamily.discover(index, "dup", before="T").rules == (
        "dup",
        "once",
        "ignored",
    )
    with pytest.raises(ValueError, match="not visible"):
        RuleFamily.discover(index, "tall", before="T")
    with pytest.raises(ValueError, match="unknown target"):
        RuleFamily.discover(index, "dup", before="miss")
    # The drop in uses would introduce new axioms and increase height.
    guarded = advise(
        index, SEED, "T", ("dup", "once"), objective="multiplicity", nonincrease=True
    )
    assert guarded["selected"] == guarded["sketch"]
    data = b"""
    $c |- t $. $v a b $. fa $f t a $. fb $f t b $.
    start $a |- a b $.
    free $p |- a b $= fa fb start $.
    ${ $d a b $. separate $p |- a b $= fa fb start $. $}
    same $p |- a b $= fa fb start $.
    """
    assert RuleFamily.discover(CostIndex.read(data), "free").rules == ("free", "same")


def test_cli_discovery_and_uniform_fallback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "test.mm"
    db.write_bytes(SEED)
    text = tmp_path / "steps.txt"
    text.write_text("h1 dup h2 left")
    options = ["--like", "left", "--objective", "multiplicity"]
    assert main(["proof-cost", "rank", str(db), *options]) == 0
    assert {v["rule"] for v in json.loads(capsys.readouterr().out)["ranking"]} == {
        "mix",
        "left",
        "right",
    }
    args = ["proof-cost", "advise", str(db), "mix", *options, "--sketch", str(text)]
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["rules"] == ["left", "right"]
    assert report["candidates"]["selected"]["rpn"][-1] == "right"
    # Total excess fell but the second input went up from one use to two.
    assert main([*args, "--nonincrease"]) == 0
    checked = json.loads(capsys.readouterr().out)["candidates"]
    assert checked["sketch"] == checked["selected"]
    assert checked["only:right"]["vs_sketch"]["work_regression"]
    # The cheaper uniform candidate qualifies when both slots are no worse.
    safe = SEED.replace(b"h h pair $.", b"h h pair $. single $p |- t $= h $.", 1)
    db.write_bytes(safe)
    assert (
        main(
            [
                "proof-cost",
                "advise",
                str(db),
                "T",
                "--like",
                "dup",
                "--objective",
                "multiplicity",
                "--nonincrease",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["candidates"]["selected"]["rpn"] == [
        "h",
        "single",
    ]
