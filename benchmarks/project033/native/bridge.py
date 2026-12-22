"""Experiment only. Compare one PyO3 call with rebuilding R17 report objects."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from time import perf_counter
from typing import cast

Native = Callable[[str, list[str]], tuple[int, bytes, list[float]]]
native = cast(Native, import_module("skfd_analysis_baseline").lint)


def invoke(path: Path, targets: list[str]) -> tuple[int, bytes]:
    start = perf_counter()
    status, payload, stages = native(str(path), targets)
    elapsed = perf_counter() - start
    print(
        json.dumps(
            dict(stages_s=stages, call_s=elapsed, bridge_s=elapsed - sum(stages))
        ),
        file=sys.stderr,
    )
    return status, payload


def adapter(path: Path, targets: list[str]) -> int:
    from unittest.mock import patch

    from skfd.analysis import Site
    from skfd.cli import main
    from skfd.interop.style import Analysis, Issue
    from skfd.lint.model import Finding, Report, Target, Usage

    def dispatch(
        a: Analysis,
        source: Path,
        base: Path,
        imports: list[str],
        pins: dict[str, str],
        lint: bool,
        ignored: tuple[str, ...] = (),
    ) -> None:
        if (
            source != path
            or base != a.root
            or imports
            or pins
            or not lint
            or ignored
            or not a.review
            or a.cache
            or a.review_rules
            or a.ignore_inherited
            or a.files
        ):
            raise RuntimeError("Only single local default reviews are supported")
        status, payload = invoke(source, list(a.review_targets))
        data = json.loads(payload)
        if status != int(not data["ok"]):
            raise RuntimeError("Conflicting native status")
        a.files.add(source)
        a.issues.extend(Issue(**i) for i in data["diagnostics"])
        for row in data["review"]:
            items = []
            for item in row["findings"]:
                other = item.pop("related")
                items.append(Finding(**item, related=Site(**other) if other else None))
            usage = row["usage"]
            a.reports.append(
                Report(
                    row["entry"],
                    row["imports"],
                    row["compared_imports"],
                    row["skipped"],
                    row["theorems"],
                    [Site(**s) for s in row["axiomatic_statements"]],
                    items,
                    Usage([Target(**t) for t in usage["targets"]], usage["callers"])
                    if usage
                    else None,
                )
            )

    args = ["lint", "--review", "--json", str(path)]
    for name in targets:
        args.extend(["--review-target", name])
    with patch.object(Analysis, "metamath", dispatch):
        return main(args)


if __name__ == "__main__":
    mode, filename, *requested = sys.argv[1:]
    entry = Path(filename).resolve()
    if mode == "adapter":
        raise SystemExit(adapter(entry, requested))
    if mode != "pyo3":
        raise ValueError("Choose pyo3 or adapter")
    code, output = invoke(entry, requested)
    sys.stdout.buffer.write(output)
    raise SystemExit(code)
