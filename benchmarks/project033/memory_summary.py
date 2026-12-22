"""Summarize paired Linux histories. Exclude probes, audits and partial series."""

from __future__ import annotations

import argparse
import json
from itertools import permutations
from pathlib import Path
from statistics import median
from typing import TYPE_CHECKING

if TYPE_CHECKING or not __package__:
    from resident_summary import Row, check_clocks
else:
    from .resident_summary import Row, check_clocks

MODES = ("full", "r19", "r20")
ORDERS = tuple(permutations(MODES))
PAIRS = (("r19", "r20"), ("r20", "r19"), ("r20", "r19"), ("r19", "r20"))


class Receipt(Row):
    variant: str


History = list[Receipt]
Group = dict[str, list[History]]


def read(path: Path) -> History:
    return [json.loads(line) for line in path.read_text().splitlines()]


def group(
    data: History,
    series: str,
    work: dict[int, dict[str, int]],
    identities: dict[str, tuple[str, int, str, int]],
) -> Group:
    orders = ORDERS if series == "matrix" else PAIRS
    steps = ("before",) + ("edit", "undo") * (1 if series == "matrix" else 16)
    if len(data) != len(steps) * sum(map(len, orders)):
        raise ValueError("Incomplete or extra history")
    iterator = iter(data)
    grouped: Group = {v: [] for v in orders[0]}
    raw: dict[str, str] = {}
    for rnd, order in enumerate(orders, 1):
        for variant in order:
            history: History = []
            peak = 0
            for idx, step in enumerate(steps):
                row = next(iterator)
                if (
                    row["series"],
                    row["run"],
                    row["variant"],
                    row["index"],
                    row["step"],
                ) != (series, rnd, variant, idx, step):
                    raise ValueError("Unexpected execution order")
                check_clocks(row, peak)
                peak = row["peak_kib"]
                if "heap" in row or "fact_sha256" in row:
                    raise ValueError("Probe or audit included in timings")
                key = "before" if step == "undo" else step
                identity = (
                    row["input_sha256"],
                    row["input_bytes"],
                    row["normalized_stdout_sha256"],
                    row["findings"],
                )
                if (
                    identities.setdefault(key, identity) != identity
                    or raw.setdefault(key, row["stdout_sha256"]) != row["stdout_sha256"]
                ):
                    raise ValueError("Changed input or output, including undo")
                counts = row["counts"]
                if variant == "full":
                    if row["mode"] != "full" or counts is not None:
                        raise ValueError("Incorrect full control")
                elif (
                    row["mode"] != "reuse"
                    or counts is None
                    or counts["resets"]
                    or counts["fallbacks"]
                    or bool(counts["hits"]) != bool(idx)
                    or not 0 <= counts["reused_bytes"] <= row["input_bytes"]
                    or work.setdefault(idx, counts) != counts
                ):
                    raise ValueError("Different work or unexpected reset")
                history.append(row)
            grouped[variant].append(history)
    if identities["edit"][0] == identities["before"][0]:
        raise ValueError("Missing real edit")
    return grouped


def paired(left: list[float], right: list[float]) -> dict[str, float]:
    ratios = [x / y for x, y in zip(left, right, strict=True)]
    return {"median_ratio": median(ratios), "wins": sum(x > 1 for x in ratios)}


def requests(grouped: Group, indices: tuple[int, ...]) -> dict[str, object]:
    times = {
        v: [sum(h[i]["wall_s"] for i in indices) for h in histories]
        for v, histories in grouped.items()
    }
    result: dict[str, object] = {}
    for variant, histories in grouped.items():
        t = times[variant]
        result[variant] = dict(
            wall_s=median(t),
            range_s=[min(t), max(t)],
            high_mib=median(max(h[i]["high_kib"] for i in indices) for h in histories)
            / 1024,
            end_mib=median(h[indices[-1]]["rss_after_kib"] for h in histories) / 1024,
            stages_ms=[
                1000
                * median(sum(h[i]["stages_s"][j] for i in indices) for h in histories)
                for j in range(5)
            ],
        )
    for control in ("full", "r19"):
        result[f"{control}_over_r20"] = paired(times[control], times["r20"])
    return result


def summarize(short: History, long: History) -> dict[str, object]:
    work: dict[int, dict[str, int]] = {}
    identities: dict[str, tuple[str, int, str, int]] = {}
    matrix = group(short, "matrix", work, identities)
    cycles = group(long, "cycles", work, identities)
    result: dict[str, object] = {
        name: requests(matrix, indices)
        for name, indices in [
            ("before", (0,)),
            ("edit", (1,)),
            ("undo", (2,)),
            ("first_edit", (0, 1)),
            ("through_undo", (0, 1, 2)),
        ]
    }
    pairs: dict[str, list[float]] = {}
    sessions: dict[str, object] = {}
    for variant, histories in cycles.items():
        seconds = [
            [h[i]["wall_s"] + h[i + 1]["wall_s"] for i in range(1, 33, 2)]
            for h in histories
        ]
        pairs[variant] = [median(t) for t in seconds]
        peaks = [h[-1]["peak_kib"] / 1024 for h in histories]
        sessions[variant] = dict(
            peaks_mib=peaks,
            median_peak_mib=median(peaks),
            worst_peak_mib=max(peaks),
            end_mib=[h[-1]["rss_after_kib"] / 1024 for h in histories],
            pairs_s=pairs[variant],
            median_pair_s=median(pairs[variant]),
        )
    sessions["r19_over_r20"] = paired(pairs["r19"], pairs["r20"])
    result["cycles"] = sessions
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("cycles", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            summarize(read(args.matrix), read(args.cycles)), indent=2, sort_keys=True
        )
    )
