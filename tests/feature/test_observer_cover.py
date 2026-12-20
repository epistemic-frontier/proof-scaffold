"""Covers, scalar descent, partial observations and conditional proof production."""

from __future__ import annotations
from pathlib import Path
from dataclasses import replace
import json
import pytest

from skfd.proof._dual_rpn import RPN
from skfd.proof.observer_cover import (
    Cell,
    Rule,
    Action,
    cyclic_lift,
    orbit_cover,
    potential,
    solve,
    step,
)
from skfd.proof.observer_input import inspect, positive13
from skfd.proof.observer_models import phases
from skfd.proof.observer_study import compile_unit
from skfd.proof.rigidity import find
from skfd.proof.slice import Contract, Hypothesis
from skfd.proof.cost import Entry, Cost, Profile


def test_union_and_survival() -> None:
    a, b = Cell("o", "a", 3, 2), Cell("o", "b", 3, 2)
    c = Cell("p", "b")
    assert potential([a, b, c]) == 7
    down = replace(a, rank=2)
    close = Rule("terminal", "close", frozenset({1}), "branch-1")
    assert step([a, b], [down, b], [0, 1], close)["strict"] is False
    assert step([a, b], [down], [0], close)["after"] == 4
    for xs, ids in [([b], [1]), ([c], [0]), ([a], [3]), ([replace(a, rank=4)], [0])]:
        with pytest.raises(ValueError):
            step([a, b], xs, ids, close)
    with pytest.raises(ValueError):
        potential([b, replace(b, weight=7)])
    with pytest.raises(ValueError):
        step([a, b], [a], [0], replace(close, kind="frame"))
    with pytest.raises(ValueError):
        potential([replace(a, rank=0)])


def test_section_is_stronger_than_a_cover() -> None:
    cells = [Cell(str(i), str(i)) for i in range(4)]
    rows = [
        Rule("a", "frame", frozenset([1, 3]), "a"),
        Rule("b", "frame", frozenset([2, 3]), "b"),
        Rule("final", "close", frozenset([0]), "both-zero"),
    ]
    swap = Action("swap", (0, 2, 1, 3), (1, 0, 2))
    x = solve(cells, rows, [0, 2], [swap])
    assert x["status"] == "covered" and x["overlap"] == 1
    assert x["assigned_terminal_residual"] == 3
    assert x["equivariance"] == dict(
        status="obstructed", representative="3", choices=["a", "b"]
    )
    assert solve(cells, rows, [0], [swap])["missing"] == [0]
    merged = [replace(c, seen="s") if i in (1, 2) else c for i, c in enumerate(cells)]
    assert solve(merged, rows, [0, 2], [swap])["status"] == "indistinguishable"
    assert solve(cells, rows, [0, 2], [swap], budget=1)["status"] == "budget_exhausted"
    bad = [
        Action("partial", (0, 2, 1, 1), swap.rules),
        Action("wrong", swap.cells, (0, 1, 2)),
    ]
    assert solve(cells, rows, [0, 2], bad)["rejected"] == dict(
        partial="not_bijective", wrong="guard_not_covariant"
    )
    with pytest.raises(ValueError):
        solve(cells, [*rows[:2], replace(rows[2], evidence="")], [0, 2], [swap])
    cells[2] = replace(cells[2], rank=2)
    assert solve(cells, rows, [0, 2], [swap])["rejected"] == {
        "swap": "weight_or_rank_changed"
    }


def test_orbit_and_lift() -> None:
    cells = [Cell(str(i), str(i)) for i in range(6)]
    rule = Rule("pair", "frame", frozenset({0, 3}), "cyclic")
    p = (1, 2, 3, 4, 5, 0)
    assert orbit_cover(cells, rule, {"s": p})["objective"] == [3, 1, 1, 6]
    assert cyclic_lift(6, 3, {"s": (p, 1)})["sheets"] == 1
    assert cyclic_lift(6, 9, {"s": (p, 1)})["sheets"] == 3
    with pytest.raises(ValueError):
        cyclic_lift(3, 3, {"s": ((0, 2, 1), 1)})
    with pytest.raises(ValueError):
        orbit_cover(cells, rule, {"s": (1, 0)})
    # Two generators really are needed to reach all four positions.
    k = orbit_cover(
        cells[:4],
        replace(rule, support=frozenset({0})),
        {"a": (1, 0, 3, 2), "b": (2, 3, 0, 1)},
    )
    assert k["generators"] == ["a", "b"]


def test_phases() -> None:
    assert phases(2)["missing"] == [6, 18]
    assert phases(2, boundary="axis")["assigned_terminal_residual"] == 22
    assert phases(2, boundary="closed")["objective"] == [2, 1, 2, 26]
    assert phases(4)["objective"] == [4, 1, 4, 44]
    assert phases(6)["generators"] == ["turn:2/6"]
    assert phases(12)["generators"] == ["turn:4/12"]
    with pytest.raises(ValueError):
        phases(4, boundary="axis")


def test_models_and_input() -> None:
    assert inspect(b'{"schema":"skfd.phases.v1","order":3,"boundary":"strict"}')[
        "objective"
    ] == [3, 1, 3, 33]
    assert (
        inspect(
            b'{"schema":"skfd.guard-orbit.v1","rows":["a","b"],"support":[0],"turns":{"s":[1,0]},"kind":"frame","evidence":"ok"}'
        )["status"]
        == "covered"
    )
    assert (
        inspect(
            b'{"schema":"skfd.cyclic-lift.v1","size":2,"modulus":3,"moves":{"s":[[1,0],1]}}'
        )["sheets"]
        == 3
    )
    assert (
        inspect(
            b'{"schema":"skfd.cover-input.v1","cells":[["a","x",3,4],["a","y",3,4]],"rules":[["f","frame",[0],"e1"],["g","frame",[1],"e2"]],"actions":[["s",[1,0],[1,0],1]],"seeds":[0]}'
        )["potential"]
        == 12
    )
    t = (28731, 4394, 28393)
    x = positive13([t, (985128, 74867, 1)])
    assert x["missing_without_swap"] == [1]
    y = inspect(
        b'{"schema":"skfd.positive13.v1","triples":[[28731,4394,28393],[985128,74867,1]]}'
    )
    assert y == x
    r = x["result"]
    assert (
        isinstance(r, dict)
        and r["potential"] == 2
        and r["assigned_terminal_residual"] == 0
    )
    for invalid in [[t, t], [(28731, 28393, 4394)], []]:
        with pytest.raises(ValueError):
            positive13(invalid)
    for raw in (
        b'{"a":1,"a":1}',
        b'{"schema":"skfd.phases.v1","order":true,"boundary":"strict"}',
        b"{}",
    ):
        with pytest.raises(ValueError):
            inspect(raw)


def test_conditional_producer() -> None:
    raw = json.loads(
        (Path(__file__).parents[1] / "golden" / "observer-signatures.json").read_bytes()
    )
    stub = Cost(Profile(None, (), 0, ()), 0, frozenset(), frozenset())
    entries = {}
    for k, item in raw.items():
        hs = tuple(
            Hypothesis("$e" if s.startswith("|- ") else "$f", str(i), tuple(s.split()))
            for i, s in enumerate(item["hypotheses"])
        )
        contract = Contract(
            hs,
            tuple(item["statement"].split()),
            frozenset((x, y) for x, y in item["dv"]),
        )
        entries[k] = Entry(contract, stub, "test")
    a = find((k, v.contract) for k, v in entries.items())
    from skfd.proof.observer_models import focus

    info, available = focus((), a, entries)
    assert info["anchors"] == ["test_equal_lifts"] and available == {"test_equal_lifts"}
    unit = compile_unit(RPN(entries), a)
    assert unit.count(b"$p ") == 3 and b"$a " not in unit and b"?" not in unit
    assert unit.count(b"test_equal_lifts") == 2
    with pytest.raises(ValueError):
        compile_unit(RPN(entries), find([]))
    del entries["sq11"]
    with pytest.raises(ValueError):
        compile_unit(RPN(entries), a)


def test_quotient_must_commute_with_transport() -> None:
    from skfd.proof.observer_models import _ties

    res = _ties("p", "q", "swap")
    for name, status in (
        ("equivariance", "obstructed"),
        ("value_equivariance", "exists"),
    ):
        val = res[name]
        assert isinstance(val, dict) and val["status"] == status
    rows = [Cell(str(i), str(i)) for i in range(4)]
    rules = [
        Rule("a", "frame", frozenset([0, 1, 2]), "A"),
        Rule("b", "frame", frozenset([1, 2, 3]), "B"),
    ]
    swap = Action("swap", (3, 2, 1, 0), (1, 0))
    keys = {r.seen: ("a", "a" if r.seen == "1" else "b") for r in rows}
    bad = solve(rows, rules, [0], [swap], frame_keys=keys)
    assert bad["value_equivariance"] == dict(
        status="incompatible_frame_equality", generator="swap"
    )
    with pytest.raises(ValueError):
        solve(rows, rules, [0], [swap], frame_keys={})


def test_noncommuting_flip_repair() -> None:
    from skfd.proof.observer_cover import three_phase

    x = inspect(b'{"schema":"skfd.three-phase-input.v1","j":[0,2,1],"r":[1,2,0]}')
    assert x["section_count"] == 6 and x["min_sheets"] == 1
    y = three_phase((0,), (0,))
    assert y["section_count"] == 0 and y["min_sheets"] == 3
    for pair in [((0, 1), (1, 0)), ((0, 1), (0, 1))]:
        with pytest.raises(ValueError):
            three_phase(*pair)


def test_no_context_no_observer_edits() -> None:
    from skfd.proof.extract import extract

    raw = b"$c wff |- $. $v p $. wp $f wff p $. ax $a |- p $. th $p |- p $= wp ax $."
    x = extract(raw, minimum=1, observer_lemmas=True)
    assert x.data == raw and x.report["eligible_proofs"] == 0
    assert x.report["observer"] == dict(anchors=[], pool=[], covers=[])
    with pytest.raises(ValueError):
        extract(raw, minimum=1, infer_scopes=True, observer_lemmas=True)
    with pytest.raises(ValueError):
        extract(raw, minimum=2, observer_lemmas=True)
