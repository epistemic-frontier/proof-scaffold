from __future__ import annotations
from dataclasses import replace

from skfd.proof.brackets import find, identify
from skfd.proof.scopes import discover
from skfd.proof.slice import Contract, Hypothesis


def goals(extra: tuple[str, ...] = (), f: str = "X") -> dict[str, Contract]:
    def tri(s: str) -> str:
        i, j, k = tuple(s)
        return f"( ( {f} ` {j} ) ( tripp ` ( {f} ` {i} ) ) ( {f} ` {k} ) )"

    def product(keys: str) -> str:
        x, y, z, t = map(tri, keys.split())
        return f"( ( ( {x} x. {y} ) x. {z} ) x. {t} )"

    eq = product("135 245 461 623") + " = " + product("246 145 361 523")
    statements = [f"|- {f} : ( 1 ... 6 ) --> ( RR ^m ( 1 ... 3 ) )"]
    statements.extend(f"|- ( {f} ` {n} ) e. V" for n in "123456")
    statements.extend(extra)
    hs = (Hypothesis("$f", "input", ("class", f)),) + tuple(
        Hypothesis("$e", str(i), tuple(s.split())) for i, s in enumerate(statements)
    )

    def env(s: str) -> Contract:
        return Contract(hs, tuple(("|- " + s).split()), frozenset())

    return {
        "omega": env(eq),
        "left": env(f"( {tri('135')} =/= 0 -> {eq} )"),
        "right": env(f"( {tri('135')} = 0 -> {eq} )"),
    }


def test_oriented_orbit_and_rank() -> None:
    g = goals(f="Z")
    (item,) = find(reversed(list(g.items())))
    assert (item.target, item.nonzero, item.zero) == ("omega", "left", "right")
    t = item.action
    assert (t.automorphisms, t.reversing, t.swaps, t.directed_swaps) == (48, 24, 24, 12)
    assert [m.guard for m in t.choices] == ["145", "361", "523", "246"]
    assert item.best.permutation == "124356"
    assert item.best.order == (5, 7, 6, 4, 3, 0, 2, 1)
    assert item.best.cycles == 4 and item.best.moved == 2
    assert "bracket_charts" in discover(g.items(), "snapshot").describe()


def test_multiplicity_changes_the_stabilizer() -> None:
    # Duplicating just the third premise fixes slot 3. The transposition is lost.
    e = "|- ( X ` 3 ) e. V"
    g = goals((e,))
    items = find(g.items())
    assert not items
    assert not find(
        goals(
            tuple(f"|- ( X ` {n} ) e. V" for n in "123456" for _ in range(int(n)))
        ).items()
    )
    assert not find(goals(("|- X = X",)).items())


def test_reject_bad_order_sign_and_extra_premise() -> None:
    g = goals()
    c = g["left"]
    bad = " ".join(c.conclusion).replace(
        "` 4 ) ( tripp ` ( X ` 2 ) ) ( X ` 5", "` 2 ) ( tripp ` ( X ` 4 ) ) ( X ` 5", 1
    )
    assert bad != " ".join(c.conclusion)
    for h in [
        replace(c, conclusion=tuple(bad.split())),
        replace(c, hypotheses=c.hypotheses[:-1]),
        replace(c, disjoint=frozenset({("X", "Z")})),
    ]:
        assert not find({**g, "left": h}.items())
    assert (
        identify(replace(c, conclusion=tuple(bad.replace(" x. ", " + ", 1).split())))
        is None
    )
    assert not find([("a", c), ("b", g["omega"])])


def test_invariant_under_hypothesis_order_and_proof_names() -> None:
    g = goals()
    c = g["left"]
    g["left"] = replace(c, hypotheses=(c.hypotheses[0], *reversed(c.hypotheses[1:])))
    (item,) = find((str(i), x) for i, x in enumerate(g.values()))
    assert item.target == "0" and item.nonzero == "1" and item.zero == "2"
    assert item.best.guard == "145"


def test_reverse_at_high_multiplicity_edge() -> None:
    # Synthetic costs make the asymmetry explicit. The replay bundle also
    # instantiates this on checked set.mm and verifies the emitted proof.
    import pytest
    from skfd.proof.cost import Cost, Entry, Profile
    from skfd.proof._dual_rpn import leaf
    from skfd.proof.equalities import reverse_chain

    def clause(x: str, y: str) -> str:
        return f"|- ( ph -> {x} = {y} )"

    def rule(names: str, ps: list[str], goal: str, uses: tuple[int, ...]) -> Entry:
        floats = tuple(
            Hypothesis("$f", s, ("class" if s.isupper() else "wff", s))
            for s in names.split()
        )
        hs = tuple(
            Hypothesis("$e", "h" + str(i), tuple(t.split())) for i, t in enumerate(ps)
        )
        c = Contract(floats + hs, tuple(goal.split()), frozenset())
        p = Profile(1, (1,) * len(uses), 1, uses)
        return Entry(c, Cost(p, 1, frozenset(), frozenset()), "rule")

    eqs = [clause("A", "B"), clause("B", "C"), clause("C", "D")]
    db = {
        "eqtrd": rule("ph A B C", eqs[:2], clause("A", "C"), (1, 16)),
        "eqtr4d": rule(
            "ph A B C", [eqs[0], clause("C", "B")], clause("A", "C"), (1, 64)
        ),
        "eqcomd": rule("ph A B", eqs[:1], clause("B", "A"), (4,)),
        "wceq": rule("A B", [], "wff A = B", ()),
        "eqcom": rule("A B", [], "|- ( A = B <-> B = A )", ()),
        "sylib": rule(
            "ph ps ch",
            ["|- ( ph -> ps )", "|- ( ps <-> ch )"],
            "|- ( ph -> ch )",
            (1, 1),
        ),
    }
    c = rule("ph A B C D", eqs, clause("D", "A"), (1, 1, 1)).contract
    ph = leaf("wph", "wff", "ph")
    points = tuple(leaf("c" + v, "class", v) for v in "ABCD")
    edges = tuple(leaf("h" + str(i), *v.split()) for i, v in enumerate(eqs))
    options = reverse_chain(db, c, ph, points, edges, weights=(1, 1, 10000))
    assert len(options) == 6 and options[0].prefix == 2
    assert options[0].profile.uses[-1] == 1
    assert max(o.profile.uses[-1] for o in options) == 1024
    assert (
        reverse_chain(db, c, ph, points, edges, weights=(100000, 1, 1))[0].prefix == 0
    )
    with pytest.raises(ValueError):
        reverse_chain(db, c, ph, points, tuple(reversed(edges)))
    with pytest.raises(ValueError):
        reverse_chain(db, c, ph, points, edges[1:])
