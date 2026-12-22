"""R6 controls. Observe actual projections independently of cache counters."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import pytest

from skfd.analysis import AnalysisCache, analyze, blocks
from skfd.analysis.snapshot import Snapshot
from skfd.lint import plan
from skfd.proof.slice import Contract, Formula, Hypothesis, Pair


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []
    project = Contract.from_active

    def count(
        hyps: tuple[Hypothesis, ...],
        expr: Formula,
        variables: frozenset[str],
        dv: frozenset[Pair],
        *,
        groups: Iterable[frozenset[str]] = (),
    ) -> Contract:
        out = project(hyps, expr, variables, dv, groups=groups)
        calls.append(out.conclusion)
        return out

    monkeypatch.setattr(Contract, "from_active", staticmethod(count))
    monkeypatch.setattr(blocks, "_MIN", 1)
    monkeypatch.setattr(blocks, "_WINDOW", 512)
    monkeypatch.delenv("SKFD_PATH", raising=False)
    return calls


def row(text: str) -> str:
    assert len(text) <= 300
    return text.rjust(300) + "\n"


def check(
    src: Path, text: str, calls: list[tuple[str, ...]], rebuilt: list[str]
) -> Snapshot:
    src.write_text(text)
    expected = analyze(src)
    cache = AnalysisCache(src.parent / "cache")
    calls.clear()
    actual = analyze(src, cache=cache)
    assert actual == expected
    assert plan().run(actual) == plan().run(expected)
    assert [" ".join(c) for c in calls] == rebuilt
    assert cache.stats.frames_built == len(rebuilt)
    assert cache.stats.frames_built + cache.stats.frames_reused == sum(
        d.kind in ("$a", "$p") for d in actual.declarations.values()
    )
    return actual


def test_insert_unrelated_float_before_mandatory_and_pop(
    tmp_path: Path, calls: list[tuple[str, ...]]
) -> None:
    src = tmp_path / "local.mm"
    head = "$c T $. $v x y z $. "
    tail = (
        row("fx $f T x $. a $a T x $. ${ h $e T x $.")
        + row("fy $f T y $. b $a T y $. $} c $a T x $.")
        + row("g $p T x $= ( a ) B $.")
    )
    check(src, head + tail, calls, ["T x", "T y", "T x", "T x"])
    q = check(src, head + "fz $f T z $. " + tail, calls, [])
    assert [h.label for h in q.contract("b").hypotheses] == ["fx", "h", "fy"]
    assert q.direct_calls("g") == {"a": 1}
    check(src, head + tail, calls, [])


def test_absent_lookup_becomes_bound_in_essential_only(
    tmp_path: Path, calls: list[tuple[str, ...]]
) -> None:
    src = tmp_path / "local.mm"
    tail = row("a $a T x $. ${ h $e T y $. b $a T x $. $} c $a T y $.")
    root = row("$v x y $. fx $f T x $. $d x y $.")
    check(src, root + tail, calls, ["T x", "T x", "T y"])
    q = check(src, root + row("fy $f T y $.") + tail, calls, ["T x", "T y"])
    assert q.contract("b").disjoint == {("x", "y")}
    assert [h.label for h in q.contract("b").hypotheses] == ["fx", "fy", "h"]
    check(src, root + tail, calls, ["T x", "T y"])


def test_dv_changes_only_for_jointly_mandatory_variables(
    tmp_path: Path, calls: list[tuple[str, ...]]
) -> None:
    src = tmp_path / "local.mm"
    root = "fx $f T x $. fy $f T y $. fz $f T z $. "
    tail = row("a $a T x $. b $a T x y $. ${ e $e T x $. c $a T z $. $}")
    check(src, row(root + "$d x y $.") + tail, calls, ["T x", "T x y", "T z"])
    check(src, row(root + "$d x y z $.") + tail, calls, ["T z"])
    check(src, row(root + "$d x y $. $d x z $. $d y z $.") + tail, calls, [])
    check(src, row(root + "$d y z $.") + tail, calls, ["T x y", "T z"])


def test_rebind_detects_order_names_types_and_duplicate_floats(
    tmp_path: Path, calls: list[tuple[str, ...]]
) -> None:
    src = tmp_path / "local.mm"
    tail = row("a $a T x $. b $a T y $.")
    prefix = "fx $f T x $. h $e T z $. "
    check(src, row(prefix) + tail, calls, ["T x", "T y"])
    for new in [
        "h $e T z $. fx $f T x $.",
        "h $e T z $. fx $f U x $.",
        "h $e T z $. gx $f U x $.",
        "h $e T z $. gx $f U x $. fx $f T x $.",
    ]:
        check(src, row(new) + tail, calls, ["T x"])
    check(src, row(new.replace("T z", "T x")) + tail, calls, ["T x", "T y"])


def test_relevant_entry_positions_and_local_offsets_after_pop(
    tmp_path: Path, calls: list[tuple[str, ...]]
) -> None:
    src = tmp_path / "local.mm"
    root = row("fx $f T x $. ${ fy $f T y $. h $e T x $.")
    # Use both entry and new local hypotheses, then pop into an incoming
    # scope and introduce another local at a formerly occupied position.
    body = row("ez $f T z $. a $a T y z $. $} kz $f T z $. b $a T x z $.")
    check(src, root + body, calls, ["T y z", "T x z"])
    src.write_text(row("un $f T u $. " + root.strip() + " f $f T v $.") + body)
    cache = AnalysisCache(tmp_path / "cache")
    calls.clear()
    actual = analyze(src, cache=cache)
    assert [h.label for h in actual.contract("a").hypotheses] == ["fx", "fy", "h", "ez"]
    assert [h.label for h in actual.contract("b").hypotheses] == ["fx", "kz"]
    assert not calls
    assert cache.stats.block_hits == 1 and cache.stats.block_writes == 1
    assert cache.stats.scope_misses == cache.stats.frame_checks == 0
    assert actual == analyze(src)


def test_incoming_essential_expands_reads_and_local_float_activates_dv(
    tmp_path: Path, calls: list[tuple[str, ...]]
) -> None:
    src = tmp_path / "local.mm"
    # The block has no literal y. Only the incoming essential reads it.
    # z is bound inside this block, too late for an entry-only variable list.
    tail = row("fz $f T z $. a $a T z $. b $a T $.")
    head = "fy $f T y $. h $e T y $. "
    check(src, row(head) + tail, calls, ["T z", "T"])
    q = check(src, row(head + "$d y z $.") + tail, calls, ["T z"])
    assert q.contract("a").disjoint == {("y", "z")}
    check(src, row(head.replace("fy", "hy") + "$d y z $.") + tail, calls, ["T z", "T"])


def test_unread_by_contract_still_binds_proof_slots(
    tmp_path: Path, calls: list[tuple[str, ...]]
) -> None:
    from skfd.analysis import Fact

    src = tmp_path / "local.mm"
    first = row("a $a T $. fx $f T x $.")
    proof = row("g $p T $= ( fx a ) AB $.")
    q = check(src, first + proof, calls, ["T", "T"])
    assert q.direct_calls("g") == {"a": 1}
    q = check(src, first.replace("fx", "other") + proof, calls, [])
    assert Fact.CALLS in q.unavailable and "fx" in q.unavailable[Fact.CALLS]


def test_row_damage_and_eviction_cannot_change_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, calls: list[tuple[str, ...]]
) -> None:
    import sqlite3
    from contextlib import closing

    from skfd.analysis import cache as storage

    src = tmp_path / "local.mm"
    data = "fx $f T x $. a $a T x $. b $a T $."
    check(src, data, calls, ["T x", "T"])
    db = next((tmp_path / "cache").glob("*.sqlite3"))
    # A valid record copied under the wrong key is still corrupt.
    with closing(sqlite3.connect(db)) as conn:
        conn.execute(
            "UPDATE frames_v1 SET value=(SELECT value FROM frames_v1 ORDER BY rowid LIMIT 1) WHERE rowid=2"
        )
        conn.commit()
    src.write_text(" " + data)
    cache = AnalysisCache(tmp_path / "cache")
    calls.clear()
    q = analyze(src, cache=cache)
    assert calls == [("T",)]
    assert q == analyze(src)
    assert (
        cache.stats.errors
        == cache.stats.frame_writes
        == cache.stats.frames_rebound
        == 1
    )
    monkeypatch.setattr(storage, "_FRAME_BUDGET", 1)
    src.write_text(data.replace("T x $. a", "U x $. a"))
    small = AnalysisCache(tmp_path / "cache")
    assert analyze(src, cache=small) == analyze(src)
    assert small.stats.frame_evictions == 2
    check(src, " " + src.read_text(), calls, ["T x", "T"])


def test_rolling_scope_edits_match_fresh_snapshots(
    tmp_path: Path, calls: list[tuple[str, ...]]
) -> None:
    from random import Random

    rng = Random(3306)
    src = tmp_path / "local.mm"
    slots = ["fx $f T x $.", "fy $f T y $.", "fz $f T z $.", "u $f U u $."]
    opts = ["", "$d x z $.", "$d y z $.", "$d z x y $.", "$d x y $. $d y z $."]
    for _ in range(100):
        floats = rng.sample(slots, k=rng.randrange(5))
        cut = rng.randrange(len(floats) + 1)
        head = " ".join(floats[:cut]) + " " + rng.choice(opts)
        head += " ${ " + " ".join(floats[cut:])
        if rng.randrange(2):
            head += " e $e T " + rng.choice("xyzu") + " $."
        src.write_text(
            row(head + " " + rng.choice(opts))
            + row("a $a T x $. ${ mid $e T y $. b $a T z $. $}")
            + row("c $a T y z $. $} late $f T y $. d $a T x y $.")
        )
        expected = analyze(src)
        cache = AnalysisCache(tmp_path / "cache")
        calls.clear()
        actual = analyze(src, cache=cache)
        assert actual == expected
        assert plan().run(actual) == plan().run(expected)
        assert len(calls) == cache.stats.frames_built == 4 - cache.stats.frames_reused
