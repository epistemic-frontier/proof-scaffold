"""Check cocycle synthesis and the difference between local and global selection."""

from __future__ import annotations
from itertools import product
from random import Random
from pathlib import Path

import pytest
from skfd.proof.coherent import Space, Plan, Price, act, after, at, optimize, price
from skfd.proof.coherent_study import hint, study
from skfd.proof._coherent_graph import Task, encode
from skfd.proof.premise_reversal import _parse
from skfd.proof.slice import Contract, Hypothesis
from skfd.proof.cost import CostIndex


def _rule(conclusion: str, *hs: str) -> Contract:
    floating = tuple(
        Hypothesis("$f", "w" + x, ("wff", x)) for x in ("ph", "ps", "ch", "th", "ta")
    )
    essential = tuple(
        Hypothesis("$e", str(i), ("|-", *s.split())) for i, s in enumerate(hs)
    )
    return Contract(floating + essential, ("|-", *conclusion.split()), frozenset())


def test_orbits_match_brute_force_including_empty_fibers() -> None:
    action = ((0, 1), (1, 0))
    for fibers in product(range(4), repeat=4):
        s = Space.build(action, fibers)
        lifts = s.enumerate()
        tested = {v for v in range(16) if s.check((0, v))}
        exact = {
            u
            for u in tested
            if any(
                all(at(u, i) == at(b, i) ^ at(b, act(action[1], i)) for i in range(4))
                for b in range(16)
            )
        }
        assert {v.masks[1] for v in lifts} == tested
        assert {v.masks[1] for v in lifts if v.coordinates is not None} == exact
    row = next(
        v for v in Space.build(action, (0, 3, 3, 1)).enumerate() if v.masks == (0, 1)
    )
    assert row.legal_coordinates and row.coordinates is None


def test_noncommuting_order_and_rejections() -> None:
    a, b = (1, 0, 2), (0, 2, 1)
    assert after(a, b) != after(b, a)
    for i in range(8):
        assert act(after(a, b), i) == act(a, act(b, i))
    with pytest.raises(ValueError, match="not closed"):
        Space.build(((0, 1, 2), a, b), (3,) * 8)
    with pytest.raises(ValueError, match="budget"):
        Space.build(((0, 1), (1, 0)), (3,) * 4).enumerate(1)
    s = Space.build(((0, 1), (1, 0)), (3,) * 4)
    assert not s.check((0, 16)) and not s.check((1, 0))


def test_guarded_ambiguity_and_incompatible_local_coordinates() -> None:
    c = _rule(
        "( ( ph /\\ th ) -> ( ps <-> ta ) )",
        "( ph -> ( ps <-> ch ) )",
        "( th -> ( ch <-> ta ) )",
    )
    result = hint("any", c)
    assert result and result["counts"] == dict(action=256, admissible=8, coordinates=4)
    s = Task.read("any", c).space
    lifts = s.enumerate()
    v = next(v for v in lifts if v.masks == (0, 13260, 13260, 0))
    assert v.coordinates is None and not v.legal_coordinates
    assert s.points[2][2] == 2 and s.fibers[2] == 3 and at(v.masks[2], 2)
    greedy = (0, 13260, 4680, 0)
    assert all(
        any(v.coordinates is not None and v.masks[i] == m for v in lifts)
        for i, m in enumerate(greedy)
    )
    assert not s.check(greedy, (2,))
    b = sum(
        ((u & w) ^ (x & y)) << i
        for i in range(16)
        for u, w, x, y in [tuple(at(i, j) for j in range(4))]
    )
    assert all(
        at(4680, i) == at(b, i) ^ at(b, j)
        for p in s.points[1:3]
        for i, j in enumerate(p)
    )


def test_chain_has_distinct_ambient_extensions() -> None:
    c = _rule(
        "( ( ph /\\ th ) <-> ( ch /\\ ta ) )",
        "( ph <-> ps )",
        "( ps <-> ch )",
        "( th <-> ta )",
    )
    s = Task.read("renamed", c).space
    lifts = s.enumerate()
    assert len(lifts) == 1024 and all(v.legal_coordinates for v in lifts)
    assert sum(v.coordinates is not None for v in lifts) == 256
    assert s.check((0, 4080, 13260, 21930))
    assert s.check((0, 26214, 23130, 21930))
    assert not s.check((0, 0, 23130, 21930))


def test_polynomial_and_factored_encoding() -> None:
    names = ("ph", "ps", "th", "ta")
    atoms = {
        v: sum(1 << i for i in range(32) if at(i, j))
        for j, v in enumerate((*names, "ch"))
    }
    for mask in [0, 1, 65535, 4680, 13260, 4080, 21930, 0x3257, 0x9ABC]:
        for compact in (False, True):
            term = encode(names, "ch", mask, compact)
            val, _ = _parse(("|-", *term), atoms, 2**32 - 1, max_tokens=1024)
            assert val == ((mask << 16) | mask) ^ atoms["ch"]


def test_global_optimum_can_reject_all_locally_cheapest_choices() -> None:
    choices = [Plan(0, 8, ()), Plan(1, 0, ((0, 1),))]
    prices = [Price(10, 2)]
    assert optimize([choices], prices).picks == (0,)
    best = optimize([choices, choices], prices)
    assert (best.picks, best.cost) == ((1, 1), 14)
    assert Price(10, 2, True).cost(2) == 12
    with pytest.raises(ValueError, match="budget"):
        optimize([choices, choices], prices, budget=1)
    with pytest.raises(ValueError, match="duplicate"):
        optimize([[choices[0], choices[0]]], prices)
    with pytest.raises(ValueError, match="dependency"):
        optimize([[Plan(0, 0, ((0, -1),))]], prices)


def test_pruning_matches_exhaustive_with_ties() -> None:
    rnd = Random(381)
    for _ in range(80):
        prices = [
            Price(rnd.randint(1, 20), rnd.randint(1, 14), bool(rnd.randrange(2)))
            for _ in range(5)
        ]
        groups = [
            [
                Plan(
                    i,
                    rnd.randrange(10),
                    tuple(
                        (rnd.randrange(5), rnd.randint(1, 6))
                        for _ in range(rnd.randrange(6))
                    ),
                )
                for i in range(3)
            ]
            for _ in range(4)
        ]
        correct = min(
            (price(p, prices), tuple(q.choice for q in p)) for p in product(*groups)
        )
        got = optimize(groups, prices)
        assert (got.cost, got.picks) == correct
        assert got.evaluated + got.pruned == 81


TOY = b"""
$c |- wff ( ) <-> $.
$v ph ps ch $.
wph $f wff ph $.
wps $f wff ps $.
wch $f wff ch $.
wb $a wff ( ph <-> ps ) $.
biid $a |- ( ph <-> ph ) $.
${
  sym $e |- ( ph <-> ps ) $.
  bicomi $a |- ( ps <-> ph ) $.
$}
${
  h1 $e |- ( ph <-> ps ) $.
  h2 $e |- ( ps <-> ch ) $.
  bitri $a |- ( ph <-> ch ) $.
  path $p |- ( ph <-> ch ) $= wph wps wch h1 h2 bitri $.
$}
"""


def test_study_rechecks_emitted_program_and_extra_root() -> None:
    data, suffix = study(TOY, ("path",), encoding="polynomial", certificate=True)
    assert data["delta"] == 14 and data["required"] == 2 and data["families"] == [2]
    assert CostIndex.read(TOY + suffix).operations == data["total"]
    charged, same = study(TOY, ("path",), encoding="polynomial", premise_cost=45)
    assert same == suffix and charged["weighted"] == dict(
        per_incidence=45, incidences=2, charge=90, objective=104
    )
    with pytest.raises(ValueError, match="nonnegative"):
        study(TOY, ("path",), encoding="polynomial", premise_cost=-1)
    assert b"$a" not in suffix and b"?" not in suffix
    extra, unit = study(
        TOY, ("path",), encoding="polynomial", also_prove=("( ps <-> ps )",)
    )
    assert extra["delta"] == 16 and b"cwgx0" in unit
    with pytest.raises(ValueError, match="tautology"):
        study(TOY, ("path",), encoding="polynomial", also_prove=("( ph <-> ps )",))
    with pytest.raises(ValueError, match="digest mismatch"):
        study(TOY, ("path",), sha256="0" * 64)


def _signatures() -> bytes:
    """Small test double using the actual set.mm rule signatures only."""
    import json

    src = Path(__file__).parents[1] / "golden/coherent-signatures.json"
    rows: dict[str, list[str]] = json.loads(src.read_bytes())
    out = [r"$c wff ( ) |- -. /\ \/ -> <-> $.", "$v ph ps ch th ta $."]
    out.extend(f"w{x} $f wff {x} $." for x in ("ph", "ps", "ch", "th", "ta"))
    for label, items in rows.items():
        out.append("${")
        args = []
        for i, h in enumerate(items[:-1]):
            if h.startswith("wff "):
                args.append("w" + h[4:])
            else:
                name = f"{label}.{i}"
                args.append(name)
                out.append(f"{name} $e {h} $.")
        out.append(f"{label} $a {items[-1]} $.")
        if label in ("sylan9bb", "sylan9bbr", "bitr2i", "3bian12i", "pm5.21nii"):
            out.append(f"test{label} $p {items[-1]} $= {' '.join(args)} {label} $.")
        out.append("$}")
    return "\n".join(out).encode()


def test_guarded_compiler_and_sharing_on_contracts() -> None:
    data = _signatures()
    extra = (
        "( ( ch <-> ( ta <-> ( ph <-> ( ch <-> ps ) ) ) ) <-> ( ph <-> ( ta <-> ps ) ) )",
        "( ( ph <-> ( ps <-> ( ps <-> ( ch <-> ta ) ) ) ) <-> ( ph <-> ( ch <-> ta ) ) )",
        "( -. ph \\/ ph )",
        "( ( ph /\\ ps ) -> ph )",
        "( ( -. ph /\\ -. ps ) -> -. ( ph \\/ ps ) )",
    )
    out, suffix = study(data, ("testsylan9bb", "testsylan9bbr"), also_prove=extra)
    assert out["selected"] == [0] * 7 and out["required"] == 29
    assert suffix.count(b"Shared premise lemma") == 4 and b"jaod" in suffix
    ix = CostIndex.read(data + suffix)
    assert ix.entries["cwgx0"].cost.operations == 284
    assert ix.entries["cwgx1"].cost.operations == 71
    assert ix.entries["cwg1g2h1"].cost.operations == 6
    assert ix.entries["cwg0m2"].cost.operations == 30


def test_use_paid_templates_and_reject_invalid_terms() -> None:
    from skfd.proof._coherent_graph import Bank
    from skfd.proof._coherent_emit import Compiler
    from skfd.proof._dual_rpn import RPN, leaf
    from skfd.proof._coherent_rules import shorten

    ix = CostIndex.read(_signatures())
    r = RPN(ix.entries)
    b = Bank(r)
    h = (tuple("( ph <-> ps )".split()), tuple("( ps <-> ch )".split()))
    o = b.use(h, (0, 1), tuple("( ch <-> ph )".split()), False)
    assert b.nodes[o.key].rule == "existing"
    c = Compiler(ix, b)
    assert (
        c.body(o, [leaf(str(i), "|-", *f) for i, f in enumerate(h)]).proof[-1]
        == "testbitr2i"
    )
    with pytest.raises(ValueError, match="scope"):
        c.body(o, [leaf(str(i), "|-", *f) for i, f in enumerate(reversed(h))])
    assert not shorten(r, h, ("ph",), ("ph", "ps", "ch"))
    assert not shorten(
        r, h, tuple("( ps -> ( ch <-> ph ) )".split()), ("ph", "ps", "ch")
    )


def test_cli_refuses_to_overwrite(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import json
    from skfd.cli import main

    src = tmp_path / "test.mm"
    src.write_bytes(TOY)
    dest = tmp_path / "proof.mm"
    args = [
        "proof-cost",
        "coherent-study",
        str(src),
        "--source",
        "path",
        "--encoding",
        "polynomial",
        "--sharing",
        "separate",
        "--output",
        str(dest),
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["delta"] == 14
    first = dest.read_bytes()
    assert main(args) == 1 and "new path" in capsys.readouterr().err
    assert dest.read_bytes() == first


def test_joint_design_changes_coordinate_and_extraction() -> None:
    from skfd.proof.design_study import study as design
    from typing import cast

    data = _signatures()
    sources = ("testsylan9bb", "testsylan9bbr", "test3bian12i")
    extra = (
        "( ( ta <-> ( ps <-> ( ps <-> ( ta <-> ch ) ) ) ) <-> ch )",
        "( ( ps <-> ( ta <-> ( ps <-> ( ta <-> ch ) ) ) ) <-> ch )",
        "( ( ch <-> ( ta <-> ( ph <-> ( ch <-> ps ) ) ) ) <-> ( ph <-> ( ta <-> ps ) ) )",
        "( ( th <-> ( ta <-> ( ph <-> ( th <-> ps ) ) ) ) <-> ( ph <-> ( ta <-> ps ) ) )",
    )
    ix = CostIndex.read(data)
    hint_row = hint("any", ix.entries[sources[-1]].contract)
    assert hint_row
    assert cast(dict[str, int], hint_row["joint_design"])["nonunique_supports"] > 0
    for cuts, forms, expected, anchor in (
        ("roots", "fixed", 2267, "ph"),
        ("roots", "all", 2241, "ch"),
        ("nested", "fixed", 1663, "ph"),
        ("nested", "all", 1624, "ch"),
        ("patterns", "all", 1457, "ch"),
    ):
        r, u = design(
            data, sources, forms=forms, cuts=cuts, also_prove=extra, certificate=True
        )
        assert r["delta"] == expected and r["required"] == 40
        selected = cast(list[dict[str, dict[str, tuple[str, ...]]]], r["selected"])
        assert selected[-1]["frame"]["invariant_bit"][2] == anchor
        assert b"$a" not in u and b"?" not in u
        assert CostIndex.read(data + u).operations == ix.operations + expected
        if cuts == "patterns":
            assert len(cast(list[int], r["patterns"])) == 2
            summary = cast(dict[str, int], r["search"])
            assert summary["evaluated"] == 524288
            assert summary["solves"] < summary["evaluated"]
            assert summary["tied_rows"] == 4
            assert summary["next_evaluated_cost"] == 1460
    with pytest.raises(ValueError, match="incumbent"):
        design(data, sources, case_limit=500)
    with pytest.raises(ValueError, match="no design"):
        design(data, sources, case_limit=1, pin=("test3bian12i=0",))


def test_pinned_support_and_surcharge() -> None:
    from skfd.proof.design_study import study as design

    data = _signatures()
    source = ("testpm5.21nii",)
    pin = ("testpm5.21nii=1",)
    a, _ = design(data, source, pin=pin, supports="first")
    b, _ = design(data, source, pin=pin, premise_cost=3)
    free, _ = design(data, source, action=True)
    assert a["delta"] == 1175 and b["delta"] == 1174 and b["cost"] == 1192
    assert b["supports"] == {"cwg0m1": [[2, 3], [1, 3], [1, 2]]}
    assert free["delta"] == 13
    for invalid in [("other=1",), ("testpm5.21nii=7",), pin * 2]:
        with pytest.raises(ValueError):
            design(data, source, pin=invalid)
    with pytest.raises(ValueError):
        design(data, source, cuts="unbounded")
    with pytest.raises(ValueError):
        design(data, source, premise_cost=-1)
    with pytest.raises(ValueError):
        design(data, source * 2)
    with pytest.raises(ValueError):
        design(data, ("pm5.21nii",))


def test_nested_cuts_against_every_subset() -> None:
    from skfd.proof._design_cuts import Cuts, Part

    rng = Random(501)
    for _ in range(260):
        n = rng.randrange(1, 9)
        parts = [
            Part(
                rng.randrange(1, 11),
                rng.randrange(1, 9),
                tuple(rng.randrange(i) for _ in range(rng.randrange(4))) if i else (),
                bool(rng.randrange(3)),
            )
            for i in range(n)
        ]
        solver = Cuts(parts)
        items = tuple(rng.randrange(n) for _ in range(rng.randrange(1, 8)))
        roots = frozenset(k for k in items if rng.randrange(3) == 0)
        force = frozenset(
            k
            for k in roots
            if parts[k].allowed and parts[k].call <= solver.hi[k] and rng.randrange(2)
        )

        def value(mask: int) -> int:
            need = [items.count(i) for i in range(n)]
            invoice = 0
            for k in reversed(range(n)):
                t = need[k]
                if not t:
                    continue
                p = parts[k]
                if k in force or p.allowed and mask & (1 << k):
                    invoice += p.call * (t - int(k in roots))
                    t = 1
                invoice += t * p.private
                for x in p.children:
                    need[x] += t
            return invoice

        answer = solver.solve(items, roots, force=force)
        assert answer.cost == min(value(mask) for mask in range(1 << n))
        assert answer.cost == value(sum(1 << k for k in answer.cuts))
    with pytest.raises(ValueError, match="graph"):
        Cuts([Part(1, 2, (0,))])
    problem = Cuts([Part(20, 1, ()), Part(1, 3, (0,))])
    with pytest.raises(ValueError, match="roots"):
        problem.solve((1,), frozenset({0}))
    with pytest.raises(ValueError, match="budget"):
        problem.solve((1, 1), frozenset(), budget=0)


def test_donor_preserves_declared_order_when_first_use_is_reversed() -> None:
    from skfd.proof._coherent_emit import Compiler
    from skfd.proof._design_menu import Recipes
    from skfd.proof._design_cuts import Forest
    from skfd.proof._design_emit import Emit
    from skfd.proof._dual_rpn import RPN, leaf
    from skfd.proof._orbit_study import _Case

    data = _signatures()
    ix = CostIndex.read(data)
    c = Compiler(ix, Recipes(RPN(ix.entries)))
    f = Forest(c, True)
    a, b, d = [c.atoms[x] for x in ("ph", "ps", "ch")]
    hs = [
        leaf("@0", "|-", *c.r("wb", b, d).formula[1:]),
        leaf("@1", "|-", *c.r("wb", a, b).formula[1:]),
    ]
    term = c.r("bitr2i", a, b, d, hs[1], hs[0])
    ref = f._intern(f._tree(term, hs), hs)
    assert ref.support == (1, 0)
    em = Emit(f)
    for label in ("donor", "consumer"):
        case = _Case(c.r, label)
        given = [case.hyp(*h.body) for h in hs]
        proof = em._draw(ref, given)
        c.emit(case, proof, "Ordered arguments")
        if label == "donor":
            em.register(label, ref)
        else:
            assert proof.proof[-3:] == ("consumer.1", "consumer.2", "donor")
    with pytest.raises(ValueError, match="donor"):
        em.register("dup", ref)
    assert (
        CostIndex.read(data + b"\n" + b"".join(c.units)).entries["consumer"].proof_hash
    )
