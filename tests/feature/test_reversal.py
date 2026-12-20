"""Structural, semantic and typed negative controls for rule reversal."""

from __future__ import annotations

from dataclasses import replace
from itertools import permutations, product
from typing import cast

import pytest
from skfd.proof.premise_reversal import hints, infer, study
from skfd.proof.reversal import Graph, compose, involutions
from skfd.proof.reverse_rules import identify, signs, tag_permutation
from skfd.proof.slice import Contract, Hypothesis


def _rule(variables: str, target: str, *hypotheses: str) -> Contract:
    hs = tuple(Hypothesis("$f", "w" + t, ("wff", t)) for t in variables)
    es = tuple(
        Hypothesis("$e", str(i), ("|-", *h.split())) for i, h in enumerate(hypotheses)
    )
    return Contract(hs + es, ("|-", *target.split()), frozenset())


def test_profiles_against_permutations() -> None:
    turn = (1, 0, 2)
    invol = [
        p for p in permutations(range(4)) if all(p[j] == i for i, j in enumerate(p))
    ]
    for raw in product((False, True), repeat=12):
        rows = [raw[i : i + 4] for i in range(0, 12, 4)]
        expected = [
            p
            for p in invol
            if all(
                rows[i][j] == rows[t][s]
                for i, t in enumerate(turn)
                for j, s in enumerate(p)
            )
        ]
        got = involutions(rows, turn)
        assert got["count"] == len(expected)
        samples = cast(list[list[int]], got.get("examples", []))
        assert len({tuple(x) for x in samples}) == min(2, len(expected))
        assert all(tuple(x) in expected for x in samples)
    assert involutions([(True,) * 5], (0,))["count"] == 26
    for p in [(1, 2, 0), (0, 1), (1, 1, 1)]:
        with pytest.raises(ValueError):
            involutions([(True,)] * 3, p)
    with pytest.raises(ValueError):
        involutions([(True,), (False, True)], (1, 0))


def test_order_derived_from_obligations() -> None:
    c = _rule("pqr", r"( ( p \/ q ) -> r )", "( q -> r )", "( p -> r )")
    rule = identify(c)
    assert rule and tag_permutation(rule) == (1, 0)
    assert identify(replace(c, disjoint=frozenset({("p", "r")}))) is None
    assert infer(_rule("pq", "( p -> q )", "p", "q")) == ()
    assert (
        identify(_rule("pqr", r"( ( p \/ q ) -> r )", "( p -> r )", "( p -> r )"))
        is None
    )


def test_hidden_reversal() -> None:
    c = _rule("axyd", "( a <-> d )", "( a <-> x )", "( x <-> y )", "( y <-> d )")
    fixed = infer(c, lift=False)
    assert fixed and len(fixed) == 1 and fixed[0].mode == "joint_only"
    candidates = infer(c)
    assert candidates and any(
        m.truth.get("examples") == [[2, 1, 0]] and m.rename["x"] == "y"
        for m in candidates
    )
    assert hints(c)[0]["rename"] == dict(a="d", x="y", y="x", d="a")


def test_noncoordinate_actions_and_failures() -> None:
    c = _rule("puq", r"( p \/ q )", r"( -. u \/ q )", r"( p \/ u )")
    assert hints(c)[0]["private_terms"] == {"u": ("-.", "u")}
    c = _rule("puqr", "( r -> ( p <-> q ) )", "( p <-> u )", "( r -> ( u <-> q ) )")
    assert hints(c)[0]["transport"] == "conditional"
    c = _rule("puqr", r"( ( p /\ q ) -> r )", "( p -> ( u -> r ) )", "( q -> u )")
    assert hints(c)[0]["transport"] == "lossy"
    c = _rule("pqrs", r"( ( p \/ q ) -> ( r \/ s ) )", "( p -> r )", "( q -> s )")
    assert sorted(
        x["transport"] for x in hints(c) if isinstance(x["transport"], str)
    ) == ["empty_target", "empty_target", "literal"]


def test_small_verified_study() -> None:
    data = rb"""
    $c wff |- ( ) /\ $.
    $v a b $.
    fa $f wff a $. fb $f wff b $.
    wa $a wff ( a /\ b ) $.
    ${ ea $e |- a $. eb $e |- b $.
       intro $a |- ( a /\ b ) $.
       example $p |- ( a /\ b ) $= fa fb ea eb intro $.
    $}
    """
    info, unit = study(data)
    assert info["mmverify"] and info["appended"] == 1
    assert b"|- ( b /\\ a )" in unit
    assert b"fb fa rvmirror1.2 rvmirror1.1 example" in unit
    with pytest.raises(ValueError):
        study(data + unit)


def test_affine_projective_and_interval() -> None:
    g = Graph.parse(
        tuple("P = ( ( ( 1 - u ) x. X ) + ( u x. Y ) )".split()),
        ("P", "X", "Y"),
        "u",
        "interval",
    )
    actions = g.actions()
    assert [a.matrix for a in actions if a.rejection is None] == [
        (1, 0, 0, 1),
        (1, -1, 0, -1),
    ]
    assert sum(a.rejection == "pole_on_interval" for a in actions) == 4
    table = {a.order: a.matrix for a in replace(g, carrier="projective").actions()}
    for p, a in table.items():
        for q, b in table.items():
            assert a and b and compose(b, a) == table[tuple(p[i] for i in q)]
    # An asymmetric perturbation must not be matched by interpolation.
    changed = Graph.parse(
        tuple("P = ( X + ( u x. ( Y x. Y ) ) )".split()), g.slots, "u", "interval"
    )
    assert changed.actions()[1].rejection == "outside_span"


def test_multiplier_and_signs() -> None:
    g = Graph.parse(tuple("F = ( u x. H )".split()), ("F", "H"), "u", "nonzero")
    assert g.actions()[1].matrix == (0, 1, 1, 0)
    assert replace(g, carrier="scalar").actions()[1].rejection == "finite_pole"
    assert signs({}) is None
    for bad in ["F = H", "F = ( u x. u )", "F = ( H / u )", "F = u )", "F = ( u ` 1 )"]:
        with pytest.raises(ValueError):
            Graph.parse(tuple(bad.split()), g.slots, "u", "scalar")
    with pytest.raises(ValueError):
        Graph.parse(("u", "=", "1"), g.slots, "u", "scalar").actions()


def test_shared_binder_and_dv() -> None:
    body = r"|- ( ( P e. ( EE ` M ) /\ X e. ( EE ` M ) /\ Y e. ( EE ` M ) ) -> ( P Btwn <. X , Y >. <-> E. u e. ( 0 [,] 1 ) A. j e. ( 1 ... M ) ( P ` j ) = ( ( ( 1 - u ) x. ( X ` j ) ) + ( u x. ( Y ` j ) ) ) ) )"
    hs = tuple(
        Hypothesis("$f", "f" + x, ("class" if x.isupper() else "setvar", x))
        for x in "PXMYju"
    )
    dv = frozenset((x, j) for x in "PXYM" for j in "ju") | {("j", "u")}
    c = Contract(hs, tuple(body.split()), dv)
    r = identify(c)
    assert r and r.change((0, 2, 1)) == (1, -1, 0, -1)
    with pytest.raises(ValueError):
        r.change((1, 0, 2))
    assert identify(replace(c, disjoint=dv - {("j", "u")})) is None
    for bad in (
        body.replace("E. u", "A. u"),
        body.replace("Y ` j", "Y ` u"),
        body.replace("A. j", "E. j"),
    ):
        assert identify(replace(c, conclusion=tuple(bad.split()))) is None
