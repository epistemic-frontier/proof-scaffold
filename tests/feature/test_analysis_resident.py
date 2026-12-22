"""R19 controls need real history, paired identities and separate memory peaks."""

from __future__ import annotations

from typing import cast

import pytest

from benchmarks.project033.resident_summary import (
    MODES,
    STEPS,
    Row,
    cycles,
    matrix,
)


def sample() -> list[Row]:
    result: list[Row] = []
    for series, steps in STEPS:
        for mode in MODES:
            for index, step in enumerate(steps):
                key = {"undo": "before", "repeat": "set"}.get(step, step)
                reuse = mode == "reuse" and index > 0
                result.append(
                    Row(
                        series=series,
                        step=step,
                        index=index,
                        mode=mode,
                        run=1,
                        findings=1,
                        status=0,
                        checked=False,
                        reset=True,
                        input_sha256=key,
                        input_bytes=2,
                        stdout_sha256=key,
                        normalized_stdout_sha256=key,
                        counts=None
                        if mode == "full"
                        else dict(
                            hits=int(reuse),
                            reused_bytes=int(reuse),
                            fallbacks=0,
                            resets=0,
                        ),
                        stages_s=[0.1] * 5,
                        wall_s=1.0 if reuse else 3.0,
                        high_kib=(3 - index) * 1024,
                        peak_kib=3072,
                        rss_before_kib=1,
                        rss_after_kib=512,
                    )
                )
    return result


def test_first_edit_cost_counts_initialization_and_subsequent_release() -> None:
    result = matrix(sample())

    def measure(key: str) -> dict[str, float]:
        return cast(dict[str, dict[str, float]], result[key])["reuse"]

    assert measure("edit")["wall_s"] == 1.0
    assert measure("edit")["high_mib"] == 2.0
    assert measure("first_edit")["paired_speed"] == 1.5
    assert measure("through_undo")["wall_s"] == 5
    assert measure("through_undo")["peak_mib"] == 3.0


def test_incomplete_trials_wrong_undo_and_timing_contamination_fail() -> None:
    with pytest.raises(ValueError, match="Incomplete"):
        matrix(sample()[:-1])
    for field in ("checked", "reset", "peak", "identity", "order", "fallback"):
        data = sample()
        undo = data[8]
        if field == "checked":
            undo["checked"] = True
        if field == "reset":
            undo["reset"] = False
        if field == "peak":
            undo["peak_kib"] = 1024
        if field == "identity":
            undo["stdout_sha256"] = "stale position"
        if field == "order":
            undo["index"] = 1
        if field == "fallback":
            counts = undo["counts"]
            assert counts
            counts["fallbacks"] = 1
        with pytest.raises(ValueError):
            matrix(data)


def test_cycles_include_real_undo_and_preserve_one_process_peak() -> None:
    data = sample()[6:9]
    for r in data:
        r["series"] = "cycles"
    assert cycles(data)["high_mib"] == 3.0
    with pytest.raises(ValueError):
        cycles(data[:2])
    data[2]["input_sha256"] = "unrecognized"
    with pytest.raises(ValueError, match="Identity"):
        cycles(data)
