"""Search-policy tests. The small equal-contract rules isolate cost selection."""

from __future__ import annotations

import hashlib
import json
from contextlib import closing
from fractions import Fraction
from itertools import permutations, product
from pathlib import Path

import pytest

from skfd.cli import main
from skfd.knowledge.build import build
from skfd.knowledge.mcp import KEY, MODERN, Session
from skfd.knowledge.query import Index
from skfd.knowledge.tools import Tools
from skfd.proof.cost import CostIndex
from skfd.proof.cost_advice import RuleFamily, advise, reuse_rule
from skfd.proof.extract import extract
from skfd.proof.witness import Witness

from tests.feature.test_lemma_extraction import chains
from tests.feature.test_proof_cost import DB

PIN = hashlib.sha256(DB).hexdigest()
RULES = ("single", "Q", "P")
PAIR = [[0, 1], [0, 1]]
RAY = [[[[-2, 0, 2], [-2, 0, 2]], [[-1, 0, 2], [-1, 0, 2]]]]
BLOCK = [[[["11/5", 2, -2], [-2, 2, "11/5"]]]]
MID = [[[[-2, 0, 2], [-2, 0, 2]], [[2, 0, -2], [-2, 0, 2]]]]


def finite(n: int = 1) -> dict[str, object]:
    return dict(
        name="point",
        values=[str(i) for i in range(n)],
        allowed=[list(range(n))] * 2,
        maps=[list(range(n))] * 2,
    )


def model(**overrides: object) -> dict[str, object]:
    spec: dict[str, object] = dict(
        schema="skfd.witness.v1",
        sha256=PIN,
        vertices=["x", "y"],
        edges=PAIR,
        layers=[finite()],
        extract=None,
        rules={"single": "point"},
    )
    spec.update(overrides)
    return spec


def encode(**kw: object) -> bytes:
    return json.dumps(model(**kw)).encode()


def graph(**kw: object) -> Witness:
    return Witness.read(encode(**kw))


def affine(frames: object = RAY, **kw: object) -> bytes:
    kw.setdefault("rules", dict(single="weights", Q="transport", P="point"))
    if frames == BLOCK:
        kw.update(vertices=["AB"], edges=[])
    f = finite()
    if "vertices" in kw:
        f.update(allowed=[[0]], maps=[])
    return encode(
        layers=[f, dict(name="transport", literal="weights", frames=frames)], **kw
    )


def test_each_loop_separately_is_insufficient_and_projection_matters() -> None:
    base = finite()
    a = finite(6)
    a.update(name="mark", parent=[0] * 6, maps=[[1, 0, 2, 3, 5, 4], [0, 1, 3, 2, 5, 4]])
    base["allowed"] = [[0]]
    a["allowed"] = [list(range(6))]
    m = graph(vertices=["X"], edges=[[0, 0], [0, 0]], layers=[base, a])
    assert m.admits("point") and not m.admits("mark")
    assert m.levels[-1]["obstruction"] == "no_common_fixed_point"
    loops = m.levels[-1]["loops"]
    assert isinstance(loops, list) and [x["fixed"] for x in loops] == [[2, 3], [0, 1]]
    assert m.describe()["deepest"] == "point"
    assert m.describe()["first_failure"] == "mark"
    lower = finite(2)
    upper = finite(2)
    upper.update(name="mark", parent=[0, 1], maps=[[0, 1], [1, 0]])
    with pytest.raises(ValueError, match="commute"):
        graph(layers=[lower, upper])
    lower["allowed"] = [[0], [0]]
    upper.update(maps=[[0, 1], [0, 1]], allowed=[[1], [1]])
    assert not graph(layers=[lower, upper]).admits("mark")


def test_tree_orientation_and_local_permissions_against_brute_force() -> None:
    for p, q, r in product(permutations(range(3)), repeat=3):
        row = finite(3)
        row.update(allowed=[[0, 1, 2], [0, 1], [1, 2]], maps=[p, q, r])
        w = graph(
            vertices=["a", "b", "c"], edges=[[1, 0], [1, 2], [0, 2]], layers=[row]
        )
        assert w.levels[0]["sections"] == [
            [i, j, k]
            for i, j, k in product(range(3), [0, 1], [1, 2])
            if p[j] == i and q[j] == k and r[i] == k
        ]


def test_ray_is_automatic_not_an_independent_axis_fit() -> None:
    m = Witness.read(affine())
    assert m.admits("point") and m.admits("transport") and not m.admits("weights")
    record = m.levels[1]["attempts"]
    assert isinstance(record, list) and record[0]["factors"] == ["1", "1/2"]
    assert record[0]["tests"][-1]["local"] == ("2/3", "1/3")
    assert Witness.read(affine(MID)).admits("weights")
    for p in (
        [[-1, 0, 2], ["-1/2", 0, 2]],
        [[1, 0, 2], [1, 0, 2]],
        [[-1, 0, 2], [-1, 0, 1]],
        [[0, 0, 2], [0, 0, 2]],
    ):
        assert not Witness.read(affine([[RAY[0][0], p]])).admits("transport")
    z = [[[[0, 0, 0], [-2, 0, 2]], [[0, 0, 0], [-1, 0, 2]]]]
    assert Witness.read(affine(z)).admits("transport")
    assert not Witness.read(
        affine([[[[0, 0, 0], [-2, 0, 2]], [[1, 0, 0], [-1, 0, 2]]]])
    ).admits("transport")


def test_a10_exact_discovery_zeros_and_control() -> None:
    w = Witness.read(affine(BLOCK))
    assert not w.admits("transport") and not w.admits("weights")
    record = w.levels[1]["attempts"]
    assert isinstance(record, list)
    assert record[0]["obstruction"] == dict(
        reason="nonunit_cycle", rows=[0, 1], gap="19/21", multiplier="1/400"
    )
    for a, b in product(["2", "11/5", "4", "6", "10"], repeat=2):
        pts = [[[[a, 2, -2], [-2, 2, b]]]]
        d = Witness.read(affine(pts, vertices=["AB"], edges=[]))
        # Independent comparison of the two interpolation results.
        assert d.admits("weights") == (
            4 / (Fraction(a) + 2) + 4 / (Fraction(b) + 2) == 1
        )
        if a == "2" or b == "2":
            records = d.levels[-1]["attempts"]
            assert isinstance(records, list)
            assert records[0]["obstruction"]["reason"] == "boundary_conflict"
    for row, ok in [
        ([1, 2, 1], False),
        ([1, 3, 2], False),
        ([2, 2, 2], True),
        ([0, 0, 1], True),
    ]:
        assert Witness.read(affine([[[row], [row]]])).admits("weights") == ok


def test_no_lucky_first_choice_and_no_vacuous_success() -> None:
    rows: list[dict[str, object]] = [
        finite(2),
        dict(name="carry", literal="exact", frames=[RAY[0], MID[0]]),
    ]
    w = graph(layers=rows)
    assert w.levels[-1]["survivors"] == [1]
    rows[0]["allowed"] = [[], [0, 1]]
    w = graph(layers=rows)
    assert w.describe()["deepest"] is None and w.levels[-1]["attempts"] == []


@pytest.mark.parametrize(
    "bad",
    [
        dict(schema="other"),
        dict(sha256="0"),
        dict(rules={"Q": "missing"}),
        dict(edges=[]),
        dict(vertices=["a", "a"]),
        dict(layers=[]),
        dict(layers=[finite(), finite()]),
        dict(layers=[dict(finite(), maps=[[False], [0]])]),
        dict(layers=[dict(finite(2), maps=[[0, 1], [1, 1]])]),
        dict(layers=[dict(finite(), allowed=[[0], [1]])]),
        dict(vertices=["a b"]),
        dict(layers=[dict(name="x", literal="w", frames=[])]),
        dict(layers=[finite(), dict(name="x", literal="point", frames=[])]),
        dict(layers=[dict(finite(), maps=[])], edges=[]),
        dict(unknown=5),
    ],
)
def test_invalid_models(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        graph(**bad)


def test_bad_coordinates_and_duplicate_json() -> None:
    for v in [0.5, None, "1/0", True, "3e2", "0" * 100]:
        with pytest.raises(ValueError):
            Witness.read(affine([[[[v, 0, 1]], [[v, 0, 1]]]]))
    with pytest.raises(ValueError, match="empty frame"):
        Witness.read(affine([[[], []]]))
    with pytest.raises(ValueError, match="duplicate key"):
        Witness.read(b'{"a":0,"a":1}')
    with pytest.raises(ValueError, match="large"):
        Witness.read(b" " * 270000)
    with pytest.raises(ValueError):
        Witness.read(b"[" * 9000)


def test_same_contract_rank_advise_reuse_and_no_fallback() -> None:
    ix = CostIndex.read(DB)
    family = RuleFamily.discover(ix, "single", before="T")
    w = Witness.read(affine())
    assert family.rank(witness=w, objective="multiplicity") == ("Q", "P")
    assert family.rank(witness=Witness.read(affine(BLOCK))) == ("P",)
    assert advise(ix, DB, "T", RULES, witness=w)["selected"].rpn == ("h", "Q")
    assert advise(ix, DB, "T", RULES, witness=w, nonincrease=True) == {}
    assert advise(ix, DB, "T", ("single",), witness=w) == {}
    assert advise(
        ix,
        DB,
        "T",
        RULES,
        sketch=("h", "single", "single"),
        objective="multiplicity",
        witness=w,
    )["selected"].rpn == ("h", "Q", "Q")
    assert reuse_rule(ix, "long", nonincrease=True, witness=graph(rules={})) is None
    assert reuse_rule(ix, "long", nonincrease=True, witness=graph()) == "single"
    with pytest.raises(ValueError, match="snapshot"):
        family.rank(witness=graph(sha256="f" * 64))


def test_extraction_gate_and_no_scope_growth() -> None:
    db = chains()

    def policy(level: str) -> Witness:
        return Witness.read(
            affine(
                sha256=hashlib.sha256(db).hexdigest(),
                rules={},
                extract=dict(callers=["t0", "t1", "t2"], through=level),
            )
        )

    yes, no = policy("transport"), policy("weights")
    got = extract(db, witness=yes)
    assert got.data != db and got.report["inlined_equal"] == 3
    assert got.report["aligned_patterns"] == 1
    blocked = extract(db, witness=no)
    assert blocked.data == db and blocked.report["skipped"] == {"no common witness": 1}
    assert extract(db, witness=yes, protect=["t2"]).data == db
    assert extract(db, witness=yes, shrink_bytes=True).data == db
    with pytest.raises(ValueError, match="outside"):
        extract(db, witness=yes, only=["t0"])
    with pytest.raises(ValueError, match="missing"):
        extract(db, witness=graph())
    with pytest.raises(ValueError, match="snapshot"):
        extract(db + b"\n", witness=yes)


def test_cli_and_mcp(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "demo.mm"
    db.write_bytes(DB)
    spec = tmp_path / "tower.json"
    spec.write_bytes(affine())

    def cli(*args: str) -> dict[str, object]:
        assert main(["proof-cost", *args]) == 0
        result: dict[str, object] = json.loads(capsys.readouterr().out)
        return result

    assert cli("witness", str(spec))["deepest"] == "transport"
    args = [str(db), "--witness", str(spec)]
    got = cli("rank", *args, "--rules", *RULES)["ranking"]
    assert isinstance(got, list) and [r["rule"] for r in got] == ["Q", "P"]
    assert cli(
        "advise",
        str(db),
        "T",
        "--nonincrease",
        "--witness",
        str(spec),
        "--rules",
        *RULES,
    )["candidates"] == {"selected": None}
    assert (
        cli(
            "reuse",
            str(db),
            "long",
            "--nonincrease",
            "--rules",
            "single",
            "--witness",
            str(spec),
        )["helper"]
        is None
    )
    path = tmp_path / "index.sqlite"
    build(DB, path, source="demo.mm")
    with closing(Index(path)) as ix:
        tools = Tools(ix)
        request = dict(
            jsonrpc="2.0",
            method="tools/call",
            id=1,
            params=dict(
                name="witness",
                _meta={KEY: MODERN},
                arguments=dict(spec=spec.read_text()),
            ),
        )
        reply = Session(tools).handle(request)
        assert reply and isinstance(reply["result"], dict)
        assert reply["result"]["structuredContent"]["deepest"] == "transport"
        with pytest.raises(ValueError):
            tools.call("witness", {"spec": encode(sha256="0" * 64).decode()})
        with pytest.raises(ValueError):
            tools.call("witness", {"spec": encode(rules={"unknown": "point"}).decode()})
        with pytest.raises(ValueError):
            tools.call("witness", {"spec": "a" * 16385})


def test_obstruction_rules_cannot_fire_on_empty_parent_or_later_failure() -> None:
    req = {"blocked": "transport", "reason": "nonunit_cycle"}
    rules = {"P": req, "Q": {"blocked": "weights", "reason": "nonunit_cycle"}}
    w = Witness.read(affine(BLOCK, rules=rules))
    assert w.obstruction() == ("transport", "nonunit_cycle")
    assert w.allows("P") and not w.allows("Q")
    family = RuleFamily(CostIndex.read(DB), ("P", "Q"))
    assert family.rank(witness=w) == ("P",)
    assert family.rank(witness=Witness.read(affine(MID, rules=rules))) == ()
    assert not Witness.read(affine(RAY, rules=rules)).allows("P")
    mask = finite()
    mask.update(allowed=[[], [0]])
    assert (
        graph(layers=[mask], rules={"P": dict(req, blocked="point")}).obstruction()
        is None
    )
    with pytest.raises(ValueError, match="unsupported obstruction"):
        graph(rules={"P": dict(req, reason="empty")})
    with pytest.raises(ValueError, match="unknown assertion"):
        family.rank(witness=graph(rules={"bogus": "point"}))
    mixed = [BLOCK[0], [[[2, 2, -2], [-2, 2, 2]]]]
    layer = finite(2)
    layer.update(allowed=[[0, 1]], maps=[])
    g = graph(
        vertices=["only"],
        edges=[],
        layers=[layer, dict(name="transport", literal="weights", frames=mixed)],
        rules=rules,
    )
    assert g.obstruction() is None and not g.allows("P")


def test_first_obstruction_certificate_and_heterogeneous_root_cut() -> None:
    from skfd.proof._patterns import align_roots
    from skfd.proof._extraction import Graph

    m = Witness.read(affine(BLOCK))
    assert m.conflicts() == dict(
        level="transport",
        counts={"nonunit_cycle": 1},
        examples={
            "nonunit_cycle": dict(
                prefix=0,
                value="0",
                reason="nonunit_cycle",
                rows=[0, 1],
                gap="19/21",
                multiplier="1/400",
            )
        },
    )
    assert Witness.read(affine(MID)).conflicts() is None
    # A shared right branch keeps its full depth when left leaves disagree.
    a: Graph = (("a", ()), ("bump", (0,)), ("bump", (1,)), ("pair", (0, 2)))
    b: Graph = (("h", ()), ("a", ()), ("bump", (1,)), ("bump", (2,)), ("pair", (0, 3)))
    gg = {"first": a, "second": b}
    entries = CostIndex.read(DB).entries
    assert align_roots(gg, entries, 6, 2) == [
        (
            ("pair", (None, ("bump", (("bump", (("a", ()),)),)))),
            [("first", 3), ("second", 4)],
        )
    ]
    assert not align_roots(gg, entries, 6, 3)
