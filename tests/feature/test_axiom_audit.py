from __future__ import annotations

import pytest

from skfd.verifier.axiom_audit import AuditError, audit

FOUNDATION = """
$c wff |- $.
$v x y $.
fx $f wff x $.
fy $f wff y $.
${ $d x y $. h $e |- y $. ax $a |- x $. $}
"""


def test_audit_preserves_frame_and_ignores_optional_float() -> None:
    renamed = FOUNDATION.replace(" x", " a").replace(" y", " b").replace("fx ", "f1 ")
    renamed = renamed.replace("f1 $f", "$v aux $. f0 $f wff aux $. f1 $f")
    candidate = renamed + " result $p wff a $= f1 $. "
    assert audit(candidate, FOUNDATION) == 1


@pytest.mark.parametrize(
    "before,after",
    [
        ("$d x y $.", ""),
        ("h $e |- y $.", ""),
        ("|- x $.", "|- y $."),
        ("fy $f wff", "fy $f |-"),
        ("h $e |- y", "h $e |- x"),
        ("fx $f wff x $.\nfy $f wff y", "fy $f wff y $.\nfx $f wff x"),
        ("ax $a", "other $a"),
        ("ax $a", "extra $a |- x $. ax $a"),
        ("h $e", "dup $f wff y $. h $e"),
        ("h $e |- y", "h $e |- undeclared"),
        ("fy $f wff y $.", ""),
        ("$}", ""),
        ("$}", "$} $}"),
        ("ax $a |- x $.", ""),
        ("$}", "$} $[ extra.mm $]"),
        ("$}", "$} $( DEV_STUBBED $)"),
        ("$}", "$} t $p |- x $= ( ax ) A? $."),
    ],
)
def test_audit_rejects_changed_or_malformed_frames(before: str, after: str) -> None:
    with pytest.raises(AuditError):
        audit(FOUNDATION.replace(before, after), FOUNDATION)


def test_scope_exit_and_comments() -> None:
    text = FOUNDATION + "${ $v z $. fz $f wff z $. $} $( rogue $a |- x $. $)"
    assert audit(text, FOUNDATION) == 1
    with pytest.raises(AuditError):
        audit(text + " h2 $e |- z $. ", FOUNDATION)


def test_float_needed_only_by_essential_keeps_its_position() -> None:
    reference = FOUNDATION.replace("fy $f wff y $.", "first $e |- x $. fy $f wff y $.")
    optional = reference.replace(
        "first $e", "$v z $. fz $f wff z $. $d z x $. first $e"
    )
    assert audit(optional, reference) == 1
    reordered = reference.replace(
        "first $e |- x $. fy $f wff y $.", "fy $f wff y $. first $e |- x $."
    )
    with pytest.raises(AuditError, match="changed axiom frame: ax"):
        audit(reordered, reference)


def test_scope_allows_reuse_of_variable_with_new_float() -> None:
    text = FOUNDATION + "${ $v z $. f1 $f wff z $. $} ${ $v z $. f2 $f |- z $. $}"
    assert audit(text, FOUNDATION) == 1


@pytest.mark.parametrize(
    "addition", ["$( open", "$)", "$d x x $.", "$c wff $.", "fx $e |- x $."]
)
def test_malformed_declarations_fail_closed(addition: str) -> None:
    with pytest.raises(AuditError):
        audit(FOUNDATION + addition, FOUNDATION)


def test_policy_is_an_independent_declaration_file() -> None:
    with pytest.raises(AuditError):
        audit(FOUNDATION, FOUNDATION + "t $p wff x $= fx $.")
