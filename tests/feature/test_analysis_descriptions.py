"""R8 controls for shared syntax, positive and negative name dependencies."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from skfd.analysis import AnalysisCache, Fact, Unavailable, analyze
from skfd.analysis import descriptions as docs
from skfd.analysis.snapshot import Snapshot
from skfd.analysis.source import Source
from skfd.cli import main
from skfd.interop.mm import IncludeGraph
from skfd.lint import plan

_DOCS = plan(select=["RV001", "RV002", "RV003"])
_READER = "$( See ~future and ~ future .\n~ stable . ~ future . $) here $a T $.\n"
_BASE = _READER + "$( Fixed. $) stable $a T $.\n"


def review(entry: Path, text: str) -> tuple[AnalysisCache, list[tuple[str, int, str]]]:
    entry.write_text(text)
    cache = AnalysisCache(entry.parent / "cache")
    q = analyze(entry, requested=_DOCS.requires, cache=cache)
    actual = _DOCS.run(q)
    fresh = analyze(entry, requested=_DOCS.requires)
    assert q == fresh
    assert actual == _DOCS.run(fresh)
    assert not cache.stats.frames_built and not cache.stats.calls_built
    return cache, [(f.label, f.line, f.message) for f in actual.findings]


def test_forward_change_rebinds_only_the_read_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = tmp_path / "entry.mm"
    first, missing = review(entry, _BASE)
    assert first.stats.texts_scanned == 2 and first.stats.targets_checked == 2
    assert missing == [
        ("here", i, "Unresolved description reference ~ future") for i in (1, 1, 2)
    ]
    reads: list[str] = []
    original = Snapshot.has_assertion

    def lookup(q: Snapshot, key: str) -> bool:
        reads.append(key)
        return original(q, key)

    def fail(*args: object) -> None:
        raise AssertionError("an unchanged comment was scanned")

    monkeypatch.setattr(Snapshot, "has_assertion", lookup)
    monkeypatch.setattr(docs, "scan", fail)
    for tail, expected, changed in [
        ("", 3, False),
        ("$( Fixed. $) other $a T $.", 3, False),
        ("$( Fixed. $) future $a T $.", 0, True),
        ("$( Fixed. $) future $p T $= stable $.", 0, False),
        ("future $e T $.", 3, True),
        ("", 3, False),
    ]:
        entry.write_text(_BASE + tail)
        cache = AnalysisCache(tmp_path / "cache")
        reads.clear()
        result = _DOCS.run(analyze(entry, requested=_DOCS.requires, cache=cache))
        assert len(result.findings) == expected
        assert reads == (["future"] if changed else [])
        assert cache.stats.targets_checked == int(changed)
        assert cache.stats.targets_reused == 2 - int(changed)
        assert not cache.stats.texts_scanned


def test_one_scan_three_rules_and_raw_query_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = tmp_path / "main.mm"
    entry.write_text(_BASE + _READER.replace("here", "reader"))
    original = docs.scan
    seen: list[docs.Words] = []

    def trace(words: docs.Words) -> docs.Markup:
        seen.append(words)
        return original(words)

    monkeypatch.setattr(docs, "scan", trace)
    q = analyze(entry)
    expected = q.description("reader")
    assert not seen
    _DOCS.run(q)
    _DOCS.run(q)
    assert len(seen) == 2
    assert q.description("reader") == expected
    assert expected[0] == (4, "See")


def test_relocate_edit_and_escape(tmp_path: Path) -> None:
    src = tmp_path / "a.mm"
    before, old = review(src, _BASE)
    assert before.stats.texts_scanned == 2
    cache, moved = review(tmp_path / "b.mm", "\n\n" + _BASE.replace("See ", "See   "))
    assert cache.stats.texts_scanned == 0
    assert [x[1] for x in moved] == [i + 2 for _, i, _ in old]
    cache, changed = review(
        src,
        _BASE.replace(
            "~future", "` ~hidden ` ~~ignored ~mmfile ~ https://x ~x"
        ).replace("~ stable", "~\n stable"),
    )
    assert cache.stats.texts_scanned == 1 and cache.stats.targets_checked == 1
    assert [(i, m.split()[-1]) for _, i, m in changed] == [
        (1, "x"),
        (1, "future"),
        (3, "future"),
    ]
    _, edges = review(
        src,
        "$( ` math ` ` first\n` ` last $) a $a T $.\n$( tail ~ $) b $a T $.\n"
        "$( $j ~ don't ` $) c $a T $. $( #### ~ hide $) d $a T $.\n"
        "$( ~ ~target ` ~hidden $) e $a T $.",
    )
    assert edges == [
        ("a", 2, "Unpaired math backtick"),
        ("b", 3, "Missing ~ target"),
        ("c", 4, "No leading description"),
        ("d", 4, "No leading description"),
        ("e", 5, "Unpaired math backtick"),
        ("e", 5, "Unresolved description reference ~ target"),
    ]


def test_include_edit_and_lexical_plan_isolation(tmp_path: Path) -> None:
    entry = tmp_path / "entry.mm"
    part = tmp_path / "child.mm"
    text = " " * 18000 + _BASE + "$[ child.mm $]\nend $p T $= stable $."
    part.write_text("$v x $.")
    first, expected = review(entry, text)
    assert first.stats.block_writes and not first.stats.frames_built
    part.write_text("$( Fixed. $) future $a T $.")
    changed, actual = review(entry, text)
    assert changed.stats.block_hits and changed.stats.targets_checked == 1
    assert len(actual) == len(expected) - 3
    assert analyze(entry, cache=changed) == analyze(entry)
    part.write_text("future $f T x $.")
    assert review(entry, text)[1] == expected
    part.unlink()
    with pytest.raises(ValueError, match="missing inclusion"):
        analyze(entry, cache=changed, requested=_DOCS.requires)


def test_unknown_names_selective_queries_and_retirement(tmp_path: Path) -> None:
    src = tmp_path / "main.mm"
    src.write_text(_BASE)
    cache = AnalysisCache(tmp_path / "cache")
    source = Source(src, {}, requested={Fact.DESCRIPTIONS}, cache=cache)
    list(source.statements(IncludeGraph(tmp_path)))
    q = source.snapshot()
    assert _DOCS.consume(source).skipped == {"RV003": "Not requested"}
    assert not cache.stats.targets_checked
    assert docs.markup(q)["here"][1].first == "See"
    with pytest.raises(Unavailable):
        docs.markup(source.snapshot())
    with pytest.raises(Unavailable):
        docs.absent_names(q, frozenset({"future"}))


def test_provider_only_and_ambiguous_exports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "main.mm"
    src.write_text(" " * 18000 + _BASE)
    for name in ("p", "q"):
        Path(name + ".mm").write_text("$c T $. future $a T $.")
        assert main(["install", name + ".mm"]) == 0
    for imports, expected, lookups in [
        ((), 3, 2),
        (("p",), 0, 1),
        (("p", "q"), 0, 0),
        (("q",), 0, 0),
        ((), 3, 1),
    ]:
        c = AnalysisCache(tmp_path / "cache")
        q = analyze(src, imports=imports, requested=_DOCS.requires, cache=c)
        assert len(_DOCS.run(q).findings) == expected
        assert q._name_revision is not None
        assert c.stats.targets_checked == lookups


def test_storage_failure_eviction_and_damage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = tmp_path / "entry.mm"
    cache, expected = review(entry, _BASE)
    db = next(cache.directory.glob("*.sqlite3"))
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("UPDATE docs_v1 SET value=x'00'")
        conn.commit()
    repaired, observed = review(entry, _BASE)
    assert observed == expected and repaired.stats.errors >= 2
    monkeypatch.setattr("skfd.analysis.cache._DOC_BUDGET", 1)
    limited, _ = review(entry, _BASE.replace("See", "Read"))
    assert limited.stats.doc_evictions
    again, _ = review(entry, _BASE)
    assert again.stats.texts_scanned == 2
    blocked = AnalysisCache(db)
    assert (
        len(_DOCS.run(analyze(entry, cache=blocked, requested=_DOCS.requires)).findings)
        == 3
    )
    assert blocked.stats.errors


def test_legacy_query_adapter_keeps_absolute_lines(tmp_path: Path) -> None:
    from types import SimpleNamespace
    from typing import cast
    from skfd.analysis import Queries

    src = tmp_path / "entry.mm"
    src.write_text("\n\n" + _BASE + "$( x ` $) last $a T $.")
    q = analyze(src, requested=_DOCS.requires)
    legacy = cast(
        Queries,
        SimpleNamespace(
            entry=q.entry,
            imports=q.imports,
            compared_imports=q.compared_imports,
            declarations=q.declarations,
            unavailable=q.unavailable,
            description=q.description,
            has_assertion=q.has_assertion,
        ),
    )
    assert _DOCS.run(legacy) == _DOCS.run(q)
    assert [f.line for f in _DOCS.run(legacy).findings] == [3, 3, 4, 6]


def test_name_only_duplicate_shadow_and_removed_read(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    src.write_text(_BASE)
    cache = AnalysisCache(tmp_path / "cache")
    requested = frozenset(["future", "stable"])
    for extra, missing in [
        ("", {"future"}),
        ("$( Fixed. $) future $a T $.\n", set()),
        ("future $a T $. future $e T $.", {"future"}),
        ("stable $e T $.", {"future", "stable"}),
    ]:
        src.write_text(_BASE + extra)
        for facts in (_DOCS.requires, {Fact.NAMES}):
            q = analyze(src, cache=cache, requested=facts)
            assert docs.absent_names(q, requested) == missing
            assert docs.absent_names(q, frozenset(["future"])) == missing & {"future"}
            previous = cache.stats.targets_checked
            assert docs.absent_names(q, requested) == missing
            assert cache.stats.targets_checked == previous + 1


def test_query_belongs_to_its_snapshot(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    src.write_text(_BASE)
    cache = AnalysisCache(tmp_path / "cache")
    first = analyze(src, cache=cache, requested=_DOCS.requires)
    src.write_text(_BASE + "$( Fixed. $) future $a T $.")
    second = analyze(src, cache=cache, requested=_DOCS.requires)
    for view, n in [(second, 0), (first, 3), (second, 0), (first, 3)]:
        assert len(_DOCS.run(view).findings) == n
    assert cache.stats.targets_checked == 5


def test_reorder_without_changes_does_not_rewrite_membership(tmp_path: Path) -> None:
    src = tmp_path / "entry.mm"
    fixed = "$( Fixed. $) stable $a T $.\n"
    review(src, _READER + fixed)
    moved, results = review(src, fixed + _READER)
    assert [i for _, i, _ in results] == [2, 2, 3]
    assert moved.stats.targets_checked == 0
    assert moved.stats.doc_writes == 0


def test_whole_file_key_never_uses_stat_or_a_partial_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    src = tmp_path / "main.mm"
    start = " " * 18000 + _BASE
    tail = "$( Fixed. $) future $a T $.\n"
    src.write_text(start + tail)
    stamp = src.stat()
    for text, expected in [
        (tail, 0),
        (tail, 0),
        (tail.replace("future", "absent"), 3),
        (tail, 0),
    ]:
        src.write_text(start + text)
        os.utime(src, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        cache = AnalysisCache(tmp_path / "cache")
        query = analyze(src, requested=_DOCS.requires, cache=cache)
        assert len(_DOCS.run(query).findings) == expected
        assert query._name_revision is not None

    monkeypatch.setattr("skfd.analysis.blocks._WINDOW", 16384)
    cache = AnalysisCache(tmp_path / "cache")
    query = analyze(src, requested=_DOCS.requires, cache=cache)
    assert cache.stats.block_fallbacks
    assert query._name_revision is None
    assert not _DOCS.run(query).findings


def test_hot_bucket_retains_the_current_batch(tmp_path: Path) -> None:
    from hashlib import sha256

    texts: list[str] = []
    number = 0
    while len(texts) < 513:
        text = f"note-{number}"
        number += 1
        if sha256(text.encode()).digest()[0] == 0:
            texts.append(text)
    cache = AnalysisCache(tmp_path / "cache")
    old = {t: (1, t) for t in texts[:-1]}
    docs.project(old, cache)
    assert cache.stats.doc_writes == 1
    current = {t: (2, t) for t in texts[-2:]}
    assert docs.project(current, cache) == docs.project(current, None)
    assert cache.stats.texts_scanned == 513 and cache.stats.texts_reused == 1
    docs.project(current, cache)
    assert cache.stats.texts_reused == 3
    docs.project({texts[0]: (1, texts[0])}, cache)
    assert cache.stats.texts_scanned == 514
