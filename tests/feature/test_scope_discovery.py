"""Counterfactual formulas are inputs to the analyzer, never accepted MM theorems."""

from __future__ import annotations

from contextlib import closing
from dataclasses import replace
from fractions import Fraction as Q
from itertools import permutations, product
import json
from pathlib import Path
import pytest

from skfd.cli import main
from skfd.knowledge.build import build
from skfd.knowledge.mcp import KEY, MODERN, Session
from skfd.knowledge.query import Index
from skfd.knowledge.tools import Tools
from skfd.proof._scope_geometry import compare, join, extensions, literals, check
from skfd.proof._scope_syntax import parse, Outside, Point
from skfd.proof.extract import extract
from skfd.proof.scopes import discover
from skfd.proof.slice import Contract, Hypothesis

DISK = "P = { <. r , q >. | ( r e. RR /\\ q e. RR /\\ ( ( r ^ 2 ) + ( q ^ 2 ) ) < 9 ) }"
DIST = "D = ( i e. P , j e. P |-> ( ( ( 9 - ( ( ( 1st ` i ) x. ( 1st ` j ) ) + ( ( 2nd ` i ) x. ( 2nd ` j ) ) ) ) ^ 2 ) / ( ( 9 - ( ( ( 1st ` i ) x. ( 1st ` i ) ) + ( ( 2nd ` i ) x. ( 2nd ` i ) ) ) ) x. ( 9 - ( ( ( 1st ` j ) x. ( 1st ` j ) ) + ( ( 2nd ` j ) x. ( 2nd ` j ) ) ) ) ) ) )"
ITV = "I = ( i e. P , j e. P |-> { k e. P | E. s e. RR E. t e. RR ( ( 0 <_ s /\\ 0 <_ t /\\ ( s + t ) = 1 ) /\\ ( ( ( s x. ( 1st ` i ) ) + ( t x. ( 1st ` j ) ) ) = ( 1st ` k ) /\\ ( ( s x. ( 2nd ` i ) ) + ( t x. ( 2nd ` j ) ) ) = ( 2nd ` k ) ) ) } )"
RAY = "A. x e. P A. y e. P A. a e. P A. b e. P ( x =/= y -> E. z e. P ( y e. ( x I z ) /\\ ( y D z ) = ( a D b ) ) )"
NEG = "-. E. a e. P E. b e. P ( <. 2 , -u 2 >. e. ( <. -u 2 , -u 2 >. I a ) /\\ <. -u 2 , 2 >. e. ( <. -u 2 , -u 2 >. I b ) /\\ <. 2 , 2 >. e. ( a I b ) )"
FIRST = "<. 0 , 0 >. e. ( <. -u 2 , -u 2 >. I <. 2 , 2 >. )"
SECOND = "<. 0 , 0 >. e. ( <. 2 , -u 2 >. I <. -u 2 , 2 >. )"
PIN = "a" * 64


def contract(text: str, definition: str = ITV, metric: str | None = None) -> Contract:
    fields = [definition, DISK] + ([metric] if metric is not None else [])
    names = set(" ".join([text, *fields]).split())
    types = [
        Hypothesis("$f", "f" + x, (t, x))
        for t, vs in (("class", "PID"), ("setvar", "ijkrstqxyzabwuv"))
        for x in vs
        if x in names
    ]
    hyps = [Hypothesis("$e", str(i), ("|-", *f.split())) for i, f in enumerate(fields)]
    return Contract(tuple(types + hyps), ("|-", *text.split()), frozenset())


def split_definition() -> str:
    marker = "E. s e. RR E. t e. RR "
    prefix, matrix = ITV.split(marker)
    norm, rest = matrix.split(r" /\ ( ( ( s", 1)
    first, second = ("( ( s" + rest.removesuffix(" ) ) } )")).split(" /\\ ")
    return (
        prefix
        + "( "
        + (" /\\ ".join(marker + norm + " /\\ " + r + " )" for r in (first, second)))
        + " ) } )"
    )


def test_names_and_polarity_are_not_evidence() -> None:
    problem = parse(contract(NEG))
    other = ITV.replace(" s ", " a ").replace(" t ", " b ")
    assert parse(contract(NEG, other)) == problem
    assert parse(contract(NEG.replace(" a ", " s ").replace(" b ", " t "))) == problem
    plus = parse(contract(NEG[3:]))
    assert not plus.negative and problem.negative
    assert join(plus, 100) == join(problem, 100)
    scope = json.loads(json.dumps(problem.scope()))
    assert [x["point_inputs"] for x in scope["intervals"]] == [[0], [1], [0, 1]]
    assert len({s for x in scope["intervals"] for s in x["weights"][0]["slots"]}) == 6
    assert all(x["weights"][0]["axes"] == [0, 1] for x in scope["intervals"])


def test_same_spelling_independent_binding_changes_truth() -> None:
    split = parse(contract(NEG, split_definition()))
    assert split.blocks == ((0,), (1,))
    result = join(split, 1)
    assert result["status"] == "witness" and result["counts"] == {"feasible": 25}
    assert result["reconstruction"] is None
    assert result["symmetry"] is None
    assert result["separator"] is None and result["empty_layer"] is None
    assert join(split, 100) == result  # the broad box falls back to its integer subgrid
    assert join(parse(contract(NEG)), 1)["counts"] == {"boundary_conflict": 1}


def test_permute_sites_but_find_the_same_obstruction() -> None:
    p = parse(contract(NEG))
    for perm in permutations(range(3)):
        result = join(replace(p, calls=tuple(p.calls[i] for i in perm)), 10)
        dual = json.loads(json.dumps(result["symmetry"]))
        assert dual["order"] == 2 and dual["basis"] == [[1, 1]]
        assert dual["projected_vertices"] == [["0", "0"], ["1/2", "1/2"]]
        assert dual["endpoint_action"][1] == {
            "coordinates": [2, 1],
            "permutation": [1, 0],
        }
        assert result["site"] == perm.index(2)
        assert (
            result["empty_layer"] == "weights" and result["minimal_obstruction"] is True
        )
        assert result["separator"] == dict(
            normal=[1, 1], target="4", upper=["1", "1"], gap="3"
        )
        assert result["domains"] == [3, 3] and result["coordinatewise_feasible"] == 9
        assert result["counts"] == dict(nonunit_cycle=4, boundary_conflict=5)
    # Fix a shared endpoint on the two rays. There is now a joint solution.
    positive = replace(p, calls=(p.calls[0], p.calls[1], (0, (Q(0), Q(0)), 1)))
    assert join(positive, 1)["status"] == "witness"
    away = replace(p, calls=(p.calls[0], p.calls[1], (0, (Q(1), Q(0)), 1)))
    assert json.loads(json.dumps(join(away, 1)))["symmetry"]["order"] == 1
    assert join(away, 1)["status"] == "unknown"  # coarse mesh alone cannot refute
    for i in range(2):
        rev = list(p.calls)
        rev[i] = (rev[i][2], rev[i][1], rev[i][0])
        assert join(replace(p, calls=tuple(rev)), 1)["minimal_obstruction"] is True


def test_partial_uniformity_and_forbidden_quantifier_swap() -> None:
    p = parse(contract(RAY, metric=DIST))
    seeds = literals(parse(contract(NEG))) | literals(parse(contract(FIRST)))
    stats = json.loads(json.dumps(extensions(p, seeds)))
    orbit = stats["symmetry"]
    assert len(orbit["single_group"]) == 4 and orbit["single_fixed_dimension"] == 0
    assert orbit["single_average"] == ["0", "0"] and orbit["metric"] == "9"
    assert orbit["paired_average"] == orbit["independent"] == ["2", "2", "-2", "-2"]
    diagonal = orbit["diagonal"]
    assert diagonal["basis"] == [[1, 1, -1, -1]] and diagonal["separator"]["gap"] == "8"
    assert diagonal["projected_vertices"] == [["0"] * 4]
    assert extensions(p, {(Q(0), Q(0))})["symmetry"] is None
    assert stats["reconstruction"]["prefix"] == "legal"
    assert stats["common_endpoint"] == "optional" and stats["empty_layer"] is None
    assert stats["counts"] == dict(
        covered_inputs=68,
        unsampled_or_empty=172,
        literal=330,
        transport=4,
        opposite_rays=8,
        transverse_rays=16,
    )
    assert stats["examples"]["transport"]["local"] == ["2/3", "1/3"]
    moved = (
        RAY.replace("A. x e. P ", "")
        .replace("E. z e. P ", "")
        .replace("( x =/= y", "E. z e. P A. x e. P ( x =/= y")
    )
    q = parse(contract(moved, metric=DIST))
    failure = extensions(q, seeds)
    assert (
        failure["common_endpoint"] == "required"
        and failure["empty_layer"] == "endpoint"
    )
    assert json.loads(json.dumps(failure))["reconstruction"]["prefix"] == "blocked"
    assert q.calls[0] == (4, 0, 3)
    assert p.calls[0] == (0, 1, 4)
    with pytest.raises(Outside):
        extensions(p, set())
    with pytest.raises(Outside):
        extensions(replace(p, prefix=("A.",) * 5), seeds)


def test_discovery_uses_formulas_not_keys() -> None:
    items = [
        ("d", contract(RAY, metric=DIST)),
        ("a", contract(SECOND)),
        ("g", contract(NEG)),
        ("b", contract(FIRST)),
        ("c", contract(RAY, metric=DIST)),
    ]
    plan = discover(items, PIN, mesh=1)
    assert plan.pools == (("a", "b"), ("d", "c"))
    assert plan.pairs[0]["weights"] == ("1/2", "1/2")
    assert plan.results["d"]["analysis"] == plan.results["c"]["analysis"]
    assert discover(reversed(items), PIN, mesh=1).pools == (("b", "a"), ("c", "d"))
    assert discover([("d", contract(RAY, metric=DIST))], PIN).rejected
    # Same centre, feasible individually, incompatible positive chart.
    tilted = SECOND.replace("2 , -u 2", "1 , -u 1")
    assert not discover([("x", contract(FIRST)), ("y", contract(tilted))], PIN).pools
    for n in (0, True, 101):
        with pytest.raises(ValueError, match="mesh"):
            discover([], PIN, mesh=n)


def test_exclusion_is_earlier_and_has_matching_hypotheses() -> None:
    conclusion = r"|- ( ph -> -. E. s e. RR E. t e. RR ( ( 0 <_ s /\ 0 <_ t /\ ( s + t ) = 1 ) /\ ( ( ( s x. B ) + ( t x. -u 2 ) ) = 2 /\ ( ( s x. -u 2 ) + ( t x. C ) ) = 2 ) ) )"
    hyps = tuple(
        Hypothesis("$f", "f" + x, (t, x))
        for t, x in (
            ("wff", "ph"),
            ("class", "B"),
            ("class", "C"),
            ("setvar", "s"),
            ("setvar", "t"),
        )
    )

    def rule(bound: int) -> Contract:
        return Contract(
            hyps
            + (Hypothesis("$e", "prem", tuple(f"|- ( ph -> C < {bound} )".split())),),
            tuple(conclusion.split()),
            frozenset(),
        )

    items = [
        ("wrong", rule(2)),
        ("prior", rule(3)),
        ("test", contract(NEG)),
        ("later", rule(3)),
    ]
    hints = json.loads(
        json.dumps(discover(items, PIN, mesh=1).results["test"]["exclusion_candidates"])
    )
    assert list(hints) == ["prior"] and hints["prior"]["requires_application"]
    assert hints["prior"]["bindings"] == {"B": [0, 0], "C": [1, 1]}


@pytest.mark.parametrize(
    "bad",
    [
        ITV.replace("0 <_ t", "0 < t"),
        ITV.replace(" s ", " i "),
        ITV.replace("2nd", "1st"),
        ITV.replace(" E. t ", " A. t "),
        ITV.replace("t x. ( 2nd", "s x. ( 2nd"),
        ITV.replace("( s + t ) = 1", "( s + t ) = 0"),
    ],
)
def test_fail_closed_on_changed_definition(bad: str) -> None:
    with pytest.raises(Outside):
        parse(contract(NEG, bad))
    assert not discover([("x", contract(FIRST, bad))], PIN).results


def test_invalid_guards_and_hidden_points() -> None:
    with pytest.raises(Outside):
        parse(contract(RAY, metric=DIST.replace("9 -", "8 -")))
    with pytest.raises(Outside):
        parse(contract(NEG.replace("I b", "I v")))
    with pytest.raises(Outside):
        parse(contract(NEG.replace("E. b", "A. b").replace("b e. P", "b e. I")))
    invalid = discover([("x", contract(FIRST.replace("2 , 2", "3 , 2")))], PIN)
    assert invalid.rejected and not invalid.pools


def test_exhaust_small_segments_against_direct_interpolation() -> None:
    p = parse(contract(FIRST))
    points = [(Q(x), Q(y)) for x, y in product((-1, 0, 1), repeat=2)]
    for a, b, m in product(points, repeat=3):
        ok, _ = check(p, (a, m, b))
        ratios = {(z - x) / (y - x) for x, y, z in zip(a, b, m, strict=True) if x != y}
        assert ok == (
            all(x != y or z == x for x, y, z in zip(a, b, m, strict=True))
            and len(ratios) <= 1
            and all(0 <= r <= 1 for r in ratios)
        )
    z: Point = (Q(0), Q(0))
    x: Point = (Q(1), Q(0))
    y: Point = (Q(-1), Q(0))
    assert compare((x, z, y), ((Q(2), Q(0)), z, y))["mode"] == "transport"


def tiny() -> bytes:
    # An isolated formal fixture for plumbing only. Its axioms never enter a study.
    c = contract(FIRST)
    fs = [h for h in c.hypotheses if h.kind == "$f"]
    es = [h for h in c.hypotheses if h.kind == "$e"]
    variables = {h.formula[1] for h in fs}
    constants = {t for h in c.hypotheses for t in h.formula} | set(c.conclusion)
    source = [
        "$c " + " ".join(sorted(constants - variables)) + " $.",
        "$v " + " ".join(sorted(variables)) + " $.",
    ]
    source.extend(" ".join((h.label, h.kind, *h.formula, "$.")) for h in fs + es)
    source.append("base $a " + " ".join(c.conclusion) + " $.")
    for name in ("first", "second"):
        source.append(
            name
            + " $p "
            + " ".join(c.conclusion)
            + " $= "
            + " ".join(h.label for h in fs + es)
            + " base $."
        )
    source.insert(2, "${")
    source.append("$}")
    return "\n".join(source).encode()


def test_cli_and_index_agree(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = tiny()
    db = tmp_path / "small.mm"
    db.write_bytes(data)
    assert main(["proof-cost", "scope", str(db)]) == 0
    scan = json.loads(capsys.readouterr().out)
    assert scan["pools"] == [["first", "second"]]
    assert main(["proof-cost", "extract", str(db), "--infer-scopes"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["scopes"] == scan and report["eligible_proofs"] == 2
    assert report["operations_saved"] == 0
    assert main(["proof-cost", "extract", str(db), "--orbit-lemmas"]) == 0
    orbit_report = json.loads(capsys.readouterr().out)
    assert orbit_report["scopes"] == scan
    assert not orbit_report["orbit_pools"] and orbit_report["mirrored_patterns"] == 0
    assert orbit_report["operations_saved"] == 0
    with pytest.raises(ValueError, match="cannot use"):
        extract(data, only=["first"], infer_scopes=True)
    path = tmp_path / "index.sqlite"
    build(data, path, source="small.mm")
    with closing(Index(path)) as ix:
        tools = Tools(ix)
        reply = Session(tools).handle(
            dict(
                jsonrpc="2.0",
                method="tools/call",
                id=8,
                params=dict(name="witness_scopes", _meta={KEY: MODERN}, arguments={}),
            )
        )
        result = json.loads(json.dumps(reply))["result"]["structuredContent"]
        assert result.pop("snapshot")
        assert result == scan
        with pytest.raises(ValueError):
            tools.call("witness_scopes", {"only": "first"})
