"""Run the normal handoff CLI with a benchmark-only closed-proof replay kernel."""

import argparse
import importlib.util
from bisect import bisect_right
from pathlib import Path
from typing import Callable, Literal, Protocol
from unittest.mock import patch

from skfd.proof.agent_handoff import main
from skfd.proof.session import Attempt, Diagnostic, LocalResult
from skfd.proof.slice import TheoremSlice

Formula = tuple[str, ...]
Fault = tuple[int, str, list[str], list[str]]


class Kernel(Protocol):
    def block(
        self, labels: tuple[object, ...], stack: tuple[Formula, ...]
    ) -> tuple[list[list[str]], Fault | None]: ...


def native_checker(extension: Path) -> Callable[[Attempt, int | None], LocalResult]:
    spec = importlib.util.spec_from_file_location("skfd_rpn_experiment", extension)
    if spec is None or spec.loader is None:
        raise ValueError("cannot load native experiment")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    kernels: dict[int, tuple[TheoremSlice, Kernel]] = {}

    def check(attempt: Attempt, budget: int | None) -> LocalResult:
        env = attempt._session.environment
        if budget is not None or not attempt._reuse:
            raise ValueError("prototype requires unbudgeted checkpoint replay")
        if id(env) not in kernels:
            if any(rule.disjoint for rule in env.imports.values()):
                raise ValueError("prototype does not support imported DV constraints")
            rules = {
                name: (
                    [(h.kind == "$f", h.formula) for h in r.hypotheses],
                    r.conclusion,
                )
                for name, r in env.imports.items()
            }
            kernels[id(env)] = (
                env,
                module.Kernel({k: h.formula for k, h in env.hypotheses.items()}, rules),
            )
        kernel = kernels[id(env)][1]
        proof = attempt._proof
        points = attempt._points
        start = pos = max(points)
        stack, opened = points[pos]
        if opened:
            raise ValueError("prototype requires closed checkpoints")
        suffix = attempt._suffix
        previous = suffix[1] if suffix else {}
        boundaries = sorted(j for j in previous if suffix and j >= suffix[0])
        error = None
        reused = start
        while pos < len(proof):
            stop = min((pos // 64 + 1) * 64, len(proof))
            index = bisect_right(boundaries, pos)
            if index < len(boundaries):
                stop = min(stop, boundaries[index])
            # The extension accepts only string labels; holes fail conversion.
            values, fault = kernel.block(proof[pos:stop], stack)
            stack = tuple(map(tuple, values))
            if fault is not None:
                offset, code, expected, actual = fault
                pos += offset
                error = Diagnostic(
                    code, pos, str(proof[pos]), tuple(expected), tuple(actual)
                )
                pos += 1
                break
            pos = stop
            point = (stack, False)
            points[pos] = point
            if (
                suffix
                and pos >= suffix[0]
                and pos < len(proof)
                and previous.get(pos) == point
            ):
                points.update((j, cp) for j, cp in previous.items() if j > pos)
                attempt._suffix = None
                reused += len(proof) - pos
                break
        if error is None and pos == len(proof) and stack != (env.conclusion,):
            code = "final_stack_size" if len(stack) != 1 else "conclusion_mismatch"
            error = Diagnostic(
                code, pos, env.target, env.conclusion, stack[-1] if stack else ()
            )
        status: Literal["rejected", "accepted_locally"] = (
            "rejected" if error else "accepted_locally"
        )
        return LocalResult(
            status,
            env.digest,
            env.target,
            attempt._base,
            attempt._revision,
            reused,
            pos - start,
            error,
        )

    return check


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extension", type=Path)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    options = parser.parse_args()
    with patch.object(Attempt, "_check_rpn", native_checker(options.extension)):
        main(options.args)
