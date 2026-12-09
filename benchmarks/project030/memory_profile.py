"""Isolated Linux linker RSS and CPython mmverify proof-state measurements."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from collections.abc import Callable, Iterator
from io import TextIOWrapper
from itertools import chain
from pathlib import Path
from typing import ParamSpec, TypeAlias, TypeVar
from unittest.mock import patch

from skfd.driver.runner import DriverRunner
from skfd.linker.api import LinkerV1
from skfd.verifier import mmverify

Formula: TypeAlias = tuple[str, ...]
Op: TypeAlias = str | int | None


def _rss_kib(field: str) -> int:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(field + ":"):
            _, value, unit = line.split()
            if unit == "kB":
                return int(value)
    raise RuntimeError(f"missing Linux RSS field: {field}")


P = ParamSpec("P")
R = TypeVar("R")


def _measure_link(fn: Callable[P, R], readings: dict[str, int]) -> Callable[P, R]:
    def measured(*args: P.args, **kwargs: P.kwargs) -> R:
        Path("/proc/self/clear_refs").write_text("5\n")
        baseline = _rss_kib("VmRSS")
        result = fn(*args, **kwargs)
        peak = _rss_kib("VmHWM")
        readings.update(
            baseline_rss_kib=baseline,
            peak_rss_kib=peak,
            peak_above_baseline_kib=peak - baseline,
        )
        return result

    return measured


def link_memory(
    root: Path, compressed: bool, expected_digest: str
) -> dict[str, object]:
    # The caller supplies freshly extracted pinned package sources.
    for name in ("metamath-logic", "metamath-prelude"):
        sys.path.insert(0, str(root / name / "src"))
    with tempfile.TemporaryDirectory() as tmp:
        driver = DriverRunner(root, Path(tmp))
        driver.execute_all()
        readings: dict[str, int] = {}
        with patch.object(
            LinkerV1, "link", staticmethod(_measure_link(LinkerV1.link, readings))
        ):
            driver.verify_package("metamath-logic", 1, compressed=compressed)
        if not readings:
            raise RuntimeError("package driver did not call the linker")
        readings["peak_through_file_writes_kib"] = _rss_kib("VmHWM")
        suffix = ".compressed.mm" if compressed else ".mm"
        artifact = driver.target_dir / ("metamath-logic_full" + suffix)
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        if digest != expected_digest:
            raise ValueError("linker profiling artifact differs from pinned output")
        return {"sha256": digest, **readings}


T = TypeVar("T", bound=Op)


class FormulaPeaks:
    def __init__(self) -> None:
        self.steps = 0
        self.theorems = 0
        self.peak_tokens = 0
        self.peak_theorem = ""
        self.peak_op = 0
        self.stack_refs_at_peak = 0
        self.saved_refs_at_peak = 0
        self.unique_formulas_at_peak = 0

    def observe(
        self, stack: list[Formula], saved: list[Formula], theorem: str, op: int
    ) -> None:
        # Equal formulas can occupy distinct tuples. Z and recalls can share
        # the very same tuple, which contributes token slots only once.
        sizes = {id(value): len(value) for value in chain(stack, saved)}
        tokens = sum(sizes.values())
        self.steps += 1
        if tokens > self.peak_tokens:
            self.peak_tokens = tokens
            self.peak_theorem = theorem
            self.peak_op = op
            self.stack_refs_at_peak = len(stack)
            self.saved_refs_at_peak = len(saved)
            self.unique_formulas_at_peak = len(sizes)

    def observed(self, steps: Iterator[T], theorem: str) -> Iterator[T]:
        # This generator resumes at the verifier's for-loop after each
        # successful instruction, including Z and recall. Keep this probe
        # outside the verifier and fail if its execution interface changes.
        frame = sys._getframe(1)
        if frame.f_code is not mmverify.MM.verify.__code__:
            raise RuntimeError("unexpected verifier instruction consumer")
        for op, step in enumerate(steps, 1):
            yield step
            state = frame.f_locals
            self.observe(state["stack"], state["saved"], theorem, op)


class _NormalProof(list[str]):
    def __init__(
        self, proof: list[str], observe: Callable[[Iterator[str]], Iterator[str]]
    ) -> None:
        super().__init__(proof)
        self.observe = observe

    def __iter__(self) -> Iterator[str]:
        return self.observe(super().__iter__())


class ProfiledMM(mmverify.MM):
    def __init__(self) -> None:
        super().__init__()
        self.peaks = FormulaPeaks()
        self.theorem = ""

    def verify(self, stat_label: str, stat: list[str], proof: list[str]) -> None:
        self.theorem = stat_label
        if proof and proof[0] != "(":
            proof = _NormalProof(
                proof, lambda steps: self.peaks.observed(steps, stat_label)
            )
        super().verify(stat_label, stat, proof)
        self.peaks.theorems += 1

    def compressed_steps(self, stat: list[str], proof: list[str]) -> Iterator[Op]:
        return self.peaks.observed(super().compressed_steps(stat, proof), self.theorem)


def formula_memory(path: Path, expected_digest: str) -> dict[str, object]:
    verifier = ProfiledMM()
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
        if digest != expected_digest:
            raise ValueError("formula profiling input differs from pinned artifact")
        source.seek(0)
        with TextIOWrapper(source, encoding="utf-8") as text:
            verifier.read(mmverify.toks(text))
    return {"sha256": digest, **vars(verifier.peaks)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("link-normal", "link-compressed", "formulas"))
    parser.add_argument("input", type=Path)
    parser.add_argument("sha256")
    args = parser.parse_args()
    mmverify.verbosity = 0
    if args.mode == "formulas":
        result = formula_memory(args.input, args.sha256)
    else:
        result = link_memory(args.input, args.mode == "link-compressed", args.sha256)
    print(json.dumps(result))
