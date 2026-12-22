"""Summarize uninstrumented R19 histories. Reject mixed controls or incomplete pairs."""

from __future__ import annotations

import argparse
import json
from itertools import permutations
from math import isfinite
from pathlib import Path
from statistics import median
from typing import TypedDict

MODES = ("full", "replace", "reuse")
ORDERS = list(permutations(MODES))
STEPS = (("edit", ("before", "edit", "undo")), ("base", ("set", "repeat")))


class Row(TypedDict):
    series: str
    mode: str
    run: int
    index: int
    step: str
    input_sha256: str
    input_bytes: int
    stdout_sha256: str
    normalized_stdout_sha256: str
    findings: int
    status: int
    counts: dict[str, int] | None
    checked: bool
    reset: bool
    stages_s: list[float]
    wall_s: float
    rss_before_kib: int
    rss_after_kib: int
    high_kib: int
    peak_kib: int


def rows(path: Path) -> list[Row]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def check_clocks(row: Row, previous: int) -> None:
    stages = row["stages_s"]
    wall = row["wall_s"]
    if not row["reset"]:
        raise ValueError("Per-request peak needs writable /proc/self/clear_refs")
    if row["checked"] or row["status"] != 0:
        raise ValueError("Unexpected audit or failed request in timing series")
    if (
        len(stages) != 5
        or not isfinite(wall)
        or wall <= 0
        or any(t < 0 or not isfinite(t) for t in stages)
        or sum(stages) > wall + 1e-6
    ):
        raise ValueError("Invalid stage clock")
    high = row["high_kib"]
    if (
        row["peak_kib"] != max(previous, high)
        or min(row["rss_before_kib"], row["rss_after_kib"]) <= 0
        or row["rss_after_kib"] > high
    ):
        raise ValueError("Invalid memory history")


def matrix(data: list[Row]) -> dict[str, object]:
    size = len(MODES) * sum(len(steps) for _, steps in STEPS)
    if not data or len(data) % size:
        raise ValueError("Incomplete round")
    rounds = len(data) // size
    grouped: dict[tuple[str, str], list[Row]] = {}
    expected: dict[str, tuple[str, str, int]] = {}
    raw: dict[tuple[int, str], str] = {}
    iterator = iter(data)
    for i in range(rounds):
        for series, steps in STEPS:
            for mode in ORDERS[i % len(ORDERS)]:
                high = 0
                for idx, step in enumerate(steps):
                    row = next(iterator)
                    if (
                        row["run"],
                        row["series"],
                        row["mode"],
                        row["index"],
                        row["step"],
                    ) != (i + 1, series, mode, idx, step):
                        raise ValueError("Unexpected execution order")
                    check_clocks(row, high)
                    high = row["peak_kib"]
                    key = {"undo": "before", "repeat": "set"}.get(step, step)
                    identity = (
                        row["input_sha256"],
                        row["normalized_stdout_sha256"],
                        row["findings"],
                    )
                    if (
                        expected.setdefault(key, identity) != identity
                        or raw.setdefault((i, key), row["stdout_sha256"])
                        != row["stdout_sha256"]
                    ):
                        raise ValueError("Input or report differs, including undo")
                    counts = row["counts"]
                    if (mode == "full") != (counts is None):
                        raise ValueError(
                            "Full pass and retention controls interchanged"
                        )
                    if counts is not None:
                        if (
                            counts["fallbacks"]
                            or counts["resets"]
                            or counts["reused_bytes"] > row["input_bytes"]
                        ):
                            raise ValueError(
                                "Unexpected fallback or invalid work counters"
                            )
                        if bool(counts["hits"]) != (mode == "reuse" and idx > 0):
                            raise ValueError("Incorrect cache history")
                    group = grouped.setdefault((mode, step), [])
                    if group and group[0]["counts"] != counts:
                        raise ValueError("Work differs between repetitions")
                    group.append(row)
    result: dict[str, object] = {"rounds": rounds}
    for step in ("before", "edit", "undo", "set", "repeat"):
        per: dict[str, object] = {}
        ref = grouped["full", step]
        for m in MODES:
            group = grouped[m, step]
            times = [x["wall_s"] for x in group]
            ratios = [
                a["wall_s"] / b["wall_s"] for a, b in zip(ref, group, strict=True)
            ]
            per[m] = dict(
                wall_s=median(times),
                range_s=[min(times), max(times)],
                paired_speed=median(ratios),
                wins=sum(r > 1 for r in ratios),
                high_mib=median(x["high_kib"] for x in group) / 1024,
                rss_before_mib=median(x["rss_before_kib"] for x in group) / 1024,
                rss_after_mib=median(x["rss_after_kib"] for x in group) / 1024,
                stages_s=[median(x["stages_s"][j] for x in group) for j in range(5)],
                counts=group[0]["counts"],
                input_bytes=group[0]["input_bytes"],
            )
        result[step] = per
    for name, steps in (
        ("first_edit", ("before", "edit")),
        ("through_undo", STEPS[0][1]),
        ("unchanged_pair", STEPS[1][1]),
    ):
        totals = {
            m: [
                sum(grouped[m, step][i]["wall_s"] for step in steps)
                for i in range(rounds)
            ]
            for m in MODES
        }
        result[name] = {
            m: dict(
                wall_s=median(totals[m]),
                peak_mib=median(x["peak_kib"] for x in grouped[m, steps[-1]]) / 1024,
                max_mib=max(x["peak_kib"] for x in grouped[m, steps[-1]]) / 1024,
                paired_speed=median(
                    a / b for a, b in zip(totals["full"], totals[m], strict=True)
                ),
                wins=sum(a > b for a, b in zip(totals["full"], totals[m], strict=True)),
            )
            for m in MODES
        }
    return result


def cycles(data: list[Row]) -> dict[str, object]:
    if len(data) < 3 or len(data) % 2 != 1:
        raise ValueError("Incomplete edit and undo cycles")
    peak = 0
    seen: dict[str, tuple[str, str]] = {}
    for idx, row in enumerate(data):
        step = "before" if idx == 0 else ("edit" if idx % 2 else "undo")
        if (row["mode"], row["series"], row["step"], row["index"]) != (
            "reuse",
            "cycles",
            step,
            idx,
        ):
            raise ValueError("Unexpected cycle order")
        check_clocks(row, peak)
        peak = row["peak_kib"]
        counts = row["counts"]
        if (
            counts is None
            or counts["resets"]
            or counts["fallbacks"]
            or bool(counts["hits"]) != bool(idx)
        ):
            raise ValueError("Unexpected cycle counters")
        key = "before" if step == "undo" else step
        pair = (row["input_sha256"], row["stdout_sha256"])
        if seen.setdefault(key, pair) != pair:
            raise ValueError("Identity changed during cycles")
    return dict(
        pairs=len(data) // 2,
        high_mib=peak / 1024,
        rss_after_mib=[x["rss_after_kib"] / 1024 for x in data],
        pairs_wall_s=[
            a["wall_s"] + b["wall_s"]
            for a, b in zip(data[1::2], data[2::2], strict=True)
        ],
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("matrix", type=Path)
    p.add_argument("--cycles", type=Path)
    a = p.parse_args()
    result = matrix(rows(a.matrix))
    if a.cycles:
        result["cycles"] = cycles(rows(a.cycles))
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
