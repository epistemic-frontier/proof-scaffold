from __future__ import annotations

import json
import os
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from skfd.cli import main
from skfd.proof.cost import CostIndex, Profile
from skfd.proof.cost_advice import RuleFamily, advise, assess, impact, reuse_rule
from skfd.proof.slice import TheoremSlice
from skfd.proof.workspace import ProofWorkspace
from skfd.verifier import mmverify

AX = """$c |- t $.
a $a |- t $.
${ u $e |- t $. bump $a |- t $. $}
${ v $e |- t $. w $e |- t $. pair $a |- t $. $}
"""
DB = (
    AX.encode()
    + b"""
${ h $e |- t $.
P $p |- t $= h a bump bump pair $.
Q $p |- t $= h bump a pair $.
drop $p |- t $= a $.
dup $p |- t $= h h pair $.
single $p |- t $= h $.
T $p |- t $= h P $.
long $p |- t $= h a bump bump pair $.
$}
cold $p |- t $= a T $.
hot $p |- t $= a bump bump bump T $.
last $p |- t $= hot bump $.
"""
)
EDIT = DB.replace(b"h P $.", b"h Q $.")
RULES = ("P", "Q")


def test_composition_saved_tree_multiplicity_and_inert_labels() -> None:
    c = CostIndex.read(DB + b"z $p |- t $= ( a pair bump ) AZDB $.")
    assert c.entries["z"].cost.profile == Profile(2, (), 3, ())
    assert c.entries["z"].cost.operations == 4
    assert c.entries["z"].cost.dependencies == {"a", "pair"}
    assert c.entries["dup"].cost.profile == Profile(None, (1,), 1, (2,))
    assert c.entries["drop"].cost.profile == Profile(1, (None,), 1, (0,))
    assert c.entries["single"].cost.profile == Profile(None, (0,), 0, (1,))
    assert c.entries["P"].cost.profile == Profile(4, (1,), 4, (1,))
    assert c.entries["Q"].cost.profile == Profile(2, (2,), 3, (1,))
    assert c.entries["hot"].cost.profile.height() == 5
    assert c.entries["dup"].cost.profile.expanded((10,)) == 21


def test_witness_considers_the_envelope_and_unreachable_slots() -> None:
    old = Profile(None, (8,), 8, (1,))
    q = Profile(7, (7,), 7, (1,))
    assert q.regression(old) is None
    for work in (True, False):
        for a in (old, q, Profile(10, (None,), 12, (0,)), Profile(None, (0,), 0, (2,))):
            for b in (old, q, Profile(10, (None,), 12, (0,))):
                witness = a.regression(b, work=work)
                cost = Profile.expanded if work else Profile.height
                if witness is not None:
                    assert cost(a, witness) > cost(b, witness)
                else:
                    assert all(cost(a, (i,)) <= cost(b, (i,)) for i in range(30))
    with pytest.raises(ValueError):
        q.regression(Profile(1, (), 1, ()))
    with pytest.raises(ValueError):
        q.height((-1,))


def test_rank_before_a_target_exists() -> None:
    prefix = DB.split(b"T $p")[0] + b" $}"
    index = CostIndex.read(prefix)
    family = RuleFamily(index, RULES)
    assert family.rank() == ("Q", "P")
    assert family.rank(heights=(30,)) == ("P", "Q")
    assert family.rank(heights=(30,), objective="work") == ("Q", "P")
    with pytest.raises(ValueError, match="distinct"):
        RuleFamily(index, ("P", "P"))
    with pytest.raises(ValueError, match="nonnegative"):
        family.rank(heights=(1, 2))


def test_author_chooses_for_context_and_checks_every_sketch() -> None:
    c = CostIndex.read(DB)
    assert advise(c, DB, "T", RULES)["selected"].rpn == ("h", "Q")
    assert advise(c, DB, "T", RULES, heights=(10,))["selected"].rpn == ("h", "P")
    assert advise(c, DB, "T", RULES, heights=(10,), objective="work")[
        "selected"
    ].rpn == ("h", "Q")
    plan = advise(c, DB, "T", RULES, sketch=("h", "P", "P", "P"))
    assert plan["selected"].rpn == ("h", "Q", "Q", "P")
    assert plan["selected"].cost.profile.height() == 5
    env = TheoremSlice.for_authoring(
        DB, "T", verified_sha256=c.sha256, references=RULES
    )
    assert assess(c, env, ("h", "P")).cost == c.entries["T"].cost
    with pytest.raises(ValueError, match="indexed contracts"):
        assess(c, replace(env, conclusion=("|-", "other")), ("h", "P"))
    with pytest.raises(ValueError, match="invalid proposal"):
        advise(c, DB, "T", RULES, sketch=("Q",))
    with pytest.raises(ValueError, match="not visible"):
        advise(c, DB, "T", ("long",))
    with pytest.raises(ValueError, match="not visible"):
        advise(c, DB, "T", ("T",))
    with pytest.raises(ValueError, match="derived"):
        advise(c, DB, "T", ("bump",))
    with pytest.raises(ValueError, match="different contract"):
        advise(c, DB, "hot", RULES)
    with pytest.raises(ValueError, match="ordered logical"):
        advise(c, DB, "hot", ("cold", "P"))
    with pytest.raises(ValueError, match="digest"):
        advise(c, EDIT, "T", RULES)
    with pytest.raises(ValueError, match="authoring slice"):
        assess(CostIndex.read(EDIT), env, ("h", "P"))


def test_diff_includes_untouched_callers_and_charges_helpers() -> None:
    before, after = CostIndex.read(DB), CostIndex.read(EDIT)
    delta = impact(before, after)
    assert delta["edits"] == ["T"]
    assert delta["uniform_risks"] == ["T", "hot", "last"]
    rows = delta["affected"]
    assert isinstance(rows, dict)
    assert rows["T"]["height_zero_delta"] == -2
    assert rows["T"]["height_regression"] == {"inputs": (5,), "before": 6, "after": 7}
    assert rows["cold"]["height_zero_delta"] == -1
    assert rows["hot"]["height_zero_delta"] == rows["last"]["height_zero_delta"] == 1
    assert rows["last"]["edited"] is False
    with pytest.raises(ValueError, match="protected"):
        impact(before, after, protect=("last",))
    with pytest.raises(ValueError, match="unknown protected"):
        impact(before, after, protect=("absent",))
    more = CostIndex.read(DB + b"helper $p |- t $= cold bump $.")
    assert impact(before, more)["operations_delta"] == 2
    assert impact(before, CostIndex.read(DB + b" $( noop $)"))["affected"] == {}
    with pytest.raises(ValueError, match="removed"):
        impact(more, before)
    with pytest.raises(ValueError, match="new axiom"):
        impact(before, CostIndex.read(DB + b"b $a |- t $."))
    with pytest.raises(ValueError, match="frame"):
        impact(before, CostIndex.read(DB.replace(b"h ", b"renamed ")))
    with pytest.raises(ValueError, match="frame"):
        impact(
            before, CostIndex.read(DB.replace(b"T $p |- t $= h P $.", b"T $a |- t $."))
        )


def test_floating_order_dv_and_logical_assumptions() -> None:
    data = b"""$c |- wff f $. $v x y $. fx $f wff x $. fy $f wff y $.
    two $a |- f x y $. A $p |- f x y $= fx fy two $.
    """
    c = CostIndex.read(data)
    assert c.entries["A"].cost.profile == Profile(1, (), 1, ())
    for new in (
        data.replace(b"A $p", b"$d x y $. A $p"),
        data.replace(
            b"fx $f wff x $. fy $f wff y $.", b"fy $f wff y $. fx $f wff x $."
        ).replace(b"fx fy", b"fy fx"),
    ):
        with pytest.raises(ValueError, match="frame"):
            impact(c, CostIndex.read(new))
    with pytest.raises(ValueError, match="essentials"):
        CostIndex.read(b"$c |- wff t $. h $e wff t $. a $a |- t $.")
    with pytest.raises(ValueError, match="logical"):
        CostIndex.read(b"$c wff t $. a $a wff t $.")
    with pytest.raises(ValueError, match="floating"):
        CostIndex.read(DB + b"$v z $. fz $f |- z $.")
    with pytest.raises(ValueError, match="self-contained"):
        CostIndex.read(b"$[ never-open.mm $]")
    with pytest.raises(ValueError, match="stubs"):
        CostIndex.read(DB + b" $( DEV_STUBBED $)")
    with pytest.raises(mmverify.MMError):
        CostIndex.read(DB + b"err $p |- t $= bump $.")


def test_reuse_screens_whole_profile_and_support() -> None:
    c = CostIndex.read(DB)
    assert reuse_rule(c, "long") == "P"
    assert reuse_rule(c, "long", allowed={"Q", "drop", "single", "dup"}) is None
    assert reuse_rule(c, "T") is None
    x = CostIndex.read(DB.replace(b"h P $.", b"h drop $."))
    rows = impact(c, x)["affected"]
    assert isinstance(rows, dict)
    assert rows["T"]["uses_changed"]
    assert rows["T"]["axioms_removed"] == ["bump", "pair"]


def test_reuse_through_workspace(tmp_path: Path) -> None:
    knife = os.environ.get("METAMATH_KNIFE") or shutil.which("metamath-knife")
    if not knife:
        pytest.skip("metamath-knife not installed")
    data = (
        AX.encode()
        + b"""
    ${ h $e |- t $.
    P $p |- t $= h a bump bump pair $.
    long $p |- t $= h a bump bump pair $.
    $}
    """
    )
    exports = "$c |- t $. ${ h $e |- t $. P $a |- t $. long $a |- t $. $}"
    c = CostIndex.read(data)
    rule = reuse_rule(c, "long")
    assert rule == "P"
    proposal = advise(c, data, "long", (rule,))["selected"]
    ws = ProofWorkspace(data, verified_sha256=c.sha256, helpers={"long": {rule}})
    s = ws.session("long")
    attempt = s.start_attempt()
    revision = attempt.replace_steps(0, len(s.proof_tokens), proposal.rpn, revision=0)
    assert attempt.check().status == "accepted_locally"
    attempt.commit(revision=revision)
    for compressed in (False, True):
        out = ws.verify_full(
            knife=Path(knife),
            approved_axioms=AX,
            expected_exports=exports,
            compressed=compressed,
            record_path=tmp_path / f"{compressed}.json",
        )
        report = impact(c, CostIndex.read(out))
        assert report["operations_delta"] == -3
        assert report["uniform_risks"] == []


def test_proof_cost_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, new, sketch = (tmp_path / p for p in ("a.mm", "b.mm", "s.txt"))
    source.write_bytes(DB)
    new.write_bytes(EDIT)
    sketch.write_text("h P")
    assert main(["proof-cost", "profile", str(source), "P"]) == 0
    assert json.loads(capsys.readouterr().out)["height"] == 4
    assert main(["proof-cost", "rank", str(source), "--rules", "P", "Q"]) == 0
    assert json.loads(capsys.readouterr().out)["ranking"][0]["rule"] == "Q"
    assert (
        main(
            [
                "proof-cost",
                "advise",
                str(source),
                "T",
                "--rules",
                "P",
                "Q",
                "--sketch",
                str(sketch),
                "--heights",
                "10",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["candidates"]["selected"]["rpn"] == [
        "h",
        "P",
    ]
    assert main(["proof-cost", "reuse", str(source), "long"]) == 0
    assert json.loads(capsys.readouterr().out)["helper"] == "P"
    assert main(["proof-cost", "diff", str(source), str(new), "--guard"]) == 2
    assert json.loads(capsys.readouterr().out)["edits"] == ["T"]
    assert main(["proof-cost", "diff", str(source), str(new), "--protect", "last"]) == 1
    assert source.read_bytes() == DB and new.read_bytes() == EDIT
