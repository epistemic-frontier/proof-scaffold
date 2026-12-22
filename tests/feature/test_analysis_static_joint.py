"""A complete token stream can certify positions, even after a binding error."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from skfd.analysis import AnalysisCache, blocks, cache
from skfd.interop import static_index, static_storage
from skfd.interop.static_blocks import StaticBlocks, _reader_key
from skfd.interop.static_index import ReaderIndex
from tests.feature.test_analysis_static_recovery import block, run

FILL = " ".join(f"t{i} $p T $= a $." for i in range(64))


@pytest.fixture(autouse=True)
def small(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(blocks, "_MIN", 1)
    monkeypatch.setattr(blocks, "_WINDOW", 4096)
    monkeypatch.setattr(static_index, "_LARGE", 2)
    monkeypatch.setattr(static_storage, "_LARGE", 2)
    monkeypatch.delenv("SKFD_PATH", raising=False)


def prefix(removed: str) -> str:
    return block(" ".join(f"{n} $a T $." for n in "ABCDa" if n not in removed))


def test_edit_retry_overlap_undo_and_single_name(tmp_path: Path) -> None:
    # A is also a math token and part of the compressed code. B occurs twice.
    body = block(
        "p $p A $= ( D B B C ) ABC $. q $p T $= A B $. r $p T $= C D $. " + FILL
    )
    assert not run(tmp_path, prefix("") + body)[1]
    for removed, hits, writes, rows, first in [
        ("AB", 0, 2, 67, "BA"),
        ("AB", 2, 0, 0, "BA"),
        ("ABC", 2, 1, 67, "BAC"),
        ("ACD", 2, 1, 67, "DAC"),
        ("CD", 2, 0, 0, "DC"),
        ("", 0, 0, 0, ""),
        ("A", 1, 0, 0, "A"),
        ("ABCD", 4, 0, 0, "DAC"),
    ]:
        stats, errors = run(tmp_path, prefix(removed) + body)
        assert "".join(s.split("'")[1] for s in errors) == first
        assert stats.static_projection_hits == hits
        assert stats.static_projection_writes == writes
        assert stats.static_joint_rows == rows
        assert stats.static_joint_names == (writes if rows else 0)
        assert stats.static_joint_mixed == int(bool(hits and rows))
        assert not stats.static_projection_rows and not stats.static_replayed_rows
        assert not stats.errors
    moved = block(FILL + " p $p T $= B A C D $.")
    assert not run(tmp_path, prefix("") + moved)[1]
    changed, errors = run(tmp_path, prefix("ABCD") + moved)
    assert len(errors) == 1 and not changed.static_projection_hits
    assert changed.static_joint_rows == 65 and changed.static_projection_writes == 4
    assert run(tmp_path, prefix("ABCD") + body)[0].static_projection_hits == 4


def test_mixed_schedule_checks_both_paths_after_scope_exit(tmp_path: Path) -> None:
    start = block("a $a T $. A $a T $. B $a T $. C $a T $. ${ $v v $.")
    first = block("a $a T $. C $a T $. ${ A $e T $. B $e T $.")
    second = block("a $a T $. ${ A $e T $. B $e T $. C $e T $.")
    tail = block("u $p T $= A B C $. $} x $p T $= C A $. y $p T $= B C $. " + FILL)
    assert not run(tmp_path, start + tail)[1]
    assert run(tmp_path, first + tail)[0].static_projection_writes == 2
    for saved in (2, 3):
        stats, issues = run(tmp_path, second + tail)
        assert stats.static_projection_hits == saved
        assert stats.static_joint_mixed == int(saved == 2)
        assert stats.static_name_checks == 7
        assert issues == [
            "x uses unknown or inactive label 'C'",
            "y uses unknown or inactive label 'B'",
        ]


def test_republish_former_locals_and_partial_eviction(tmp_path: Path) -> None:
    declarations = "A $a T $. B $a T $. C $a T $. "
    text = "p $p T $= C B $. q $p T $= B A $. " + FILL
    original = block("a $a T $.") + block(declarations + text)
    assert not run(tmp_path, original)[1]
    moved = block("a $a T $. " + declarations) + block(text)
    stats, issues = run(tmp_path, moved)
    assert not issues and stats.static_projection_writes == 3
    with closing(sqlite3.connect(tmp_path / "cache" / cache._DATABASE)) as db:
        keys = [
            k
            for (k,) in db.execute("SELECT key FROM static_v1")
            if k.startswith(cache._PROJECTION_PREFIX)
        ]
        assert len(keys) == 3
        db.execute("DELETE FROM static_v1 WHERE key=?", (keys[0],))
        db.commit()
    stats, issues = run(tmp_path, block("a $a T $.") + block(text))
    assert stats.static_guard_misses == 1 and stats.static_projection_hits == 2
    assert stats.static_joint_names == 1 and stats.static_projection_writes == 1
    assert [s.split("'")[1] for s in issues] == ["C", "B"]
    assert not run(tmp_path, moved)[1]


def test_truncated_joint_walk_leaves_no_partial_projection(tmp_path: Path) -> None:
    proofs = [(f"r{i}", "T $= B A") for i in range(32)]
    body = block(" ".join(f"{label} $p {data} $." for label, data in proofs))
    assert not run(tmp_path, prefix("") + body)[1]
    events: list[blocks.Event] = [
        (1, label, "$p", data, 0, "") for label, data in proofs
    ]
    handle = AnalysisCache(tmp_path / "cache")
    with handle.session() as db:
        owner = StaticBlocks([], [(tmp_path, 1, set())], set(), set(), set())
        with owner.observe(db, events):
            for _ in range(31):
                assert owner.proof(proofs[0][1].split()) == (True, True)
        owner.finish(db)
        assert handle.stats.static_joint_rows == 31
        assert not handle.stats.static_projection_writes
        assert ReaderIndex(db).projection(_reader_key(proofs), "A", 32) is None
    stats, issues = run(tmp_path, prefix("AB") + body)
    assert len(issues) == 32 and stats.static_projection_writes == 2


@pytest.mark.parametrize(
    ("width", "size", "persist"),
    [
        (2, 31, False),
        (2, 32, True),
        (3, 47, False),
        (3, 48, True),
        (4, 63, False),
        (4, 64, True),
        (8, 127, False),
        (8, 128, True),
        (9, 200, False),
        (32, 512, False),
    ],
)
def test_length_and_width_budget(
    tmp_path: Path,
    width: int,
    size: int,
    persist: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(blocks, "_WINDOW", 32768)
    names = [f"a{i}" for i in range(width)]
    lead = " ".join(f"{name} $a T $." for name in names)

    def head(text: str) -> str:
        return (text + " x $a T $.").rjust(16400) + "\n"

    body = "p $p T $= ( " + " ".join(names + names) + " ) A $. "
    body += " ".join(f"b{i} $p T $= x $." for i in range(size - 1))
    assert not run(tmp_path, head(lead) + body)[1]
    for retry in (False, True):
        stats, errors = run(tmp_path, head("") + body)
        assert errors == ["p uses unknown or inactive label 'a0'"]
        hit = persist and retry
        assert stats.static_joint_rows == (0 if hit else size)
        assert stats.static_joint_pairs == (0 if hit else width)
        assert stats.static_projection_hits == width * hit
        assert stats.static_projection_writes == width * (persist and not retry)
        assert not stats.static_replayed_rows


def test_long_fragment_is_never_truncated(tmp_path: Path) -> None:
    body = block(
        "p $p T $= A B $. " + " ".join(f"s{i} $p T $= A $." for i in range(64))
    )
    assert not run(tmp_path, prefix("") + body)[1]
    for retry in (False, True):
        stats, errors = run(tmp_path, prefix("AB") + body)
        assert len(errors) == 65 and errors[-1].startswith("s63 ")
        assert stats.static_joint_rows == 65 and stats.static_joint_pairs == 66 - retry
        assert stats.static_projection_hits == int(retry)
        assert stats.static_projection_writes == int(not retry)
        assert stats.static_joint_mixed == int(retry)


def test_joint_repairs_share_the_existing_walk_budget(tmp_path: Path) -> None:
    text = "".join(
        block(
            f"x{j} $p T $= D C B A $. "
            + " ".join(f"p{j}-{i} $p T $= a $." for i in range(63))
        )
        for j in range(6)
    )
    assert not run(tmp_path, prefix("") + text)[1]
    for hits, writes, streams in [(0, 16, 6), (16, 8, 2), (24, 0, 0)]:
        stats, errors = run(tmp_path, prefix("ABCD") + text)
        assert len(errors) == 6 and all(error.endswith("'D'") for error in errors)
        assert stats.static_joint_streams == streams
        assert stats.static_projection_hits == hits
        assert stats.static_projection_writes == writes
        assert not stats.static_budget_scans and not stats.static_replayed_rows


def test_incomplete_move_cannot_publish_a_new_guard(tmp_path: Path) -> None:
    declarations = "A $a T $. B $a T $. C $a T $. "
    proof = "last $p T $= B C A $."
    assert not run(
        tmp_path, block("a $a T $.") + block(declarations + FILL + " " + proof)
    )[1]
    events: list[blocks.Event] = [
        (1, f"t{i}", "$p", "T $= a", 0, "") for i in range(64)
    ] + [(1, "last", "$p", "T $= B C A", 0, "")]
    handle = AnalysisCache(tmp_path / "cache")
    with handle.session() as db:
        owner = StaticBlocks([], [(tmp_path, 1, set())], set(), set(), set("aABC"))
        with owner.observe(db, events):
            for _ in range(64):
                assert owner.proof(["T", "$=", "a"]) == (True, False)
        owner.finish(db)
        assert handle.stats.static_joint_rows == 64
        assert not handle.stats.static_writes
    # Only the final proof, which was never visited, uses the former locals.
    _, errors = run(tmp_path, block("a $a T $.") + block(FILL + " " + proof))
    assert errors == ["last uses unknown or inactive label 'B'"]
