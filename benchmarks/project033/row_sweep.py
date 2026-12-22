"""Reorder, replace, drop names and undo on one evolving static cache."""

from __future__ import annotations

import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest.mock import patch

from skfd.analysis import AnalysisCache, blocks
from skfd.interop.style import Analysis

Row = tuple[str, str]
_NAMES = "abcdefghijk"


def program(rows: list[Row], removed: str) -> str:
    def chunk(text: str) -> str:
        assert len(text) < 500
        return text.rjust(536) + "\n"

    head = "$c T $. " + " ".join(f"{n} $a T $." for n in _NAMES if n not in removed)
    parts = [chunk(head)]
    for start in range(0, len(rows), 8):
        parts.append(
            chunk(
                " ".join(
                    f"{label} $p T $= ( {' '.join(names)} ) A $."
                    for label, names in rows[start : start + 8]
                )
            )
        )
    return "".join(parts)


def run(
    root: Path, rows: list[Row], removed: str, *, pressure: bool = False
) -> AnalysisCache:
    path = root / "edit.mm"
    path.write_text(program(rows, removed))
    cache = AnalysisCache(root / "cache")
    expected = []
    for i, (label, refs) in enumerate(rows):
        for ref in refs:
            if ref in removed:
                expected.append(
                    (
                        "MM005",
                        2 + i // 8,
                        f"{label} uses unknown or inactive label {ref!r}",
                    )
                )
                break
    for store in (None, cache):
        result = Analysis(root, review=True, review_rules=("RV003",), cache=store)
        result.metamath(path, root, [], {}, True)
        assert [(d.code, d.line, d.message) for d in result.issues] == expected
        assert bool(result.reports) == (not expected)
    assert not cache.stats.errors
    if not pressure:
        assert not cache.stats.static_evictions
        assert cache.stats.static_proofs_rebound == len(expected)
    return cache


def sweep(root: Path) -> None:
    rng = Random(33011)

    def new(i: int) -> Row:
        return f"p{i}", "a" + "".join(rng.choices(_NAMES, k=5))

    rows = [new(i) for i in range(32)]
    initial = run(root, rows, "")
    assert initial.stats.static_proofs_indexed == 32
    old_rows = updated = projected = invalid = total = scans = 0
    for i in range(200):
        rng.shuffle(rows)
        rows[i % 32] = new(i + 32)
        change = run(root, rows, "")
        assert (
            change.stats.static_proofs_checked
            == change.stats.static_proofs_indexed
            == 1
        )
        assert change.stats.static_rows_reused == 31
        updated += change.stats.static_proofs_indexed
        old_rows += change.stats.static_rows_reused
        for removed in ["a", "abcdef"]:
            stats = run(root, rows, removed).stats
            assert not stats.static_proofs_indexed and not stats.static_proofs_checked
            projected += stats.static_column_pairs
            scans += stats.static_dense_scans
            invalid += stats.static_proofs_rebound
            total += 1
        undo = run(root, rows, "")
        assert undo.stats.static_blocks_reused == 5
        assert not undo.stats.static_writes
    print(
        json.dumps(
            dict(
                cycles=200,
                initial_rows=32,
                new_rows=updated,
                reused_rows=old_rows,
                invalid_inputs=total,
                ordered_failures=invalid,
                column_pairs=projected,
                broad_scans=scans,
            )
        )
    )


if __name__ == "__main__":
    with TemporaryDirectory() as temp, patch.object(blocks, "_MIN", 1), patch.object(
        blocks, "_WINDOW", 1024
    ):
        sweep(Path(temp))
