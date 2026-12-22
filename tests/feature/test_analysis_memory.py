"""R20 pairing rejects mixed work, profiles and inaccurate peak accounting."""

from __future__ import annotations

from typing import cast

import pytest

from benchmarks.project033.memory_summary import (
    ORDERS,
    PAIRS,
    History,
    Receipt,
    summarize,
)


def sample(short: bool) -> History:
    data: History = []
    steps = ("before",) + ("edit", "undo") * (1 if short else 16)
    for rnd, order in enumerate(ORDERS if short else PAIRS, 1):
        for variant in order:
            for index, step in enumerate(steps):
                key = "before" if step == "undo" else step
                t = {"full": 4.0, "r19": 2.0, "r20": 1.0}[variant]
                data.append(
                    Receipt(
                        series="matrix" if short else "cycles",
                        variant=variant,
                        mode="full" if variant == "full" else "reuse",
                        run=rnd,
                        index=index,
                        step=step,
                        input_sha256=key,
                        input_bytes=7,
                        normalized_stdout_sha256=key,
                        stdout_sha256=key,
                        findings=1,
                        status=0,
                        checked=False,
                        reset=True,
                        counts=None
                        if variant == "full"
                        else dict(
                            hits=int(index > 0),
                            reused_bytes=int(index > 0),
                            resets=0,
                            fallbacks=0,
                            frames=index,
                        ),
                        wall_s=4.0 if not index else t,
                        stages_s=[0.1] * 5,
                        rss_before_kib=512,
                        rss_after_kib=1024,
                        high_kib=2048 if index else 3072,
                        peak_kib=3072,
                    )
                )
    return data


def test_peak_is_per_request_and_pairs_include_cold_start() -> None:
    metrics = summarize(sample(True), sample(False))
    edit = cast(dict[str, dict[str, float]], metrics["edit"])
    total = cast(dict[str, dict[str, float]], metrics["first_edit"])
    long = cast(dict[str, dict[str, float]], metrics["cycles"])
    assert edit["r20"]["high_mib"] == 2.0
    assert total["r20"]["high_mib"] == 3.0
    assert total["full_over_r20"]["median_ratio"] == 8 / 5
    assert long["r20"]["worst_peak_mib"] == 3.0
    assert long["r19_over_r20"] == {"median_ratio": 2.0, "wins": 4}


@pytest.mark.parametrize(
    "fault", ["order", "missing", "reset", "stale", "counts", "heap", "peak", "warm"]
)
def test_reject_incomparable_measurements(fault: str) -> None:
    short = sample(True)
    long = sample(False)
    if fault == "order":
        short[0], short[3] = short[3], short[0]
    elif fault == "missing":
        long.pop()
    elif fault == "reset":
        long[-1]["reset"] = False
    elif fault == "stale":
        long[-1]["stdout_sha256"] = "old"
    elif fault == "counts":
        counts = long[-1]["counts"]
        assert counts is not None
        counts["frames"] += 1
    elif fault == "heap":
        long[-1]["checked"] = True
    elif fault == "peak":
        short[1]["peak_kib"] = 2048
    else:
        short[0]["mode"] = "reuse"
    with pytest.raises(ValueError):
        summarize(short, long)
