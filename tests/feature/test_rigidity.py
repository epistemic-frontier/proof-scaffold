"""Rigidity of lifts and of normalized disk pairs, with refusal controls."""

from __future__ import annotations
from dataclasses import replace
from fractions import Fraction as Q
from itertools import combinations, product
from pathlib import Path
import json

import pytest
from skfd.proof._dual_rpn import RPN
from skfd.proof.cost import Cost, Entry, Profile
from skfd.proof.rigidity import find, identify
from skfd.proof.rigidity_study import compile_unit, experiment
from skfd.proof.rigidity_tower import layer, tower, collision, separate, phase_bound
from skfd.proof.slice import Contract, Hypothesis
from skfd.proof.scopes import discover


def fixture() -> dict[str, Entry]:
    rows = json.loads(
        (Path(__file__).parents[1] / "golden" / "rigidity-signatures.json").read_bytes()
    )
    stub = Cost(Profile(None, (), 0, ()), 0, frozenset(), frozenset())
    db = {}
    for k, r in rows.items():
        hs = tuple(
            Hypothesis(
                "$e" if line.startswith("|- ") else "$f", str(i), tuple(line.split())
            )
            for i, line in enumerate(r["hypotheses"])
        )
        c = Contract(
            hs, tuple(r["statement"].split()), frozenset((x, y) for x, y in r["dv"])
        )
        db[k] = Entry(c, stub, "test")
    return db


def test_rule_selection_and_negative_frames() -> None:
    db = fixture()
    fs = [(k, e.contract) for k, e in db.items()]
    a = find(fs)
    assert len(a.hits) == 5
    assert discover(fs, "test").describe()["rigidity"] == a.describe()
    unit = compile_unit(RPN(db), a)
    assert unit.count(b"$p ") == 2 and b"$a " not in unit
    assert b"rule_equal_lifts $." in unit and unit.count(b"rule_maximal_onto") == 2
    for k, (role, _) in a.hits.items():
        c = db[k].contract

        def renamed(f: tuple[str, ...]) -> tuple[str, ...]:
            return tuple("theta" if x == "ph" else x for x in f)

        changed = Contract(
            tuple(replace(h, formula=renamed(h.formula)) for h in c.hypotheses),
            renamed(c.conclusion),
            frozenset(
                ("theta" if x == "ph" else x, "theta" if y == "ph" else y)
                for x, y in c.disjoint
            ),
        )
        assert find([("anon", changed)]).roles() == {role: ["anon"]}
        for i, h in enumerate(c.hypotheses):
            assert (
                identify(
                    replace(c, hypotheses=c.hypotheses[:i] + c.hypotheses[i + 1 :])
                )
                is None
            )
        if c.disjoint:
            assert identify(replace(c, disjoint=frozenset())) is None
        first, *tail = c.hypotheses
        assert (
            identify(
                replace(
                    c,
                    hypotheses=(
                        replace(first, formula=("other", first.formula[1])),
                        *tail,
                    ),
                )
            )
            is None
        )
    with pytest.raises(ValueError, match="maximal_onto"):
        compile_unit(RPN(db), find([(k, c) for k, c in fs if k != "rule_maximal_onto"]))
    with pytest.raises(ValueError, match="equal_lifts"):
        compile_unit(RPN(db), find([*fs, ("clone", db["rule_equal_lifts"].contract)]))


def test_first_join_depends_on_all_inputs() -> None:
    db = fixture()
    a = find((k, e.contract) for k, e in db.items())
    e = db["wi"]
    db["early"] = replace(
        e,
        cost=replace(e.cost, dependencies=frozenset(a.hits) - {"rule_pointed_unique"}),
    )
    db["join"] = replace(
        e,
        cost=replace(e.cost, dependencies=frozenset({"early", "rule_pointed_unique"})),
    )
    db["root"] = replace(e, cost=replace(e.cost, dependencies=frozenset({"join"})))
    info, pool = a.corridor(db, "root")
    assert info["joins"] == ["join"] and "root" not in pool
    assert a.corridor(db, "early")[1] == ()


def test_separators_against_brute_force() -> None:
    assert separate([]) == {"status": "empty"}
    assert separate([()])["minimum"] == 0
    assert separate([(0,) * 17])["status"] == "unknown"
    table = list(product((-1, 1), repeat=3))
    for n in range(1, 9):
        for rows in combinations(table, n):
            best = min(
                i
                for i in range(4)
                for q in combinations(range(3), i)
                if len({tuple(r[k] for k in q) for r in rows}) == n
            )
            assert separate(rows)["minimum"] == best
    assert separate([r[:-1] for r in table])["status"] == "collision"


def test_exact_transition_and_guarded_resolution() -> None:
    r, x = Q(1, 4), Q(1, 8)
    slacks = (Q(1, 4), Q(1, 16), Q(1, 256), Q(1, 65536), Q(0))
    info = experiment(r, x, slacks, 2)
    assert info["first_finite"] == 4 and info["first_certified_resolution"] == 3
    assert tower(r, x, slacks[:-1])["first_finite"] is None
    assert tower(Q(1), x, slacks)["first_finite"] == 0
    for m in (x, x / r):
        assert layer(r, x, m, m)["minimum"] == 1
        assert layer(r, x, m, m, phase_pinned=True)["minimum"] == 0
    assert (
        layer(r, x, Q(1, 4), Q(1, 4), phase_pinned=True)["status"]
        == "no_finite_separator"
    )
    assert layer(r, x, Q(3, 4), Q(1))["status"] == "empty"
    assert phase_bound(Q(1, 2), slacks[3], Q(1, 2), Q(1, 100))["back"] == "1/2731"
    assert phase_bound(Q(1, 2), slacks[3], Q(1, 2), Q(0))["status"] == "unknown"
    assert phase_bound(Q(1, 2), slacks[0], Q(1, 2), Q(1))["status"] == "zero_probes"
    with pytest.raises(ValueError):
        tower(r, x, slacks[::-1])
    with pytest.raises(ValueError):
        tower(r, Q(0), slacks)
    with pytest.raises(ValueError):
        collision(r, x, x / r)
    with pytest.raises(ValueError):
        collision(r, x, Q(1, 4), forward=[(r, Q(0))])


def test_exact_collision_for_joint_jets() -> None:
    r, x = Q(1, 4), Q(1, 8)
    for m in (x + Q(1, 10**12), Q(5, 16), x / r - Q(1, 10**12)):
        c = x / m
        for d in (0, 2, 7):
            w = collision(r, x, m, forward=[(x, x)], back=[(Q(0), Q(1, 2))], jets=d)
            roots = w["roots"]
            assert isinstance(roots, list)
            assert {tuple(map(Q, p)) for p in roots} == {
                (0, 0),
                (m, 0),
                (m, m),
                (0, Q(1, 2)),
            }
            n = 4 * (d + 1)
            assert w["degree"] == n and w["multiplicity"] == d + 1
            b = ((1 + m) * (1 + 2 * m) * Q(3, 2)) ** (d + 1)
            assert w["bound"] == str(b)
            assert 0 < Q(str(w["epsilon"])) * b < min(1 - c, c - r, c / n)
            y = Q(str(w["different_at_return"]))
            assert 0 < c * y < r and y != m


def test_off_center_chart_recovers_inner_and_outer_points() -> None:
    from skfd.proof.rigidity_tower import maximum_modulus

    r, a, x = Q(1, 2), Q(1, 4), Q(1, 4)
    assert maximum_modulus(r, x, a) == Q(1, 2)
    for m in (Q(3, 8), Q(1, 2) - Q(1, 10**18)):
        w = collision(r, x, m, center=a, forward=[(x, Q(0))], jets=4)
        b, d, c, q, y, z = (
            Q(str(w[k]))
            for k in (
                "chart_radius",
                "chart_center",
                "c",
                "source_image_bound",
                "different_at_return",
                "different_at_forward",
            )
        )
        assert 0 < d < a and q < c < 1
        assert b * x / (b * b - d * d + d * x) == m * c
        assert b * z / (b * b - d * d + d * z) == y * c
        assert abs(z - a) < r and 0 < y < m
        assert w["degree"] == 10
    with pytest.raises(ValueError):
        maximum_modulus(Q(3, 4), x, a)
