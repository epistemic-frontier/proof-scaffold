"""Sample one CLI run on Linux. Use replay.py separately for wall time."""

from __future__ import annotations

import json
import signal
import sys
from collections import Counter
from time import process_time
from types import FrameType

from skfd.cli import main


def phase(frame: FrameType | None) -> str:
    while frame is not None:
        module = frame.f_globals.get("__name__")
        name = frame.f_code.co_name
        if module == "skfd.analysis.snapshot" and name == "callers_for":
            return "reverse"
        if module == "skfd.lint.rules" and name in {
            "descriptions",
            "backticks",
            "links",
            "matches",
            "grouped",
            "crossings",
            "constants",
            "outside",
        }:
            return "rule_" + name
        if module == "skfd.analysis.descriptions":
            return "markup"
        if module == "skfd.analysis.usage":
            return "reverse" if name == "collect" else "graph"
        if module == "skfd.analysis.cache" and name in {"counts", "_histogram"}:
            return "compressed_slots"
        if module == "skfd.analysis.source":
            if name in {"entry", "frame", "formula", "update", "literal", "_declare"}:
                return name
            return "other_collector"
        if module in {"skfd.analysis.blocks", "skfd.interop.mm"}:
            return "reader"
        if module == "skfd.interop.static_blocks":
            return "static_reuse"
        if module == "skfd.interop.style":
            return "static"
        frame = frame.f_back
    return "other"


def run() -> int:
    samples: Counter[str] = Counter()

    def tick(sig: int, frame: FrameType | None) -> None:
        samples[phase(frame)] += 1

    signal.signal(signal.SIGPROF, tick)
    start = process_time()
    signal.setitimer(signal.ITIMER_PROF, 0.003, 0.003)
    try:
        status = main(["lint", "--review", "--json", *sys.argv[1:]])
    finally:
        signal.setitimer(signal.ITIMER_PROF, 0)
    print(
        json.dumps(
            {
                "cpu_s": round(process_time() - start, 3),
                "samples": samples,
                "total": samples.total(),
            }
        ),
        file=sys.stderr,
    )
    return status


if __name__ == "__main__":
    raise SystemExit(run())
