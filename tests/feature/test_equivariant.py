"""Reconstruction, loss of dependence and exact reuse on small verified graphs."""

from __future__ import annotations

from copy import deepcopy
from fractions import Fraction as Q
from itertools import product
from pathlib import Path
import json
import pytest

from skfd.cli import main
from skfd.proof._equivariant import solve, axis_lift, antipodes
from skfd.proof._extraction import Layout, Collector, expand_equal, splice
from skfd.proof._lift_rules import propose, match
from skfd.proof._scope_syntax import Call
from skfd.proof.lift_study import invariant
from skfd.proof.cost import CostIndex


def test_solve_nonunique_and_impossible() -> None:
    o, z = Q(1), Q()
    under = solve(((o, z, o), (o, z, o)), (o, o))
    assert under.coefficients == (o, z, z) and under.dual is None
    blocked = solve(((o, o), (2 * o, 2 * o)), (o, z))
    assert blocked.coefficients is None and blocked.dual == (2, -1)
    with pytest.raises(ValueError, match="columns"):
        solve(((o,), (z, z)), (o, z))
    with pytest.raises(ValueError, match="size"):
        solve((), ())


def test_antipodal_table_and_nonzero_condition() -> None:
    a, b = (Q(-1), Q(-2)), (Q(1), Q(2))
    ans = antipodes(a, b, False)
    assert ans["scale"] == "-1" and ans["prefix"] == "legal"
    assert antipodes(b, a, True)["prefix"] == "blocked"
    with pytest.raises(ValueError):
        antipodes(a, a, True)


def rays(a: int, low: int) -> list[list[Call]]:
    p = (Q(a), Q(a))
    return [[(p, (Q(low), Q(a)), 0)], [(p, (Q(a), Q(low)), 1)]]


def test_joint_chart_and_dual_have_distinct_claims() -> None:
    z = Q(0), Q(0)
    for square, a, low in ((9, -2, 2), (16, -1, 2), (25, -3, 0), (36, 1, 4)):
        problem = rays(a, low)
        # The origin may itself be a feasible join. This must not suppress
        # the structural obstruction to a common earlier choice.
        fit = axis_lift(square, problem, z)
        assert fit and fit["matching"] == [0, 1]
        assert fit["products"] == [["B", "s"], ["C", "t"]]
        d = json.loads(json.dumps(fit))
        lo, hi = map(Q, d["nodes"])
        assert lo == low and hi > lo and hi**2 + a * a < square
        for name, n in (("prefix_obstruction", 2), ("mixed_obstruction", 4)):
            terms = d[name]["terms"]
            assert len(terms) == n
            balance: dict[tuple[str, ...], int] = {}
            for item in terms:
                x = tuple(item["point"])
                for tag in (("prefix", *x[:2]), ("weights", *x[2:])):
                    balance[tag] = balance.get(tag, 0) + item["weight"]
            assert all(not v for k, v in balance.items() if k[0] == "prefix" or n == 4)
            assert sum(q["weight"] * Q(q["value"]) for q in terms) == hi - lo
        orbit = invariant(fit)
        assert orbit["mean_gap"] == str(hi - lo) and orbit["orbit_sum"] == str(
            2 * (hi - lo)
        )
        for b, c, s in product(
            (lo, hi, (lo + hi) / 2), (lo, hi), (Q(0), Q(1, 3), Q(1))
        ):
            t = 1 - s
            candidate = s * b + t * c
            assert candidate >= lo and candidate**2 + a * a < square
            assert (s * b + t * a + s * a + t * c) / 2 == (candidate + a) / 2
        bad = deepcopy(d)
        bad["prefix_obstruction"]["terms"][0]["weight"] *= -1
        with pytest.raises(ValueError, match="orbit"):
            invariant(bad)
        assert axis_lift(square, problem, (Q(1), Q())) is None
        rev: list[list[Call]] = [
            [(0, problem[1][0][1], problem[1][0][0])],
            [(1, problem[0][0][1], problem[0][0][0])],
        ]
        swapped = axis_lift(square, rev, z)
        assert swapped and swapped["endpoint_slots"] == [1, 0]
    assert axis_lift(8, rays(-2, 2), z) is None
    assert axis_lift(9, [[], []], z) is None
    assert axis_lift(9, [rays(-2, 2)[0]] * 2, z) is None
    assert axis_lift(16, rays(-2, -1), z) is None
    assert axis_lift(9, rays(1, 1), z) is None


def fixture() -> bytes:
    return b"""$c |- wff $. $v a $. wa $f wff a $.
    ${ h $e |- a $. id $a |- a $. $}
    ${ h1 $e |- a $. outer $p |- a $= wa wa wa wa h1 id id id id $. $}
    ${ h2 $e |- a $. $( A local theorem. $) general $p |- a $= wa wa wa h2 id id id $. $}"""


def test_reschedule_by_exact_inlining() -> None:
    data = fixture()
    source = Collector()
    ix = CostIndex._checked(data, None, source)
    graphs = source.graphs
    layout = Layout.scan(data)
    plan = propose(data, ix, layout, graphs, {"disk": ("outer", "general")})
    assert plan.helpers == {"outer": "general"} and plan.trials["outer"]["moved"]
    smaller = splice(data, plan.edits)
    assert smaller.index(b"general $p") < smaller.index(b"outer $p")
    reader = Collector()
    after = CostIndex._checked(smaller, None, reader)
    assert after.operations < ix.operations
    assert expand_equal(
        graphs["outer"],
        reader.graphs["outer"],
        {"general": (("wa", "h2"), reader.graphs["general"])},
    )
    cap = ix.entries["general"].contract
    assert match(graphs["outer"], graphs["general"], 0, cap) is None
    # The same formal slot may not be instantiated by two different nodes.
    copy = (("wa", ()), ("h2", ()), ("op", (0, 0, 1)))
    assert match((("wa", ()), ("a", ()), ("op", (0, 1, 1))), copy, 2, cap) is None


def test_cli_declines_an_unknown_chart(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    x = tmp_path / "db.mm"
    x.write_bytes(fixture())
    out = tmp_path / "new.mm"
    assert main(["proof-cost", "dual", str(x), "--lift-rules"]) == 0
    r = json.loads(capsys.readouterr().out)
    assert r["inlined_equal"] == 0 and not r["reconstructions"]
    assert main(["proof-cost", "extract", str(x), "--lift-lemmas"]) == 0
    assert not json.loads(capsys.readouterr().out)["helpers"]
    assert main(["proof-cost", "lift-study", str(x), "--output", str(out)]) == 1
    assert "antipodal" in capsys.readouterr().err and not out.exists()


def test_retraction_solver_exhaustive_two_levels() -> None:
    from skfd.proof.tower_lift import reconstruct

    # Two fixed parents, one parent pair exchanged, one lifted pair
    # and two fixed children. Enumerate all equivariant parent maps and
    # all invariant binary observations, then compare with raw assignments.
    swap = (1, 0, 2, 3, 5, 4, 6, 7)
    count = 0
    for p, r, s in product(range(4), (2, 3), (2, 3)):
        parents = (None, None, None, None, p, swap[p], r, s)
        for a, b, c, d, e, f in product("01", repeat=6):
            obs = (a, a, b, c, d, d, e, f)
            result = reconstruct(parents, obs, (swap,))
            viable = []
            for x, y in product((2, 3), (6, 7)):
                table = [x, x, 2, 3, y, y, 6, 7]
                if obs[x] == a and obs[y] == d and parents[y] == table[p]:
                    viable.append(table)
            assert bool(viable) == (result["status"] == "retract")
            if viable:
                assert result["mapping"] in viable
            count += 1
    assert count == 1024


def test_guards_in_tower_and_failed_projection() -> None:
    from skfd.proof.tower_lift import reconstruct, join_test

    for parents, obs, gen, why in (
        ((None,), ("a", "b"), (0,), "size"),
        ((0,), ("a",), (0,), "ordered"),
        ((None, None), ("z", "z"), (0, 0), "generator"),
        ((None, 0), ("z", "z"), (1, 0), "projection"),
        ((None, None), ("z", "a"), (1, 0), "projected"),
    ):
        with pytest.raises(ValueError, match=why):
            reconstruct(parents, obs, (gen,))
    result = json.loads(json.dumps(join_test(dict(nodes=["2", "11/5"]))))
    assert result["unfiltered"]["status"] == "retract"
    assert result["filtered"]["roots"] == [1]
    assert result["filtered"]["orbits"][1]["removed"] == [
        dict(candidate=0, excluded_by=6),
        dict(candidate=3, excluded_by=7),
    ]
    assert reconstruct((None, None), ("u", "u"), ((1, 0),))["status"] == "blocked"
