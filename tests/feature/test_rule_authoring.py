from __future__ import annotations

import hashlib
from dataclasses import asdict

import pytest

from skfd.proof import RuleApplicationError, TheoremSlice, apply_rule

SOURCE = b"""
$c wff |- pair $. $v x y z $. fx $f wff x $. fy $f wff y $.
${ fz $f wff z $. $d x z $. join $a wff x pair z $. $}
${ hx $e wff x $. lift $a |- x $. $}
identity $p wff x $= ( ) A $.
${ $d x y $. goal $p |- x pair y $= ( join lift ) ABCZED $. $}
later $a wff y $.
"""


def context(references: tuple[str, ...], data: bytes = SOURCE) -> TheoremSlice:
    return TheoremSlice.for_authoring(
        data,
        "goal",
        verified_sha256=hashlib.sha256(data).hexdigest(),
        references=references,
    )


def test_read_contracts_and_apply_rules_in_declaration_order() -> None:
    env = context(("lift", "identity", "fx", "join", "join"))
    assert env.proof == ()
    assert set(env.imports) == {"identity", "join", "lift"}
    assert set(env.hypotheses) == {"fx", "fy"}
    assert [h.label for h in env.imports["join"].hypotheses] == ["fx", "fz"]
    assert env.imports["join"].disjoint == {("x", "z")}
    x = apply_rule(env, "fx")
    y = apply_rule(env, "fy")
    pair = apply_rule(env, "join", [x, y])
    args = [list(pair), list(pair)]
    assert apply_rule(env, "lift", args) == env.conclusion
    assert args == [list(pair), list(pair)]
    assert apply_rule(env, "identity", [x]) == x


def test_authoring_has_only_requested_imports_for_normal_or_compressed_proofs() -> None:
    normal = SOURCE.replace(b"( join lift ) ABCZED", b"fx fy join fx fy join lift")
    assert context(("identity",)).imports == context(("identity",), normal).imports
    assert set(context(("identity",)).imports) == {"identity"}
    assert context(()).imports == {}


def test_pinned_base_and_visibility() -> None:
    with pytest.raises(ValueError, match="digest mismatch"):
        TheoremSlice.for_authoring(SOURCE, "goal", verified_sha256="wrong")
    with pytest.raises(ValueError, match="development stub"):
        context((), b"$( DEV_STUBBED $) " + SOURCE)
    with pytest.raises(ValueError, match="unknown theorem"):
        TheoremSlice.for_authoring(
            SOURCE, "absent", verified_sha256=hashlib.sha256(SOURCE).hexdigest()
        )
    with pytest.raises(ValueError, match=r"fz.*goal.*later.*missing"):
        context(("later", "fz", "goal", "missing"))


@pytest.mark.parametrize(
    ("label", "arguments", "code"),
    [
        ("later", [], "invisible_reference"),
        ("fx", [["wff", "x"]], "excess_operands"),
        ("join", [["wff", "x"]], "stack_underflow"),
        ("join", [["wff", "x"], ["wff", "y"], ["wff", "y"]], "excess_operands"),
        ("join", [["wff", "x"], ["wff", "x"]], "disjoint_violation"),
        ("identity", [[]], "floating_type"),
        ("identity", [["|-", "x"]], "floating_type"),
        ("lift", [["wff", "x"], ["wff", "y"]], "essential_mismatch"),
    ],
)
def test_single_step_diagnostic(
    label: str, arguments: list[list[str]], code: str
) -> None:
    env = context(("identity", "join", "lift"))
    before = [arg.copy() for arg in arguments]
    with pytest.raises(RuleApplicationError) as failure:
        apply_rule(env, label, arguments, offset=17)
    diagnostic = asdict(failure.value.diagnostic)
    assert (diagnostic["code"], diagnostic["rule"], diagnostic["offset"]) == (
        code,
        label,
        17,
    )
    if code in {"stack_underflow", "excess_operands"}:
        assert diagnostic["actual"] == (str(len(arguments)),)
    assert arguments == before
