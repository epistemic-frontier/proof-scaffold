"""Paired selectors, mixed ranks and compilation without project label hints."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import json

import pytest
from skfd.cli import main
from skfd.proof.cost import Cost, Entry, Profile
from skfd.proof.synchrony import find, identify, joint, mixed_rank, phase_table
from skfd.proof.slice import Contract, Hypothesis
from skfd.proof.sync_study import compile_sync
from skfd.proof._dual_rpn import RPN


def test_phase_orbits_and_additive_quotient() -> None:
    assert mixed_rank(((2, 2), (3, 3))) == 0
    assert mixed_rank(((1, 2, 3), (4, 5, 6))) == 0
    assert mixed_rank(((11, 10), (10, 11))) == 1
    assert mixed_rank(((3,),)) == 0
    assert mixed_rank(((0, 1, 0), (1, 0, 0), (0, 0, 1))) == 2
    with pytest.raises(ValueError, match="rectangle"):
        mixed_rank(((1,), (2, 3)))
    with pytest.raises(ValueError, match="order|quarter"):
        phase_table(3)
    for size in (2, 4):
        r = json.loads(json.dumps(phase_table(size)))
        assert r["mixed_rank_real"] == size // 2 and r["normalized_gap"] == 4
        assert r["compatible"] == [[i, i] for i in range(size)]
        for key in ("relative_real", "relative_imag"):
            a = r[key]
            assert all(sum(row) == 0 for row in a)
            assert all(sum(row) == 0 for row in zip(*a, strict=True))
            assert all(
                a[i][j] == a[i - 1][j - 1] for i in range(size) for j in range(size)
            )


def test_one_binder_not_two_spellings() -> None:
    # A syntactic probe with the same prefix, binders, and two observation forms.
    raw = "E. k E. s e. { r e. A | ph } E. w e. { r e. B | ps } ( ( k : NN --> NN /\\ A. n e. NN ( k ` ( n + 1 ) ) e. ( ZZ>= ` ( ( k ` n ) + 1 ) ) ) /\\ A. x e. A ( n e. NN |-> ( ( ( H o. k ) ` n ) ` x ) ) ~~> ( s ` x ) /\\ A. b e. B ( m e. NN |-> ( ( ( L o. k ) ` m ) |` b ) ) ( ~~>u ` b ) ( w |` b ) )"
    types = {t: "setvar" for t in "ksw"}
    types.update(H="class", L="class")
    assert joint(tuple(raw.split()), types) == [
        dict(
            offset=0,
            selector="k",
            forward="H",
            left="L",
            point_limit="s",
            compact_limit="w",
        )
    ]
    for bad in [
        raw.replace("L o. k", "L o. j"),
        raw.replace("L o. k", "H o. k"),
        raw.replace("A. b", "A. k"),
        raw.replace("A. b", "E. k A. b"),
        raw.replace("E. w", "E. s"),
        raw[:-2],
    ]:
        assert not joint(tuple(bad.split()), types)
    assert not joint(tuple(raw.split()), dict(types, k="class"))


def fixture() -> dict[str, Entry]:
    schemas = json.loads(
        (
            Path(__file__).parents[1] / "golden" / "synchrony-signatures.json"
        ).read_bytes()
    )
    stub = Cost(Profile(None, (), 0, ()), 0, frozenset(), frozenset())
    result = {}
    for key, values in schemas.items():
        hs = tuple(
            Hypothesis(
                "$e" if line.startswith("|- ") else "$f", str(j), tuple(line.split())
            )
            for j, line in enumerate(values[:-1])
        )
        result[key] = Entry(
            Contract(hs, tuple(values[-1].split()), frozenset()), stub, "test"
        )
    return result


def test_recover_and_use_transport_rule() -> None:
    db = fixture()
    name = "any_transport"
    cap = db[name].contract
    hit = find([(name, cap)]).hits[name]["transport_rule"]
    assert isinstance(hit, dict)
    out = compile_sync(RPN(db), name, hit["bindings"])
    assert (
        sha256(out).hexdigest()
        == "90161e068a6b58e4c72671b1eaa5baa5821954e885e1d6b4c8eeb2da377ee2c1"
    )
    assert out.count(b"$p ") == 5 and b"$a " not in out and b"any_transport $." in out
    for end in [
        cap.conclusion[:-1],
        tuple(" ".join(cap.conclusion).replace("L o. N", "L o. M").split()),
    ]:
        assert "transport_rule" not in (identify(replace(cap, conclusion=end)) or {})
    assert not (identify(replace(cap, hypotheses=cap.hypotheses[:-1])) or {}).get(
        "transport_rule"
    )


def test_study_rejects_missing_diagram(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    f = tmp_path / "tiny.mm"
    f.write_text("$c |- t $. a $a |- t $. b $p |- t $= a $.")
    out = tmp_path / "new.mm"
    assert main(["proof-cost", "sync-study", str(f), "--output", str(out)]) == 1
    assert "joint selector" in capsys.readouterr().err and not out.exists()
    assert main(["proof-cost", "extract", str(f), "--sync-lemmas", "focused"]) == 0
    rec = json.loads(capsys.readouterr().out)
    assert rec["eligible_proofs"] == 0 and rec["synchrony"]["pool"] == []


def test_directional_readout_reconstruction() -> None:
    from fractions import Fraction as Q
    from skfd.proof._disk_readings import readings, readout_search

    rows = json.loads(json.dumps(readout_search()))
    assert len(rows) == 32
    sample = Q(3, 7), Q(-1, 3)
    q = readings(sample)
    assert readings((-sample[1], sample[0])) == q[-1:] + q[:-1]
    with pytest.raises(ValueError, match="outside"):
        readings((Q(0), Q(1)))
    for row in rows:
        idx = set(row["indices"])
        known = row["known_modulus"]
        expected = len(idx) >= 3 or (
            known and bool(idx & {0, 2}) and bool(idx & {1, 3})
        )
        assert ("left_inverse" in row) == expected
        if expected:
            obs = [q[j] for j in row["indices"]]
            if known:
                obs.append(sum(q, Q(0)) / 4)
            s, x, y = [
                sum((Q(a) * b for a, b in zip(line, obs, strict=True)), Q(0))
                for line in row["left_inverse"]
            ]
            assert (x / (1 + s), y / (1 + s)) == sample
        else:
            a, b = [(Q(x), Q(y)) for x, y in row["collision"]]
            assert a != b and readings(a) != readings(b)
            assert all(readings(a)[j] == readings(b)[j] for j in idx)
            if known:
                assert sum(readings(a)) == sum(readings(b))


def _toy_square(n: int) -> bytes:
    """A small grammar for the four inference names used by the factor detector."""
    p = "-. " * n + "ph"
    w = "wph " + "wn " * n
    return f"""
    $c |- wff class -. ( ) -> o. = _I |` $.
    $v ph A B C D P $.
    wph $f wff ph $. cA $f class A $. cB $f class B $. cC $f class C $.
    cD $f class D $. cP $f class P $.
    wn $a wff -. ph $. cid $a class _I $.
    ccom $a class ( A o. B ) $. cres $a class ( A |` B ) $.
    coass $a |- ( ( A o. B ) o. C ) = ( A o. ( B o. C ) ) $.
    ${{ e1 $e |- A = B $. e2 $e |- ( ph -> B = C ) $.
      eqtrid $a |- ( ph -> A = C ) $. $}}
    ${{ e3 $e |- ( ph -> A = B ) $. e4 $e |- ( ph -> B = C ) $.
      eqtrd $a |- ( ph -> A = C ) $. $}}
    ${{ e5 $e |- ( ph -> A = B ) $.
      coeq2d $a |- ( ph -> ( C o. A ) = ( C o. B ) ) $. $}}
    ${{ h1 $e |- ( {p} -> ( B o. C ) = P ) $.
       h2 $e |- ( {p} -> ( A o. P ) = ( _I |` D ) ) $.
       example $p |- ( {p} -> ( ( A o. B ) o. C ) = ( _I |` D ) ) $=
       {w} cA cB ccom cC ccom cA cB cC ccom ccom cid cD cres cA cB cC coass
       {w} cA cB cC ccom ccom cA cP ccom cid cD cres {w} cB cC ccom cP cA
       h1 coeq2d h2 eqtrd eqtrid $. $}}
    """.encode()


def test_factor_cut_charges_definition_and_can_use_one_caller() -> None:
    from skfd.proof.extract import extract

    data = _toy_square(50)
    assert (
        extract(data, normal_lemmas="port", sync_lemmas="factor", minimum=2).data
        == data
    )
    short = _toy_square(0)
    assert (
        extract(short, normal_lemmas="port", sync_lemmas="factor", minimum=1).data
        == short
    )
    ans = extract(data, normal_lemmas="port", sync_lemmas="factor", minimum=1)
    assert ans.report["callers"] == ans.report["inlined_equal"] == 1
    # Old proof 3*51+38, new call 51+5+2+1, helper 41.
    assert ans.report["controlled_savings"] == 3 * 51 + 38 - (51 + 5 + 2 + 1) - 41
    assert b"port1" in ans.data and ans.data.count(b"$p ") == 2
    with pytest.raises(ValueError, match="depth"):
        extract(data, sync_lemmas="factor", minimum=1, depth=2)
    with pytest.raises(ValueError, match="minimum"):
        extract(data, sync_lemmas="focused", minimum=1)


def test_generic_context_cuts_without_rigidity_anchors() -> None:
    from skfd.proof.extract import extract

    data = _toy_square(50)
    for mode in ("guided", "all"):
        if mode == "guided":
            guided = extract(
                data,
                root="example",
                minimum=1,
                rigidity_lemmas="guided",
                normal_lemmas="trial",
            )
            assert guided.data == data and guided.report["eligible_proofs"] == 0
        else:
            ans = extract(
                data,
                root="example",
                minimum=1,
                rigidity_lemmas="all",
                normal_lemmas="trial",
            )
            assert (
                ans.report["controlled_savings"] == 91
                and ans.report["inlined_equal"] == 1
            )
    with pytest.raises(ValueError, match="endpoint"):
        extract(data, minimum=1, rigidity_lemmas="guided")
    with pytest.raises(ValueError, match="competing"):
        extract(
            data, minimum=1, root="example", rigidity_lemmas="all", sync_lemmas="factor"
        )
