"""Falsification checks for the scope-directed dual compiler."""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction as Q
import json
from pathlib import Path

import pytest

from skfd.cli import main
from skfd.proof._dual_plan import matches, supports, template
from skfd.proof._dual_returns import returns
from skfd.proof._dual_rpn import RPN, leaf
from skfd.proof._scope_geometry import JOINT
from skfd.proof._scope_syntax import Problem
from skfd.proof.cost import Cost, CostIndex, Profile
from skfd.proof.dual import _reasons, compile_duals
from skfd.proof.slice import Contract


def pair() -> Problem:
    p, m, n, c = ((Q(a), Q(b)) for a, b in [(-2, -2), (2, -2), (-2, 2), (2, 2)])
    return Problem(
        9, JOINT, True, ("E.", "E."), ((p, m, 0), (p, n, 1), (0, c, 1)), (), ()
    )


def test_separator_requires_the_actual_joint_bindings() -> None:
    task = pair()
    assert supports(task) == dict(normal=[1, 1], upper=["1", "1"], target="4", gap="3")
    assert supports(replace(task, negative=False)) is None
    assert supports(replace(task, blocks=((0,), (1,)))) is None
    assert supports(replace(task, square=16)) is None
    # The target itself moves into the feasible segment joining the two fixed ends.
    assert (
        supports(replace(task, calls=task.calls[:2] + ((0, (Q(0), Q(0)), 1),))) is None
    )
    assert supports(replace(task, calls=task.calls[::-1])) == supports(task)


def test_contract_changes_reject_while_label_changes_do_not() -> None:
    c = template()
    assert matches(
        replace(
            c,
            hypotheses=tuple(
                replace(h, label=f"q{i}") for i, h in enumerate(c.hypotheses)
            ),
        )
    )
    assert not matches(replace(c, disjoint=c.disjoint - {("s", "t")}))
    assert not matches(replace(c, hypotheses=c.hypotheses[:-1]))
    assert not matches(replace(c, conclusion=c.conclusion[:-1]))


def test_identity_removal_requires_identical_intermediate_nodes() -> None:
    c = Contract((), ("|-", "A", "=", "B"), frozenset())
    leaves = (("a", ()), ("b", ()), ("c", ()), ("ab", ()), ("bc", ()))
    assert not list(returns({}, c, leaves + (("eqtri", (0, 1, 2, 3, 4)),)))
    _, term = next(returns({}, c, leaves + (("eqtri", (0, 1, 1, 3, 4)),)))
    assert term.proof == ("ab",)
    _, term = next(returns({}, c, leaves + (("eqtri", (0, 0, 1, 3, 4)),)))
    assert term.proof == ("bc",)


def test_stronger_or_shorter_can_be_rejected() -> None:
    p = Profile(3, (3,), 12, (2,))
    c = Cost(p, 18, frozenset(), frozenset({"ax"}))
    shorter = replace(c, operations=14)
    assert not _reasons(shorter, c, 15)
    assert _reasons(shorter, c, 14) == ["same_encoder"]
    for bad in (replace(p, work=13), replace(p, uses=(3,), work=1)):
        assert _reasons(replace(shorter, profile=bad), c, 15) == ["expanded_work"]
    assert _reasons(replace(shorter, profile=replace(p, distances=(5,))), c, 15) == [
        "height"
    ]
    assert _reasons(replace(shorter, axioms=frozenset({"new"})), c, 15) == [
        "new_axioms"
    ]


MINI = b"$c |- wff $. $v a $. wa $f wff a $. ${ h $e |- a $. id $p |- a $= h $. $}"


def test_checked_rpn_is_ordered() -> None:
    index = CostIndex.read(MINI)
    r = RPN(index.entries)
    f = leaf("wa", "wff", "a")
    h = leaf("h", "|-", "a")
    assert r("id", f, h).proof == ("wa", "h", "id")
    with pytest.raises(ValueError, match="type"):
        r("id", h, f)
    with pytest.raises(ValueError, match="expected"):
        r("id", f, leaf("bad", "|-", "b"))
    with pytest.raises(ValueError, match="absent"):
        r("missing")


def test_unsupported_input_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(ValueError, match="digest"):
        compile_duals(MINI, sha256="0" * 64)
    db = tmp_path / "db.mm"
    output = tmp_path / "after.mm"
    study = tmp_path / "study.mm"
    db.write_bytes(MINI)
    args = [
        "proof-cost",
        "dual",
        str(db),
        "--output",
        str(output),
        "--study",
        str(study),
    ]
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["mmverify"] and result["impact"]["edits"] == []
    assert output.read_bytes() == MINI and not study.read_bytes()
    assert result["study_operations"] == {}
    assert main(args) == 1
    assert "distinct" in capsys.readouterr().err
    assert output.read_bytes() == MINI


def test_compiler_snapshot_and_changed_row() -> None:
    """Syntax regression only. Kernel replay requires the full database.

    Ordered argument and conclusion strings come from set.mm (CC0)
    at 4117c0ced28d4395f52d6f28021dbd4e7ee37e20. These omit DV and proofs.
    """
    import hashlib
    from skfd.proof.lift_study import compile_example
    from skfd.proof._equivariant import _interpolate
    from skfd.proof._orbit_study import (
        averaged_support,
        fixed_challenges,
        pair_obstruction,
    )
    from skfd.proof._dual_sum import sum_proof
    from skfd.proof._dual_study import support_study, extension_study
    from skfd.proof._extraction import Layout
    from skfd.proof.cost import Entry
    from skfd.proof.slice import Hypothesis

    path = Path(__file__).parents[1] / "golden" / "dual-signatures.json"
    signatures = json.loads(path.read_bytes())
    db = {}
    stub = Cost(Profile(None, (), 0, ()), 0, frozenset(), frozenset())
    for label, items in signatures.items():
        hs = tuple(
            Hypothesis("$e" if s.startswith("|- ") else "$f", str(i), tuple(s.split()))
            for i, s in enumerate(items[:-1])
        )
        arity = sum(h.kind == "$e" for h in hs)
        shaped = replace(stub, profile=Profile(None, (None,) * arity, 0, (0,) * arity))
        db[label] = Entry(
            Contract(hs, tuple(items[-1].split()), frozenset()), shaped, None
        )
    r = RPN(db)
    layout = Layout(
        globals=[(0, Hypothesis("$f", "wph", ("wff", "ph")))]
        + [
            (
                j,
                Hypothesis(
                    "$f",
                    ("v" if v.islower() else "c") + v,
                    ("setvar" if v.islower() else "class", v),
                ),
            )
            for j, v in enumerate("xzvABCDPSTUGIMNVWXYZ", 1)
        ]
    )
    frame = template()
    proof = sum_proof(r, frame, tight=True)
    study = extension_study(r, layout) + support_study(r, frame, proof)
    assert (
        hashlib.sha256(study).hexdigest()
        == "7ee90003f5cf1296b48bae5ecceff54658311b5e9a471a630bf0acac61485389"
    )
    assert study.count(b"$p ") == 4 and b"$a " not in study
    extra = (
        pair_obstruction(r, layout)
        + fixed_challenges(r, layout)
        + averaged_support(r, layout)
    )
    assert (
        hashlib.sha256(extra).hexdigest()
        == "6248d48011f133a65599d6e1c5da775d8b2f24df714fe30cccfb7fbde1ca61b4"
    )
    assert extra.count(b"$p ") == 4 and b"$a " not in extra
    with pytest.raises(ValueError, match="variables"):
        fixed_challenges(r, Layout(globals=[]))
    chart = _interpolate(Q(-2), Q(2), Q(11, 5))
    report: dict[str, object] = {
        "reconstructions": {
            "a": dict(chart="nonzero_shell", scale="-1", prefix="legal"),
            "b": chart,
        }
    }
    _, unit = compile_example(report, r, layout)
    assert (
        hashlib.sha256(unit).hexdigest()
        == "513cffb2eadc70ca56bb7808fe56fc3b8ab88016e6f3eadb1943a3778dcb8da8"
    )
    assert unit.count(b"$p ") == 7 and b"$a " not in unit
    assert b"eliftgrid $p |- -. " in unit and b"eliftgrid." not in unit
    other = _interpolate(Q(-2), Q(2), Q(17, 8))
    _, generic = compile_example(
        {
            "reconstructions": {
                "a": dict(chart="nonzero_shell", scale="-1", prefix="legal"),
                "b": other,
            }
        },
        r,
        layout,
    )
    assert generic.count(b"$p ") == 6 and b"eliftgrid" not in generic
    chart["mixed_obstruction"] = {}
    with pytest.raises(ValueError, match="obstruction"):
        compile_example(report, r, layout)
    wrong = replace(
        frame, conclusion=tuple("3" if x == "2" else x for x in frame.conclusion)
    )
    with pytest.raises(ValueError, match="wrong exclusion"):
        sum_proof(r, wrong, tight=True)
    with pytest.raises(ValueError, match="verified side lemma"):
        sum_proof(r, frame, tight=False)
    db["1lt4"] = replace(
        db["1lt4"],
        contract=replace(db["1lt4"].contract, conclusion=("|-", "3", "<", "4")),
    )
    with pytest.raises(ValueError, match="mpbi"):
        sum_proof(r, frame, tight=True)
