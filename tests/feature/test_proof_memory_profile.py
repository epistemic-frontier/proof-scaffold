from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from benchmarks.project030.memory_profile import FormulaPeaks, formula_memory


def test_token_slots_count_identity_and_include_saved_only_formulas() -> None:
    x, y = tuple(["t", "x"]), tuple(["t", "x"])
    assert x == y and x is not y
    peaks = FormulaPeaks()
    peaks.observe([x, x], [x, y], "target", 4)
    assert (peaks.peak_tokens, peaks.unique_formulas_at_peak) == (4, 2)
    assert (peaks.stack_refs_at_peak, peaks.saved_refs_at_peak) == (2, 2)
    assert (peaks.peak_theorem, peaks.peak_op) == ("target", 4)


@pytest.mark.parametrize(
    ("body", "ops", "tokens", "saved"),
    [("a a join", 3, 4, 0), ("( a join ) AZCB", 4, 3, 1)],
)
def test_profile_observes_each_completed_op(
    tmp_path: Path, body: str, ops: int, tokens: int, saved: int
) -> None:
    path = tmp_path / "proof.mm"
    data = f"$c t x $. a $a t x $. ${{ h1 $e t x $. h2 $e t x $. join $a t $. $}} th $p t $= {body} $.\n".encode()
    path.write_bytes(data)
    result = formula_memory(path, hashlib.sha256(data).hexdigest())
    assert result["theorems"] == 1
    assert result["steps"] == ops
    assert result["peak_tokens"] == tokens
    assert result["peak_theorem"] == "th"
    assert result["saved_refs_at_peak"] == saved
    with pytest.raises(ValueError, match="pinned artifact"):
        formula_memory(path, "0" * 64)


@pytest.mark.skipif(
    not Path("/proc/self/clear_refs").exists(), reason="Linux RSS high-water reset"
)
def test_link_peak_includes_pages_released_before_return() -> None:
    import mmap

    from benchmarks.project030.memory_profile import _measure_link

    def transient() -> int:
        with mmap.mmap(-1, 16 * 1024 * 1024) as pages:
            for offset in range(0, len(pages), mmap.PAGESIZE):
                pages[offset] = 1
        return 42

    readings: dict[str, int] = {}
    assert _measure_link(transient, readings)() == 42
    assert (
        readings["peak_above_baseline_kib"]
        == readings["peak_rss_kib"] - readings["baseline_rss_kib"]
    )
    assert readings["peak_above_baseline_kib"] >= 8 * 1024
