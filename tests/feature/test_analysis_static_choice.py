"""R15 estimates may order lookups but must never decide visibility."""

from __future__ import annotations

from pathlib import Path

import pytest
from skfd.analysis import AnalysisCache
from skfd.interop import static_storage as store
from skfd.interop.static_index import ReaderIndex, View


@pytest.mark.parametrize(
    ("work", "expected_probes", "wraps"), [(180, 1, 0), (90, 4, 1)]
)
def test_wrong_start_still_checks_all_bands(
    tmp_path: Path, work: int, expected_probes: int, wraps: int
) -> None:
    handle = AnalysisCache(tmp_path)
    s = bytes(32)
    name = "needle"
    label = name.encode()
    suffix = store._pack_suffix(s, label)
    # Each band contains a real, nonmatching label of exactly the same length.
    with handle.session() as db:
        for band in range(4):
            data = store._HEADER.pack(6, 1) + b"NEEDLE" + store._encode([1])
            if band == store._band(2, work):
                data += store._HEADER.pack(6, 2) + label + store._encode([0, 101])
            db.write_block(store._pack_key(suffix, band), data, table="static_v1")
        idx = ReaderIndex(db)
        first = View("", "", {}, [(s.hex(), 0, 100)], {})
        second = View("", "", {}, [(s.hex(), 100, 80)], {})
        assert idx.shared(first, name, 100) is None
        assert idx.shared(second, name, 80) == {name: [1]}
        assert idx.select(first, {name}) == {name: [0]}
        stats = handle.stats
        assert stats.static_pack_reads == expected_probes
        assert stats.static_pack_hits == 1
        assert stats.static_band_skips == 1 and stats.static_band_wraps == wraps
        assert not stats.errors


def test_missing_pages_probe_once_then_stop(tmp_path: Path) -> None:
    handle = AnalysisCache(tmp_path)
    view = View("", "", {}, [(bytes(32).hex(), 0, 5000)], {})
    with handle.session() as db:
        index = ReaderIndex(db)
        for _ in range(4):
            assert index.shared(view, "missing", 5000) is None
        assert handle.stats.static_band_skips == 3
        assert handle.stats.static_band_wraps == 1
        assert not handle.stats.static_pack_hits


def test_history_is_bounded(tmp_path: Path) -> None:
    handle = AnalysisCache(tmp_path)
    view = View("", "", {}, [(bytes(32).hex(), 0, 100)], {})
    with handle.session() as db:
        index = ReaderIndex(db)
        for i in range(65):
            assert index.shared(view, str(i), 100) is None
        assert index.shared(view, "0", 100) is None
        before = handle.stats.static_band_skips
        assert before == 0
        assert index.shared(view, "64", 100) is None
        assert handle.stats.static_band_skips == 1
