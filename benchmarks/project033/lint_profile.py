"""Benchmark child only. Clock full CLI boundaries and optionally sample the walk."""

from __future__ import annotations

import gc
import json
import signal
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path
from time import perf_counter, process_time
from types import FrameType
from unittest.mock import patch

from skfd.analysis.source import Source
from skfd.cli import main
from skfd.interop.style import Analysis
from skfd.lint import RULES, Context, Plan, Report, Rule


def bucket(frame: FrameType | None) -> str:
    """Charge one active stack to one bucket. Suspended generators cost nothing."""
    codec = False
    while frame is not None:
        module = str(frame.f_globals.get("__name__"))
        name = frame.f_code.co_name
        if module.startswith("json."):
            codec = True
        if module == "skfd.analysis.cache":
            if name in ("read_block", "write_block"):
                return "store." + str(frame.f_locals["table"])
            return "store.other"
        if module == "skfd.analysis.blocks":
            if name == "_pieces":
                return "boundaries"
            return "events.json" if codec else "events.other"
        if module == "skfd.analysis.usage":
            return "calls"
        if module == "skfd.analysis.dependencies":
            return "frames"
        if module == "skfd.analysis.source":
            if frame.f_code.co_qualname.startswith("_Frames."):
                return "frames"
            return "source"
        if module.startswith("skfd.interop.static"):
            return "static.index"
        if module == "skfd.interop.style":
            return "static.loop"
        if module in ("skfd.interop.mm", "skfd.verifier.mmverify"):
            return "reader"
        if module == "skfd.analysis.descriptions":
            return "descriptions"
        frame = frame.f_back
    return "other"


def profile(mode: str, output: Path, argv: list[str]) -> int:
    walk = Analysis.metamath
    consume = Plan.consume
    marks: dict[str, float] = {}
    wall: dict[str, float] = {}
    rules: dict[str, float] = {}
    samples: Counter[str] = Counter()
    collections: Counter[str] = Counter()
    pauses: dict[str, float] = {}
    stage = "start"
    collecting = 0.0

    def mark(key: str) -> None:
        nonlocal stage
        stage = key
        marks[key] = process_time()
        wall[key] = perf_counter()

    def track(event: str, info: dict[str, int]) -> None:
        nonlocal collecting
        if event == "start":
            collecting = perf_counter()
        else:
            collections[stage] += 1
            pauses[stage] = pauses.get(stage, 0.0) + (perf_counter() - collecting)
            collecting = 0.0

    def tick(signum: int, frame: FrameType | None) -> None:
        samples["gc" if collecting else bucket(frame)] += 1

    def timed(rule: Rule) -> Rule:
        def check(context: Context) -> None:
            start = process_time()
            rule.check(context)
            rules[rule.code] = process_time() - start

        return replace(rule, check=check)

    def review(plan: Plan, source: Source) -> Report:
        if mode == "sample":
            signal.setitimer(signal.ITIMER_PROF, 0)
        mark("review")
        report = consume(plan, source)
        mark("cleanup")
        return report

    def measured(
        analysis: Analysis,
        path: Path,
        base: Path,
        imports: list[str],
        pins: dict[str, str],
        lint: bool,
        ignored: tuple[str, ...] = (),
    ) -> None:
        if "walk" in marks:
            raise ValueError("Expected a single entry")
        mark("walk")
        if mode == "sample":
            signal.setitimer(signal.ITIMER_PROF, 0.002, 0.002)
        walk(analysis, path, base, imports, pins, lint, ignored)
        if mode == "sample":
            signal.setitimer(signal.ITIMER_PROF, 0)
        mark("output")

    if mode == "sample":
        signal.signal(signal.SIGPROF, tick)
    if mode == "defer":
        gc.disable()
    gc.callbacks.append(track)
    try:
        with (
            patch.object(Analysis, "metamath", measured),
            patch.object(Plan, "consume", review),
            patch("skfd.lint.RULES", tuple(map(timed, RULES))),
        ):
            status = main(argv)
            sys.stdout.flush()
            sys.stderr.flush()
            if mode == "defer":
                mark("deferred")
                gc.enable()
                gc.collect()
            mark("end")
    finally:
        if mode == "sample":
            signal.setitimer(signal.ITIMER_PROF, 0)
        gc.callbacks.remove(track)
        if mode == "defer":
            gc.enable()
    if "walk" not in marks:
        raise ValueError("No MM traversal")
    phases = {
        "start": marks["walk"],
        "walk": marks.get("review", marks["output"]) - marks["walk"],
        "review": marks.get("cleanup", 0) - marks.get("review", 0),
        "cleanup": marks["output"] - marks.get("cleanup", marks["output"]),
        "output": marks.get("deferred", marks["end"]) - marks["output"],
    }
    if "deferred" in marks:
        phases["deferred"] = marks["end"] - marks["deferred"]
    output.write_text(
        json.dumps(
            dict(
                phases=phases,
                wall_marks=wall,
                rule_s=rules,
                samples=samples,
                gc_count=collections,
                gc_wall_s=pauses,
            )
        )
    )
    return status


if __name__ == "__main__":
    raise SystemExit(profile(sys.argv[1], Path(sys.argv[2]), sys.argv[3:]))
