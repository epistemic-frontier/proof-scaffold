from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

import pytest

from skfd.cli import main
from skfd.proof._extraction import Graph, Skip, expand_equal, normal, splice
from skfd.proof.cost import CostIndex
from skfd.proof.cost_advice import impact
from skfd.proof.extract import extract
from skfd.proof.integration import compress_committed
from skfd.verifier import mmverify

BASE = """$c wff |- ~ $.
$v x y $. fx $f wff x $. fy $f wff y $.
neg $a wff ~ x $.
${ u $e |- x $. up $a |- ~ x $. $}
"""


def chains(count: int = 6) -> bytes:
    lines = [BASE]
    for i in range(count):
        v = "xy"[i % 2]
        syntax = "f" + v
        body = f"h{i}"
        goal = v
        for _ in range(3):
            body = f"{syntax} {body} up"
            syntax += " neg"
            goal = f"~ {goal}"
        lines.append(
            "${ " + f"h{i} $e |- {v} $. t{i} $p |- {goal} $= {body} $. " + "$}"
        )
    return ("\n".join(lines) + "\n").encode()


@pytest.mark.parametrize("compressed", [False, True])
def test_joint_extraction_open_premises_and_cold_rebuild(compressed: bool) -> None:
    data = chains()
    if compressed:
        data = compress_committed(data)
    result = extract(data, depth=2, limit=1)
    assert result == extract(data, depth=2, limit=1)
    assert result.data != data
    old, new = CostIndex.read(data), CostIndex.read(result.data)
    (name,) = new.entries.keys() - old.entries.keys()
    helper = new.entries[name]
    assert helper.proof_hash is not None
    assert helper.contract.conclusion == ("|-", "~", "~", "x")
    assert helper.cost.profile.uses == (1,)
    assert helper.cost.profile.distances == (2,)
    assert helper.cost.operations == 6
    assert result.report["inlined_equal"] == 6
    assert result.report["operations_saved"] == old.operations - new.operations > 0
    assert result.report["controlled_savings"] == result.report["operations_saved"]
    assert impact(old, new)["uniform_risks"] == []
    assert all(name in new.entries[f"t{i}"].cost.dependencies for i in range(6))


def test_do_not_charge_nested_hits_twice_or_confuse_a_known_rule_with_a_new_one() -> (
    None
):
    # Two overlapping copies of up(up(_)) in each chain. The only usable
    # replacement saves four operations, and a helper costs six.
    d = extract(chains(3), depth=2)
    assert d.report["operations_saved"] == 3 * 4 - 6
    old = (
        BASE
        + """${ h $e |- y $. existing $p |- ~ ~ y $= fy neg fy h up up $. $}
"""
    )
    data = chains().replace(BASE.encode(), old.encode())
    assert extract(data, depth=2).data == data
    assert extract(chains(1), depth=2, minimum=2).data == chains(1)


def test_definition_cost_and_byte_control() -> None:
    data = b"""$c |- t $. a $a |- t $.
    ${ h $e |- t $. step $a |- t $. $}
    t1 $p |- t $= a step step $.
    t2 $p |- t $= a step step $.
    """
    # The same closed assertion already exists. Replacing it cannot introduce a lemma.
    assert extract(data, minimum=2).data == data
    short = b"""$c |- a b c d $. seed $a |- a $.
    ${ u $e |- a $. A $a |- b $. $}
    ${ v $e |- b $. B $a |- c $. $}
    ${ w $e |- c $. C $a |- d $. $}
    ${ x $e |- a $.
      t1 $p |- d $= x A B C $.
      t2 $p |- d $= x A B C $.
    $}"""
    result = extract(short, minimum=2, depth=2)
    assert result.data == short
    skipped = result.report["skipped"]
    assert isinstance(skipped, dict) and skipped["definition cost"] == 2
    assert extract(chains(3), shrink_bytes=True).data == chains(3)


def test_dv_and_scope_are_inferred_without_new_axioms() -> None:
    src = """$c wff |- ~ & $.
    ${ $v x y $. fx $f wff x $. fy $f wff y $.
    pair $a wff & x y $. seed $a |- x $.
    ${ h $e |- x $. $d x y $. join $a |- & x y $. $}
    ${ k $e |- x $. up $a |- ~ x $. $}
    $}
    """
    for i in range(5):
        src += (
            "${ "
            + f"""
        $v x y $. a{i} $f wff x $. b{i} $f wff y $. $d x y $.
        p{i} $p |- ~ & x y $=
        a{i} b{i} pair a{i} b{i} a{i} seed join up $.
        """
            + "$}\n"
        )
    data = src.encode()
    result = extract(data, depth=2, limit=1)
    old, new = CostIndex.read(data), CostIndex.read(result.data)
    (helper,) = new.entries.keys() - old.entries.keys()
    frame = new.entries[helper].contract
    assert len(frame.disjoint) == 1
    assert len(frame.hypotheses) == 3
    assert new.entries[helper].cost.dependencies == {"pair", "join", "up"}
    assert new.entries[helper].proof_hash is not None
    for k in old.entries:
        assert old.entries[k].contract == new.entries[k].contract


def test_protection_reaches_upstream_and_only_whitelists_edits() -> None:
    source = chains() + b"${ h $e |- x $. z $p |- ~ ~ ~ x $= fx h t0 $. $}"
    res = extract(source, only=["t0", "t1", "t2", "t3", "t4"], protect=["z"])
    before, after = CostIndex.read(source), CostIndex.read(res.data)
    assert impact(before, after, protect=["z"])["edits"] == ["t1", "t2", "t3", "t4"]
    assert extract(source, only=["t0", "t1", "t2"], protect=["z"]).data == source
    assert extract(source, only=[]).data == source
    with pytest.raises(ValueError, match="protected"):
        extract(source, protect=["missing"])
    with pytest.raises(ValueError, match="targets"):
        extract(source, only=["up"])
    with pytest.raises(ValueError, match="depth"):
        extract(source, depth=1)
    with pytest.raises(TypeError, match="collection"):
        extract(source, only="t0")


def test_invalid_inputs_and_comments() -> None:
    data = chains()
    with pytest.raises(ValueError, match="digest"):
        extract(data, sha256="0" * 64)
    with pytest.raises(ValueError, match="self-contained"):
        extract(b"$[ nope.mm $]")
    with pytest.raises(mmverify.MMError):
        extract(data.replace(b"h1 up", b"h1 neg"))
    note = b"$( keep this proof intact $)"
    data = data.replace(b"h1 up", note + b" h1 up")
    result = extract(data, depth=2)
    assert note in result.data
    assert result.report["inlined_equal"] == 5


def test_unfolding_checks_terms_instead_of_just_profiles() -> None:
    goal: Graph = (("x", ()), ("a", (0,)), ("b", (1,)))
    proposal: Graph = (("x", ()), ("new", (0,)))
    assert expand_equal(goal, proposal, {"new": (("x",), goal)})
    swapped: Graph = (("x", ()), ("b", (0,)), ("a", (1,)))
    assert not expand_equal(goal, proposal, {"new": (("x",), swapped)})
    with pytest.raises(ValueError, match="nested"):
        expand_equal(goal, proposal, {"new": (("x",), proposal)})
    with pytest.raises(ValueError, match="overlapping"):
        splice(b"abcdef", [(1, 4, b"a"), (2, 3, b"b")])
    shared: Graph = (("x", ()),) + tuple(("fork", (i, i)) for i in range(20))
    with pytest.raises(Skip, match="large"):
        normal(shared, {})


def test_cli_writes_only_fresh_checked_results(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    original = tmp_path / "base.mm"
    original.write_bytes(chains())
    out = tmp_path / "proposal.mm"
    cmd = ["proof-cost", "extract", str(original), "--output", str(out), "--depth", "2"]
    assert main(cmd) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["after_sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    assert main(cmd) == 1
    assert (
        main(["proof-cost", "extract", str(original), "--output", str(original)]) == 1
    )
    assert original.read_bytes() == chains()
    bad = tmp_path / "bad.mm"
    assert (
        main(
            [
                "proof-cost",
                "extract",
                str(original),
                "--knife",
                "/bin/false",
                "--output",
                str(bad),
            ]
        )
        == 1
    )
    assert not bad.exists()


def test_native_verifier() -> None:
    knife = os.getenv("METAMATH_KNIFE") or shutil.which("metamath-knife")
    if knife is None:
        pytest.skip("metamath-knife is not installed")
    result = extract(chains(8), depth=2, knife=Path(knife))
    assert result.report["knife"] and result.data != chains(8)


def test_normal_lemma_mode_and_synchrony_fallback() -> None:
    data = chains()
    ans = extract(data, depth=2, limit=1, normal_lemmas="ord", align=True)
    assert ans.report["operations_saved"] == ans.report["controlled_savings"]
    assert (
        ans.report["operations_saved"]
        and b"ord" in ans.data
        and b"$= (" not in ans.data
    )
    assert ans.data.count(b"$v ") == data.count(b"$v ")
    assert (
        extract(
            data, depth=2, limit=1, normal_lemmas="ord", sync_lemmas="combined"
        ).data
        == ans.data
    )
    assert (
        extract(data, depth=2, limit=1, normal_lemmas="ord", sync_lemmas="focused").data
        == data
    )
    with pytest.raises(ValueError, match="prefix"):
        extract(data, normal_lemmas="ord $.")
    with pytest.raises(ValueError, match="ordinary"):
        extract(compress_committed(data), normal_lemmas="ord")
    with pytest.raises(ValueError, match="orbit"):
        extract(data, normal_lemmas="ord", lift_lemmas=True)
    with pytest.raises(ValueError, match="one witness"):
        extract(data, infer_scopes=True, sync_lemmas="focused")


def test_sync_priority_without_selector_keeps_multiplicity_order() -> None:
    data = chains(7)
    assert (
        extract(
            data, priority="multiplicity", sync_lemmas="combined", depth=2, budget=5
        ).data
        == extract(data, priority="multiplicity", align=True, depth=2, budget=5).data
    )
