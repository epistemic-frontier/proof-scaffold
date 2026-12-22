"""Check the R17 timings and compute per-process conditional CPU speed limits."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from math import isclose, isfinite
from pathlib import Path
from statistics import median
from typing import NotRequired, TypedDict


class Row(TypedDict):
    case: str
    mode: str
    run: int
    cpu_s: float
    wall_s: float
    peak_kib: int
    input_sha256: str
    normalized_stdout_sha256: str
    status: int
    phases: NotRequired[dict[str, float]]
    rule_s: NotRequired[dict[str, float]]
    samples: NotRequired[dict[str, int]]
    gc_wall_s: NotRequired[dict[str, float]]
    guard_s: NotRequired[float]
    review_s: NotRequired[float]
    route: NotRequired[str]


def ceilings(row: Row) -> dict[str, float]:
    """All other costs, including exit, stay fixed at their measured values."""
    phases = row["phases"]
    total = row["cpu_s"]
    expected = {"start", "walk", "review", "cleanup", "output", "exit"}
    if row["mode"] == "defer":
        expected.add("deferred")
    if (
        set(phases) != expected
        or not all(isfinite(p) and p >= 0 for p in phases.values())
        or not isclose(sum(phases.values()), total, abs_tol=1e-6)
        or sum(row["rule_s"].values()) > phases["review"] + 1e-6
        or max(phases["walk"], phases["review"]) >= total
    ):
        raise ValueError("Inconsistent exclusive and nested timers")
    walk = phases["walk"] / total
    review = phases["review"] / total
    return {
        "walk_share": walk,
        "walk_2x": 1 / (1 - 0.5 * walk),
        "walk_10x": 1 / (1 - 0.9 * walk),
        "walk_free": 1 / (1 - walk),
        "review_free": 1 / (1 - review),
    }


def summarize(rows: list[Row]) -> dict[str, object]:
    result: dict[str, object] = {
        "n": len(rows),
        "wall_s": median(r["wall_s"] for r in rows),
        "range_s": [min(r["wall_s"] for r in rows), max(r["wall_s"] for r in rows)],
        "cpu_s": median(r["cpu_s"] for r in rows),
        "peak_kib_max": max(r["peak_kib"] for r in rows),
    }
    if "phases" in rows[0]:
        limits = [ceilings(r) for r in rows]
        result["conditional"] = {k: median(v[k] for v in limits) for k in limits[0]}
        result["cpu_s_by_phase"] = {
            k: median(r["phases"][k] for r in rows) for k in rows[0]["phases"]
        }
        result["gc_wall_s"] = median(sum(r["gc_wall_s"].values()) for r in rows)
        if rows[0]["mode"] == "sample":
            hits: Counter[str] = Counter()
            for row in rows:
                hits.update(row["samples"])
            if not hits.total():
                raise ValueError("No walk samples")
            result["samples"] = hits.total()
            result["sample_share"] = {k: v / hits.total() for k, v in hits.items()}
    if "guard_s" in rows[0]:
        result["guard_s"] = median(r["guard_s"] for r in rows)
        result["review_s"] = median(r["review_s"] for r in rows)
    return result


def report(path: Path) -> dict[str, object]:
    groups: dict[str, list[Row]] = defaultdict(list)
    expected: dict[tuple[str, str], tuple[int, str]] = {}
    after_miss = False
    with path.open() as stream:
        for line in stream:
            row: Row = json.loads(line)
            key = row["case"], row["input_sha256"]
            receipt = row["status"], row["normalized_stdout_sha256"]
            if expected.setdefault(key, receipt) != receipt:
                raise ValueError(f"Result changed within {row['case']}")
            mode = row["mode"]
            if not row["run"] and mode == "control":
                continue  # The independent cache seed is outside the comparison.
            route = row.get("route", "")
            if after_miss and mode == "resident" and route == "exact":
                route = "undo"
            after_miss = mode == "resident" and route == "native"
            groups["/".join((row["case"], mode, route)).rstrip("/")].append(row)
    return {key: summarize(group) for key, group in sorted(groups.items())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps({p.name: report(p) for p in args.logs}, indent=2))
