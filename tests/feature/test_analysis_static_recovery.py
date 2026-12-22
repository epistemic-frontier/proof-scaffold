"""R14. Local answers require the exact previously checked proof sequence."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from skfd.analysis import AnalysisCache, blocks, cache
from skfd.interop import static_index, static_storage, style


@pytest.fixture(autouse=True)
def small(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(blocks, "_MIN", 1)
    monkeypatch.setattr(blocks, "_WINDOW", 4096)
    monkeypatch.setattr(static_index, "_LARGE", 2)
    monkeypatch.setattr(static_storage, "_LARGE", 2)
    monkeypatch.delenv("SKFD_PATH", raising=False)


def block(text: str) -> str:
    assert len(text.encode()) < 1900
    return text.rjust(2100) + "\n"


def run(root: Path, text: str) -> tuple[cache.CacheStats, list[str]]:
    path = root / "example.mm"
    path.write_text(text)
    handle = AnalysisCache(root / "cache")
    expected = style.Analysis(root, review=True)
    actual = style.Analysis(root, review=True, cache=handle)
    for result in (expected, actual):
        result.metamath(path, root, [], {}, True)
    assert (actual.issues, actual.reports, actual.files) == (
        expected.issues,
        expected.reports,
        expected.files,
    )
    return handle.stats, [issue.message for issue in actual.issues]


DECL = block("A $a T $. AA $a T $. a $a T $. b $a T $.")
GONE = block("AA $a T $. a $a T $. b $a T $.")
FILL = " ".join(f"p{i} $p T $= a $." for i in range(40))


@pytest.mark.parametrize("missing", [False, True])
def test_one_name_recovers_only_the_current_sequence(
    tmp_path: Path, missing: bool
) -> None:
    prefix = "f $p A $= a $. g $p T $= ( AA a ) A $. h $p T $= ( b A A ) A $. "
    tail = block(prefix + FILL)
    stats, errors = run(tmp_path, DECL + tail)
    assert not errors and stats.static_columns_packed == 4
    if missing:
        with closing(sqlite3.connect(tmp_path / "cache" / cache._DATABASE)) as db:
            assert db.execute("DELETE FROM static_v1 WHERE length(key)>32").rowcount > 0
            db.commit()
    initial, errors = run(tmp_path, GONE + tail)
    assert errors == ["h uses unknown or inactive label 'A'"]
    assert not initial.static_pack_reads and not initial.static_replayed_rows
    assert initial.static_projection_rows == 43 and initial.static_projection_pairs == 1
    assert initial.static_projection_writes == 1 and not initial.static_proofs_indexed
    repeated, errors = run(tmp_path, GONE + tail)
    assert len(errors) == 1 and repeated.static_projection_hits == 1
    assert not repeated.static_projection_rows and not repeated.static_writes
    assert not repeated.static_pack_reads and not repeated.static_replayed_rows
    # The same view has different visibility here. No error can be cached.
    changed, errors = run(
        tmp_path, block("A $a T $. b $a T $. a $a T $. AA $a T $.") + tail
    )
    assert not errors and changed.static_blocks_reused
    moved = block(FILL + " " + prefix)
    assert not run(tmp_path, DECL + moved)[1]
    again, errors = run(tmp_path, GONE + moved)
    assert errors == ["h uses unknown or inactive label 'A'"]
    assert not again.static_projection_hits and again.static_projection_pairs == 1
    assert run(tmp_path, GONE + tail)[0].static_projection_hits


def test_two_blocks_do_not_alias_or_overwrite_the_parent_column(tmp_path: Path) -> None:
    a = block("u $p T $= a A b $. " + FILL)
    b = block("v $p T $= ( A ) A $. w $p T $= A $.")
    assert not run(tmp_path, DECL + a + b)[1]
    stats, errors = run(tmp_path, GONE + a + b)
    assert [s.split()[0] for s in errors] == ["u", "v", "w"]
    assert stats.static_projection_pairs == 1 and stats.static_pack_hits == 1
    assert stats.static_column_pairs == 3
    assert not stats.static_replayed_rows
    assert not run(tmp_path, DECL + b + a)[1]
    assert [s.split()[0] for s in run(tmp_path, GONE + b + a)[1]] == ["v", "w", "u"]


def test_repeated_missing_cross_block_column_skips_packed_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Both projections must be usable without probing a missing global column.
    a = block("u $p T $= A $. " + FILL)
    b = block("v $p T $= A $. " + FILL.replace("p", "q").replace("$q", "$p"))
    run(tmp_path, DECL + a + b)
    with closing(sqlite3.connect(tmp_path / "cache" / cache._DATABASE)) as db:
        db.execute("DELETE FROM static_v1 WHERE length(key)>32")
        db.commit()
    first, issues = run(tmp_path, GONE + a + b)
    assert len(issues) == 2 and first.static_projection_writes == 2

    def fail(*args: object) -> bytes | None:
        raise AssertionError("already recovered both projections")

    monkeypatch.setattr(static_index, "packed_column", fail)
    again, errors = run(tmp_path, GONE + a + b)
    assert errors == issues and again.static_projection_hits == 2
    assert not again.static_projection_rows and not again.static_writes


def test_repaired_external_name_still_observes_scope_exit(tmp_path: Path) -> None:
    scope = block("a $a T $. ${ A $e T $.")
    short = block("u $p T $= A $. $} v $p T $= ( a A ) A $. " + FILL)
    assert not run(tmp_path, block("A $a T $. a $a T $. ${ $v v $.") + short)[1]
    for _ in range(2):
        stats, issues = run(tmp_path, scope + short)
        assert issues == ["v uses unknown or inactive label 'A'"]
        assert stats.static_name_checks == 2 and stats.static_proofs_rebound == 1
    assert stats.static_projection_hits == 1
    # A changed declaration can repair the second use without changing the proofs.
    changed = short.replace("u $p", "A $a T $. u $p")
    assert not run(tmp_path, block("a $a T $. ${ $v v $.") + changed)[1]


def test_projection_capacity_and_hard_pressure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = bytes(32)
    packed = static_storage._pack_key(bytes(32), 0)
    handle = AnalysisCache(tmp_path)
    with handle.session() as db:
        db.write_block(b"guard", b"x", table="static_v1")
        db.write_block(packed, b"x", table="static_v1")
    core = handle.stats.static_write_bytes
    # 16 writes at most per native walk, periodically shed a range of old entries.
    for i in range(9):
        with handle.session() as db:
            index = static_index.ReaderIndex(db)
            for j in range(30):
                index.remember(key, f"{i}-{j}", [j])
    assert handle.stats.static_projection_writes == 144
    assert handle.stats.static_projection_evictions == 48
    assert handle.stats.static_eviction_batches == 1
    assert not handle.stats.static_pack_evictions
    with handle.session() as db:
        index = static_index.ReaderIndex(db)
        assert index.projection(key, "0-0", 40) is None
        assert index.projection(key, "8-0", 40) == [0]
        assert index.projection(key, "8-29", 40) is None
    monkeypatch.setattr(cache, "_STATIC_BUDGET", core)
    last = AnalysisCache(tmp_path)
    with last.session() as db:
        static_index.ReaderIndex(db).remember(key, "last", [1])
    assert last.stats.static_projection_evictions == last.stats.static_evictions == 97
    assert last.stats.static_eviction_batches == 1
    with last.session() as db:
        assert db.read_block(b"guard", table="static_v1") == b"x"
        assert db.read_block(packed, table="static_v1") == b"x"


@pytest.mark.parametrize("raw", [b"", b"x", b"\xff\xff", b"\0\0\0\0", bytes(130)])
def test_malformed_projection_fails_closed(tmp_path: Path, raw: bytes) -> None:
    key = bytes(32)
    handle = AnalysisCache(tmp_path)
    with handle.session() as db:
        db.write_block(
            static_index._projection_key(key, "name"), raw, table="static_v1"
        )
    with handle.session() as db:
        assert static_index.ReaderIndex(db).projection(key, "name", 10) is None
    assert handle.stats.errors == 1 and not handle.stats.static_projection_hits


def test_recovery_rollback_keeps_positions_and_eviction_totals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = bytes(32)
    handle = AnalysisCache(tmp_path)
    with handle.session() as db:
        static_index.ReaderIndex(db).remember(key, "saved", [0, 2])
    original = cache._trim_static

    def fail(conn: sqlite3.Connection, stats: cache.CacheStats) -> tuple[int, int]:
        original(conn, stats)
        assert stats.static_projection_evictions == 2
        raise sqlite3.OperationalError("simulated commit failure")

    with monkeypatch.context() as patch:
        patch.setattr(cache, "_STATIC_BUDGET", handle.stats.static_write_bytes)
        patch.setattr(cache, "_trim_static", fail)
        with handle.session() as db:
            static_index.ReaderIndex(db).remember(key, "later", [1])
    assert handle.stats.errors == 1
    assert (
        handle.stats.static_projection_evictions == handle.stats.static_evictions == 0
    )
    assert (
        handle.stats.static_reclaimed_bytes == handle.stats.static_eviction_batches == 0
    )
    with handle.session() as db:
        index = static_index.ReaderIndex(db)
        assert index.projection(key, "saved", 3) == [0, 2]
        assert index.projection(key, "later", 3) is None


def test_large_projection_is_not_truncated(tmp_path: Path) -> None:
    key = bytes(32)
    handle = AnalysisCache(tmp_path)
    with handle.session() as db:
        index = static_index.ReaderIndex(db)
        index.remember(key, "fits", list(range(64)))
        index.remember(key, "too-many", list(range(65)))
        index.remember(key, "too-far", [1 << 16])
        assert index.projection(key, "fits", 64) == list(range(64))
        assert index.projection(key, "too-many", 65) is None
        assert index.projection(key, "too-far", (1 << 16) + 1) is None
    assert handle.stats.static_projection_writes == 1 and not handle.stats.errors


def test_streamed_pair_scope_exit_and_first_error(tmp_path: Path) -> None:
    good = block("A $a T $. B $a T $. a $a T $. ${ $v v $.")
    scoped = block("a $a T $. ${ A $e T $. B $e T $.")
    tail = block("u $p T $= A B $. $} x $p T $= ( a B A ) A $. y $p T $= A B $.")
    assert not run(tmp_path, good + tail)[1]
    stats, issues = run(tmp_path, scoped + tail)
    assert stats.static_pair_streams == 1 and stats.static_pair_rows == 3
    assert stats.static_name_checks == 6 and stats.static_proofs_rebound == 2
    assert issues == [
        "x uses unknown or inactive label 'B'",
        "y uses unknown or inactive label 'A'",
    ]


def test_streamed_pair_republishes_former_locals_and_promotes_repeats(
    tmp_path: Path,
) -> None:
    left = "A $a T $. B $a T $. "
    proofs = "p $p T $= A B $. q $p T $= A $. "
    first = block("a $a T $.") + block(left + proofs)
    assert not run(tmp_path, first)[1]
    moved = block("a $a T $. " + left) + block(proofs)
    stats, issues = run(tmp_path, moved)
    assert not issues and stats.static_pair_streams == 1
    assert not stats.static_column_reads
    assert not run(tmp_path, moved + block("r $p T $= B A $."))[1]
    removed = block("a $a T $.") + block(proofs) + block("r $p T $= B A $.")
    stats, issues = run(tmp_path, removed)
    assert stats.static_pair_streams == 1 and stats.static_pair_rows == 2
    assert stats.static_column_reads == 2 and not stats.static_replayed_rows
    assert issues == [
        "p uses unknown or inactive label 'A'",
        "q uses unknown or inactive label 'A'",
        "r uses unknown or inactive label 'B'",
    ]


@pytest.mark.parametrize("size", [31, 32])
def test_streaming_persists_at_projection_threshold(tmp_path: Path, size: int) -> None:
    both = block("a $a T $. b $a T $. c $a T $.")
    few = block("c $a T $.")
    text = "p $p a $= ( b a c a ) C $. " + " ".join(
        f"p{i} $p T $= c $." for i in range(size - 1)
    )
    tail = block(text)
    assert not run(tmp_path, both + tail)[1]
    for repeat in (False, True):
        stats, issues = run(tmp_path, few + tail)
        assert issues == ["p uses unknown or inactive label 'b'"]
        assert stats.static_pair_rows == (size if size < 32 or not repeat else 0)
        assert stats.static_joint_pairs == (2 if stats.static_pair_rows else 0)
        assert stats.static_projection_writes == (2 if size >= 32 and not repeat else 0)
        assert stats.static_projection_hits == (2 if size >= 32 and repeat else 0)
